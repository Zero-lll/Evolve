"""Local design review only. Isolated demo database, one synthetic identity, no external model."""

from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Annotated

import uvicorn
from app.config import settings
from app.database import AsyncSessionLocal
from app.deps import get_current_user
from app.models.agent import AgentProposal
from app.models.exercise import Exercise
from app.models.profile import UserProfile
from app.models.user import User
from app.models.workout import PlannedExercise, WorkoutPlan
from app.routers import evolve, proposals
from app.services.evolve_coach import GOALS
from app.services.evolve_memory import CAPTURE, decide, now, preview
from app.services.training_lifecycle import training_today
from app.services.workout_queries import build_plan_detail
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.engine import make_url
from starlette.middleware.trustedhost import TrustedHostMiddleware

url = make_url(settings.DATABASE_URL)
if url.host != "127.0.0.1" or url.database != "evolve_demo":
    raise RuntimeError("Use an isolated local evolve_demo database")
PORT = 18126
UID = "evolve-local-" + training_today().isoformat()
DESIGN = Path(__file__).resolve().parents[2] / "docs" / "evolve-preview.html"


@asynccontextmanager
async def lifespan(app):
    async with AsyncSessionLocal() as db:
        if not await db.get(User, UID):
            db.add(User(id=UID, email=UID + "@example.invalid", password_hash="disabled"))
            await db.flush()
            plan = WorkoutPlan(user_id=UID, name="上肢力量", goal="muscle_gain", days_per_week=1)
            db.add_all(
                [
                    plan,
                    UserProfile(
                        user_id=UID,
                        onboarding_completed=True,
                        primary_goal="muscle_gain",
                        experience_level="intermediate",
                        training_location="gym",
                        injuries=[],
                        chronic_conditions=[],
                    ),
                ]
            )
            await db.flush()
            for i, (name, sets, reps) in enumerate(
                [("卧推", 4, "8"), ("坐姿划船", 3, "10"), ("哑铃侧平举", 3, "12")]
            ):
                ex = await db.scalar(select(Exercise).where(Exercise.name_zh == name))
                db.add(
                    PlannedExercise(
                        plan_id=plan.id,
                        day_of_week=1,
                        order_index=i,
                        exercise_id=ex.id,
                        sets=sets,
                        reps=reps,
                        rest_seconds=90,
                    )
                )
            await db.commit()
            for text in [
                "我的目标是增肌，我喜欢晚上训练，我习惯先热身",
                *[
                    f"{training_today() - timedelta(days=d)}卧推{w}公斤4组每组8次"
                    for d, w in [(16, 45), (13, 50), (10, 50), (7, 55), (4, 55), (2, 57.5)]
                ],
                "昨天没睡好",
            ]:
                draft = await preview(db, UID, evolve.Capture(text=text))
                if not draft["proposal_id"]:
                    raise RuntimeError(draft["questions"])
                await decide(
                    db, UID, draft["proposal_id"], evolve.Decision(action="confirm", expected_version=1)
                )
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
app.mount("/media", StaticFiles(directory=DESIGN.with_name("evolve-media")), name="evolve-media")


async def demo_user(request: evolve.Request, db: evolve.DB):
    if (
        request.headers.get("x-evolve-preview") != "local"
        or request.headers.get("origin", f"http://127.0.0.1:{PORT}") != f"http://127.0.0.1:{PORT}"
    ):
        raise HTTPException(403)
    return await db.get(User, UID)


app.dependency_overrides[get_current_user] = demo_user
app.include_router(evolve.router, prefix="/api/v1")
app.include_router(proposals.router, prefix="/api/v1")


@app.get("/lakeside.png")
async def lakeside():
    return FileResponse(DESIGN.with_name("lakeside.png"))


@app.get("/long-cang.ttf")
async def handwriting():
    return FileResponse(DESIGN.with_name("long-cang.ttf"), media_type="font/ttf")


@app.get("/favicon.ico")
async def favicon():
    return Response(status_code=204)


@app.get("/")
async def design():
    return FileResponse(
        DESIGN,
        headers={
            "Cache-Control": "no-store",
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'",
        },
    )


@app.get("/api/v1/demo")
async def state(user: Annotated[User, Depends(demo_user)], db: evolve.DB):
    plan = await db.scalar(
        select(WorkoutPlan).where(
            WorkoutPlan.user_id == user.id, WorkoutPlan.is_active, WorkoutPlan.hidden_at.is_(None)
        )
    )
    today = training_today()
    detail = await build_plan_detail(db, plan) if plan else None
    pending = await db.scalar(
        select(AgentProposal).where(
            AgentProposal.user_id == user.id,
            AgentProposal.proposal_type != CAPTURE,
            AgentProposal.status == "pending_confirmation",
            AgentProposal.expires_at > now(),
        )
    )
    return {
        "plan": (detail.display_name or detail.name) if detail else None,
        "goal": GOALS.get(detail.goal, detail.goal) if detail else None,
        "duration_weeks": detail.duration_weeks if detail else 0,
        "days_per_week": detail.days_per_week if detail else 0,
        "weekday": today.isoweekday(),
        "exercises": [
            {
                "name": item.exercise_name,
                "day": item.day_of_week,
                "sets": item.sets,
                "reps": item.reps,
                "rest": item.rest_seconds,
            }
            for item in (detail.exercises if detail else [])
        ],
        "pending": pending.id if pending else None,
        "today": today,
    }


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT, access_log=False)
