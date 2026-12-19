"""Last untouched paired set. No action is applied. Strict abstention counts as a miss."""

import asyncio
import json
import os
import random
import sys
from pathlib import Path

from app.evolve import closeai, daily, fragments, plan_intent, selection
from app.evolve.agent31 import MODEL
from paired import messages
from v3_1.planning_agent.challenge import run

test = [
    ("今天赶着回家，只有17分钟可用，尽量别拆课。", "S"),
    ("今天只剩29分钟，后天只能腾出17分钟，可以把顺序打乱。", "R"),
    ("只有17分钟能给今天训练，不能调期，做短一点。", "T"),
    ("后天有17分钟，今天最多29分钟，这周该做的都想做。", "R"),
    ("今天顶多17分钟，其他时间灵活，不要减组。", "S"),
    ("今天能练17分钟，没睡好，想少做几组就回去。", "T"),
    ("今天和后天分别只有29、17分钟，帮我调顺序。", "R"),
    ("今天有17分钟训练时间，找一节短的换过来。", "S"),
    ("今天只有17分钟，别挪到别天，少做几组。", "T"),
    ("今天只留了29分钟，隔一天只能练17分钟，整周尽量都练到。", "R"),
    ("今天最多17分钟，不想丢掉任何一节课。", "S"),
    ("我今天剩17分钟，请精简，其他日子不用动。", "T"),
]
folder = Path(__file__).parent / "final"
folder.mkdir(exist_ok=True)


def scene(i):
    text, _ = test[i]
    a = (37, 41, 45, 49)[i % 4]
    return {
        "text": text,
        "before": [a, 29, 17],
        "trim": 17,
        "order": random.Random(3451 + i).sample(list("SRTKQ"), 5),
    }


def resolve(q, intent):
    a = q["before"][0]
    fields = {
        "text": q["text"],
        "date": "2027-06-07",
        "layout": [(a - 5) // 4, 0, 6, 0, 3, 0, 0],
        "prior": "none",
        "pair": False,
        "done": [],
        "locks": [],
    }
    week, cs = run(fields, fragments, daily, True, True)
    snap = {"week": week, "candidates": cs}
    if not any(
        d["cap"] is not None and daily.duration(d["items"]) > d["cap"] for d in week
    ):
        return None
    picked = plan_intent.resolve(intent, snap, selection.menu(snap))
    if not picked:
        return None
    plan = [picked["proposed_plan"].get(d["date"], d["items"]) for d in week]
    orig = [d["items"] for d in week]
    for k, targets in {"S": [4, 1, 2, 3, 0, 5, 6], "R": [2, 1, 4, 3, 0, 5, 6]}.items():
        if plan == [orig[j] for j in targets]:
            return k
    if plan[1:] == orig[1:] and plan[0] == [{**orig[0][0], "sets": 3}]:
        return "T"
    return "wrong"


async def cell(i, arm):
    p = folder / f"{i:02d}-{arm}.json"
    if p.exists() or "--live-synthetic" not in sys.argv:
        return
    q = scene(i)
    trace = []
    prompt = messages(q, "A") if arm == "A" else plan_intent.messages(q["text"])
    with p.open("x", encoding="utf8") as f:
        f.write('{"status":"pending"}')
    msg = await closeai.chat(
        MODEL, "final", prompt, trace, phase="v34_synthetic", limit=40
    )
    t = trace[-1]
    row = {k: v for k, v in t.items() if k != "id"}
    row.update(index=i, arm=arm, prediction=None)
    if msg and t.get("served") == MODEL:
        if arm == "C":
            row["intent"] = plan_intent.parse(msg)
            row["prediction"] = resolve(q, row["intent"])
        else:
            try:
                d = json.loads(msg["content"])
                if set(d) == {"choice"} and d["choice"] in {"1", "2", "3", "4", "5"}:
                    row["prediction"] = q["order"][int(d["choice"]) - 1]
            except (ValueError, TypeError, KeyError):
                pass
    p.write_text(json.dumps(row, indent=2) + "\n", "utf8")
    print(i, arm, t["status"], flush=True)


async def pair(i):
    for arm in "AC" if i % 2 else "CA":
        await cell(i, arm)


async def main():
    for n in range(0, len(test), 3):
        await asyncio.gather(*(pair(i) for i in range(n, n + 3)))
    for arm in "AC":
        rows = [
            json.loads(p.read_text("utf8"))
            for p in sorted(folder.glob(f"*-{arm}.json"))
        ]
        print(
            arm,
            len(rows),
            [
                (r["index"], r.get("prediction"))
                for r in rows
                if r.get("prediction") != test[r["index"]][1]
            ],
        )


if __name__ == "__main__":
    if "--live-synthetic" in sys.argv:
        os.environ["EVOLVE_V34_SYNTHETIC_DAY"] = "2026-12-19"
    asyncio.run(main())
