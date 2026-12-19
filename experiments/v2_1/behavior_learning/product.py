"""Real coach, isolated owners, paired histories and explicit contradictions."""

import asyncio
import json
from datetime import timedelta
from pathlib import Path

import replay as r
from app.evolve import learning, patterns
from app.evolve.schemas import LearningFeedback
from app.models.workout import SessionExercise, WorkoutSession


async def run():
    r.prepare()
    learning.now = r.clock
    result = []
    async with r.scratch() as (factory, _), factory() as db:
        await r.catalog(db)
        for i in range(8):
            uid = f"paired{i}"
            await r.seed(db, dict(user=uid, weekly_target=3))
            plan = await db.scalar(
                r.select(r.WorkoutPlan).where(r.WorkoutPlan.user_id == uid)
            )
            label = "上午" if i % 2 else "晚上"
            new = "晚上" if i % 2 else "早上"

            async def answer():
                return (await r.coach.coach(db, uid, "下一练怎么安排？"))["reply"]

            async def state():
                return (await patterns.review(db, uid))["learning"]["items"]

            for j in range(6):
                start = (r.clock() - timedelta(days=7 - j)).replace(
                    hour=(8 if i % 2 else 19) + (i // 2) % 2
                )
                session = WorkoutSession(
                    user_id=uid,
                    plan_id=plan.id,
                    trained_at=start.date(),
                    started_at=start,
                    completed_at=start + timedelta(hours=1),
                    status="completed",
                    day_of_week=1,
                )
                db.add(session)
                await db.flush()
                db.add(
                    SessionExercise(
                        session_id=session.id,
                        exercise_id="bench",
                        exercise_name="卧推",
                        sets_data=[{"weight_kg": 35 + i, "reps": 8}],
                    )
                )
                await db.commit()
                if j == 2:
                    assert not await state()
            item = (await state())[0]
            assert item["choice"] == label
            before = await answer()
            await learning.feedback(
                db,
                uid,
                LearningFeedback(action="accept", kind="time", version=item["version"]),
            )
            after = await answer()
            await r.ingest(
                db,
                dict(
                    user=uid,
                    events=[
                        dict(
                            at=str(r.END),
                            id="e",
                            ref=None,
                            text="我喜欢" + new + "训练",
                        )
                    ],
                ),
            )
            override = await answer()
            assert (
                label not in before
                and label in after
                and new in override
                and label not in override
            )
            result.append(
                dict(
                    user=uid,
                    expected=label,
                    explicit=new,
                    before=before,
                    accepted=after,
                    corrected=override,
                )
            )
    (Path(__file__).parents[1] / "results/product.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1), "utf8"
    )
    print(len(result))


if __name__ == "__main__":
    asyncio.run(run())
