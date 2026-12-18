"""Synthetic accounts, local PostgreSQL only. No provider calls or real health data."""

from uuid import uuid4

from sqlalchemy import select

from app.models.exercise import Exercise
from app.models.profile import UserProfile
from app.models.user import User
from app.models.workout import PlannedExercise, WorkoutPlan
from app.services.auth import create_access_token

ROOT = "/api/v1/evolve"
SAMPLE = "今天卧推60公斤做了四组，每组八个，最后一组特别吃力，昨天也没睡好。"


async def seed(db):
    uid = str(uuid4())
    db.add(User(id=uid, email=uid + "@example.org", password_hash="disabled"))
    await db.flush()
    profile = UserProfile(
        user_id=uid,
        training_location="gym",
        experience_level="intermediate",
        injuries=[],
        chronic_conditions=[],
        onboarding_completed=True,
    )
    plan = WorkoutPlan(user_id=uid, name="模拟计划", days_per_week=1)
    db.add_all([profile, plan])
    await db.flush()
    for i, name in enumerate(["卧推", "深蹲"]):
        ex = await db.scalar(
            select(Exercise).where(Exercise.name_zh == name, Exercise.owner_id.is_(None))
        )
        if not ex:
            ex = Exercise(name_zh=name, name_en=name, difficulty="初级", category="力量")
            db.add(ex)
            await db.flush()
        elif not ex.is_active:
            # The shared test catalog may be left retired by an earlier scenario.
            ex.is_active = True
            await db.flush()
        if not i:
            db.add(
                PlannedExercise(plan_id=plan.id, exercise_id=ex.id, sets=4, reps="8", day_of_week=1)
            )
    await db.commit()
    return uid, {"Authorization": "Bearer " + create_access_token(uid)}


async def preview(client, text, **kw):
    r = await client.post(ROOT + "/preview", json={"text": text, **kw})
    assert r.status_code == 200, r.text
    return r.json()


async def decide(client, draft, action="confirm", **kw):
    return await client.post(
        ROOT + f"/preview/{draft['proposal_id']}/decision",
        json={"action": action, "expected_version": draft["version"]},
        **kw,
    )


async def capture(client, text, **kw):
    draft = await preview(client, text, **kw)
    assert draft["proposal_id"], draft
    r = await decide(client, draft)
    assert r.status_code == 200, r.text
    return r.json()["memory_ids"]


async def ask(client, question, propose=False, **kw):
    r = await client.post(ROOT + "/coach", json={"question": question, "propose": propose}, **kw)
    assert r.status_code == 200, r.text
    return r.json()


async def items(client, **kw):
    return (await client.get(ROOT + "/memories", **kw)).json()
