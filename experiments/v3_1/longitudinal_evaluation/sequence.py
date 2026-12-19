"""Drive consecutive constraint changes and compare user-visible schedule snapshots."""

import asyncio
import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import replay as r
from app.evolve import learning, rolling


async def main():
    r.prepare()
    rolling.training_today = lambda: r.day
    learning.now = r.clock
    result = {}
    async with r.scratch() as (factory, _), factory() as db:
        await r.catalog(db)
        for uid, sequence in {
            "D": [
                "最近学校实验有点忙。",
                "明天晚上要开会，只能练半小时。",
                "后天也没时间了，周末比较空。",
                "周六下午又有事，只有上午有时间。",
            ],
            "C": ["今天太开心了，卧推又比计划多做了5个。", "今天卧推比计划多做了3个。"],
            "F": ["最近学校实验有点忙。"],
            "G": ["明天只有20分钟", "刚才说错了，明天的会取消了，我有时间正常练。"],
        }.items():
            r.day = r.END
            await r.seed(db, dict(user=uid, weekly_target=5))
            plan = await db.scalar(
                r.select(r.WorkoutPlan).where(r.WorkoutPlan.user_id == uid)
            )
            for x in await db.scalars(
                r.select(r.PlannedExercise).where(r.PlannedExercise.plan_id == plan.id)
            ):
                x.sets = 8
                x.rest_seconds = 180
            await db.commit()

            async def commit(text):
                d = await r.memory.preview(db, uid, r.Capture(text=text))
                assert d["proposal_id"], d["questions"]
                await r.memory.decide(
                    db,
                    uid,
                    d["proposal_id"],
                    r.Decision(action="confirm", expected_version=1),
                )

            if uid == "F":
                for i in [28, 26, 21, 19, 14, 12, 7, 5]:
                    r.day = r.END - timedelta(days=i)
                    await commit("卧推50公斤3组8次")
                    await commit("明天只有20分钟")
            result[uid] = []
            for i, text in enumerate(sequence):
                r.day = r.END + timedelta(days=i if uid != "G" else 0)
                await commit(text)
                s = await rolling.schedule(db, uid)
                assert s["base"]["id"] == plan.id and s["base"]["frequency"] == 5
                record = dict(
                    input=text,
                    day=s["today"],
                    caps=[x["cap"] for x in s["week"]],
                    options=[
                        (x["action_type"], x["affected_dates"]) for x in s["candidates"]
                    ],
                    weekly=s["weekly"],
                    weeks=s["state"]["completion"]["value"],
                )
                if uid == "G":
                    record.update(
                        before=s["tomorrow"]["minutes"],
                        restore=s["tomorrow"]["restore"],
                    )
                    after = await rolling.apply(
                        db,
                        uid,
                        rolling.Change(
                            action="undo" if i else "accept",
                            revision=s["revision"],
                            day=s["tomorrow"]["date"],
                            request_id=uuid4().hex,
                        ),
                    )
                    record["after"] = after["tomorrow"]["minutes"]
                    assert after["base"] == s["base"]
                result[uid].append(record)
            print(uid, result[uid][-1])
    assert ["ASK", ["2026-05-09"]] in [
        [name, days] for name, days in result["D"][-1]["options"]
    ]
    assert (
        result["F"][0]["weekly"] == 2
        and result["G"][1]["restore"]
        and result["G"][1]["after"] == 37
    )
    assert not any(a == "PROGRESS" for a, d in result["C"][0]["options"])
    (Path(__file__).parents[1] / "results/sequence.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1), "utf8"
    )


if __name__ == "__main__":
    asyncio.run(main())
