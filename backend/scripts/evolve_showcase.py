"""Local H5 only. A new synthetic identity on every restart of a scenario."""

import asyncio
import os
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import uvicorn
from app.config import settings
from app.database import AsyncSessionLocal
from app.evolve.memory import decide, preview
from app.evolve.schemas import Capture, Decision
from app.main import app
from app.models.exercise import Exercise
from app.models.profile import UserProfile
from app.models.user import User
from app.models.workout import PlannedExercise, WorkoutPlan
from app.services.auth import create_access_token, create_refresh_token
from app.services.training_lifecycle import training_today
from fastapi import HTTPException, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.engine import make_url
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

PORT = int(os.getenv("EVOLVE_SHOWCASE_PORT", "18128"))
if PORT not in (18128,18130):
    raise RuntimeError("Only local showcase ports are supported")
base = Path(__file__).resolve().parents[2]
url = make_url(settings.DATABASE_URL)
if (
    url.host != "127.0.0.1"
    or url.database != "evolve_showcase"
    or not settings.EVOLVE_SYNTHETIC
):
    raise RuntimeError("Use the standalone synthetic evolve_showcase database")
if (
    settings.DEEPSEEK_API_KEY
    or settings.WECHAT_APP_SECRET
    or settings.EMBEDDING_API_KEY
):
    raise RuntimeError("Live integrations are disabled in this demo")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
profiles = {
    "rhythm": ("晚上", "力量", "", [], 1),
    "empty": ("", "力量", "", [], 0),
    "steady": ("晚上", "增肌", "没睡好", [3, 4, 3, 3], 5),
    "early": ("早上", "力量", "睡得很好", [3, 3, 3, 3], 3),
    "start": ("下午", "减脂", "睡了六小时", [0, 0, 0, 1], 2),
}
gate = asyncio.Semaphore(1)


async def create(db, name):
    when, goal, sleep, weeks, target = profiles[name]
    uid = str(uuid4())
    user = User(id=uid, email=f"{uid}@example.invalid", password_hash="disabled")
    db.add(user)
    await db.flush()
    plan = WorkoutPlan(
        user_id=uid,
        name="全身训练",
        days_per_week=target,
        goal="muscle_gain" if goal == "增肌" else "general_fitness",
    )
    db.add_all(
        [
            UserProfile(
                user_id=uid,
                onboarding_completed=True,
                primary_goal=plan.goal,
                experience_level="intermediate",
                training_location="gym",
                injuries=[],
                chronic_conditions=[],
            ),
            *([plan] if target else []),
        ]
    )
    await db.flush()
    if not target:
        await db.commit()
        return uid
    for i in range(target):
        # Distinct motion/day pairs so the suggested changes can be inspected.
        ex = await db.scalar(
            select(Exercise).where(
                Exercise.is_active,
                Exercise.owner_id.is_(None),
                Exercise.name_zh
                == ["卧推", "深蹲", "坐姿划船", "哑铃侧平举", "硬拉"][i],
            )
        )
        if ex is None:
            raise HTTPException(409, "请先初始化演示动作库。")
        db.add(
            PlannedExercise(
                plan_id=plan.id,
                day_of_week=training_today().isoweekday() if name == "rhythm" else i + 1,
                exercise_id=ex.id,
                sets=4,
                reps="8",
                order_index=0,
            )
        )
    await db.flush()

    async def remember(s):
        draft = await preview(db, uid, Capture(text=s))
        if not draft["proposal_id"]:
            raise RuntimeError(draft["questions"])
        await decide(
            db,
            uid,
            draft["proposal_id"],
            Decision(action="confirm", expected_version=1),
        )

    today = training_today()
    if name == "rhythm":
        for days in (7, 14, 21):
            await remember(f"{days}天前因为加班没练")
        return uid
    start = today - timedelta(days=28 + today.weekday())
    for w, count in enumerate(weeks):
        for d in range(count):
            day = start + timedelta(days=w * 7 + d)
            await remember(f"{day}卧推{48 + w * 3 + d}公斤3组8次")
    await remember("我喜欢中午训练")
    await remember(f"我喜欢{when}训练，我的目标是{goal}，我习惯先热身")
    await remember(f"昨天{sleep}，今天" + ("很累" if name == "steady" else "很轻松"))
    return uid


@app.get("/try")
async def intro():
    return FileResponse(
        base / "preview" / "showcase.html",
        headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY"},
    )


@app.post("/__local/{name}")
async def start(name: str, request: Request, response: Response):
    if (
        name not in profiles
        or request.headers.get("origin") != f"http://127.0.0.1:{PORT}"
        or request.headers.get("x-evolve-local") != "synthetic"
    ):
        raise HTTPException(403)
    async with gate, AsyncSessionLocal() as db:
        uid = await create(db, name)
        if os.getenv("EVOLVE_MODE")=="integrated_llm":
            from app.evolve.agent31 import enrolled
            enrolled.add(uid)
    response.headers["Cache-Control"] = "no-store"
    return {"access": create_access_token(uid), "refresh": create_refresh_token(uid)}


@app.get("/week")
async def week_demo():
    return FileResponse(base / "docs/v3/week.html", headers={"Cache-Control": "no-store"})


webroot = Path(os.getenv("EVOLVE_H5_DIR", str(base / "miniapp" / "dist"))).resolve()
if not (webroot / "index.html").is_file():
    raise RuntimeError("Build H5 first")
app.mount("/", StaticFiles(directory=webroot, html=True), name="h5")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT, access_log=False)
