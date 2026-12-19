"""Advance a process-local clock, drive the actual persistence + plan services."""

import asyncio
import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import replay as r
from app.evolve import learning, rolling
from app.evolve.rolling import Change

ROOT = Path(__file__).parents[1]
STORY = [
    ("正常训练", "今天卧推55公斤3组每组8次", None),
    ("超额完成", "今天特别开心，卧推60公斤本来打算做8个，最后做了13个。", None),
    ("临时加班", "明天要加班，只有20分钟", "accept"),
    ("照精简方案训练", "今天深蹲40公斤3组每组8次", None),
    ("临时取消", "今天没去健身，明天有时间。", "move"),
    ("状态恢复", "今天恢复好了，卧推55公斤3组每组8次", None),
    ("下周预览", "今天好累啊", None),
]


async def run():
    r.prepare()
    rolling.training_today = lambda: r.day
    learning.now = r.clock
    uid = "demo-v3"
    days = []
    async with r.scratch() as (factory, _), factory() as db:
        await r.catalog(db)
        await r.seed(db, {"user": uid, "weekly_target": 5})
        plan = await db.scalar(
            r.select(r.WorkoutPlan).where(r.WorkoutPlan.user_id == uid)
        )
        for x in await db.scalars(
            r.select(r.PlannedExercise).where(r.PlannedExercise.plan_id == plan.id)
        ):
            if x.day_of_week == 4:
                x.sets = 8
                x.rest_seconds = 180
        await db.commit()

        async def capture(text):
            draft = await r.memory.preview(db, uid, r.Capture(text=text))
            assert draft["proposal_id"], draft
            await r.memory.decide(
                db,
                uid,
                draft["proposal_id"],
                r.Decision(action="confirm", expected_version=1),
            )
            return draft["events"]

        await capture("我的目标是力量")
        for i, (title, text, op) in enumerate(STORY):
            r.day = r.END + timedelta(days=i)
            events = await capture(text)
            before = await rolling.schedule(db, uid)
            if op:
                src = before["week"][1 if op == "accept" else 0]
                cmd = Change(
                    action=op,
                    revision=before["revision"],
                    day=src["date"],
                    target=before["tomorrow"]["date"] if op == "move" else None,
                    request_id=uuid4().hex,
                )
                result = await rolling.apply(db, uid, cmd)
            else:
                result = before
            assert before["base"] == result["base"] and result["base"]["id"] == plan.id
            if op == "accept":
                assert result["tomorrow"]["minutes"] <= 20
            if op == "move":
                assert result["tomorrow"]["items"] and not result["week"][0]["items"]
            days.append(
                dict(
                    title=title,
                    text=text,
                    date=str(r.day),
                    signals=[x["topic"] for x in events],
                    action=op,
                    week=[
                        dict(
                            date=x["date"],
                            theme=x["theme"],
                            minutes=x["minutes"],
                            original=x["original_minutes"],
                            done=x["done"],
                            adjusted=bool(x["override"]),
                            reason=x["why"] or x["proposal"]["reason"],
                            estimate=x["estimate"],
                        )
                        for x in result["week"]
                    ],
                )
            )
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results/week.json").write_text(
        json.dumps(days, ensure_ascii=False, indent=1), "utf8"
    )
    print("seven real service steps", len(days))


if __name__ == "__main__":
    asyncio.run(run())
