"""Secondary audit by date across the whole schedule, without changing primary rows."""

import asyncio
import json
from pathlib import Path

import replay as r
from app.evolve import learning, rolling
from app.models.workout import WorkoutPlan
from sqlalchemy import select

out = Path(__file__).parents[1] / "results"


async def run():
    r.prepare()
    rolling.training_today = lambda: r.day
    learning.now = r.clock
    traces = []
    async with r.scratch() as (factory, _), factory() as db:
        await r.catalog(db)
        for i in range(16):
            r.day = r.END
            uid = f"audit{i}"
            await r.seed(db, {"user": uid, "weekly_target": 7})
            p = await db.scalar(select(WorkoutPlan).where(WorkoutPlan.user_id == uid))
            for planned in await db.scalars(
                select(r.PlannedExercise).where(r.PlannedExercise.plan_id == p.id)
            ):
                planned.sets = 8
                planned.rest_seconds = 180
            await db.commit()
            pref = ["上午", "晚上"][i % 2]
            for text in ["我喜欢" + pref + "训练", "今天没去健身，明天有时间"]:
                d = await r.memory.preview(db, uid, r.Capture(text=text))
                assert d["proposal_id"], d["questions"]
                await r.memory.decide(
                    db,
                    uid,
                    d["proposal_id"],
                    r.Decision(action="confirm", expected_version=1),
                )
            snap = await rolling.schedule(db, uid)
            a, b = snap["week"][:2]
            traces.append(
                dict(
                    account=i,
                    correct=a["proposal"]["action"] == "rest"
                    and b["proposal"]["action"] == "keep"
                    and a["items"] == a["base"],
                    preferred=pref in (snap["preferred"] or ""),
                    today=a["proposal"]["action"],
                    tomorrow=b["proposal"]["action"],
                    stable=p.id == snap["base"]["id"],
                )
            )
    (out / "scope_audit.json").write_text(json.dumps(traces, indent=1), "utf8")
    print(sum(t["correct"] for t in traces), sum(t["preferred"] for t in traces))


if __name__ == "__main__":
    asyncio.run(run())
