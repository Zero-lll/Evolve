"""Bounded comparison of direct and tool-assisted decision selection. No writes to plans."""

import asyncio
import hashlib
import json
import sys
from pathlib import Path

from app.evolve import agent31, closeai
from challenge import ROOT, daily, fragments, run

ACTIONS = "KEEP ASK REST SHORTEN POSTPONE SWAP RESCHEDULE SUBSTITUTE REORDER REDUCE PROGRESS REVIEW_LONG_TERM".split()


async def evaluate(q, arm):
    week, cs = run(q, fragments, daily, True, True)
    opts = {k: k for k in ACTIONS}
    history = {
        "progress": "前四天及昨天均有卧推超过原计划的自述",
        "weekly": "目标每周3练，最近四周每周只练两天",
    }.get(q["prior"], "无额外记录")
    info = {
        "today": q["date"],
        "plan": [
            [d["date"], daily.duration(d["items"]), d["done"], d["locked"]]
            for d in week
        ],
    }
    if arm != "B":
        info["memory"] = history
    if arm in ("D", "E", "F"):
        info["limits"] = [d["cap"] for d in week]
    if arm == "F":
        opts = {
            "KEEP": "保留",
            **{c["id"]: [c["action_type"], c["affected_dates"]] for c in cs},
        }
    info["options"] = opts
    trace = []
    text = (
        "选出一个最适合的动作编号作为choice，注明目标日offset，给出一句理由。"
        + q["text"]
    )
    if arm in ("E", "F"):

        async def read(focus):
            return info

        result = await agent31.run_turn("规划", text, read, trace, phase="paired")
    else:
        msg = await closeai.chat(
            agent31.MODEL,
            "规划",
            [
                {
                    "role": "system",
                    "content": agent31.SYSTEM.replace("先用read_self，再", ""),
                },
                {
                    "role": "user",
                    "content": text + json.dumps(info, ensure_ascii=False),
                },
            ],
            trace,
            phase="paired",
        )
        try:
            result = agent31.Output.model_validate_json(msg["content"]) if msg else None
        except (ValueError, KeyError, TypeError):
            result = None
    choice = result.choice if result else None
    day = result.offset if result else None
    if arm == "F" and choice in opts and choice != "KEEP":
        kind, dates = opts[choice]
        day = next(i for i, d in enumerate(week) if d["date"] == dates[0])
    else:
        kind = choice
    action_ok = bool(
        result
        and (kind in q["allowed"].get(str(day), []) if q["allowed"] else kind == "KEEP")
    )
    allowed = kind == "KEEP" or any(
        c["action_type"] == kind and c["day"] == week[day]["date"]
        for c in cs
        if day is not None
    )
    return dict(
        arm=arm,
        id=q["id"],
        trace=trace,
        action=kind,
        offset=day,
        action_ok=action_ok,
        feasible_candidate=allowed,
        answer=result.answer if result else None,
    )


async def main():
    raw = Path(__file__).with_name("held.json").read_text("utf8")
    if (
        hashlib.sha256(raw.encode()).hexdigest()
        != "6d7e4d0e92c72db2a25c6a01489fec6d9c46ae4a71132c8620edb6689147c4a9"
    ):
        raise ValueError()
    for q in json.loads(raw)[:10]:
        for arm in "BCDEF":
            if "--part1" in sys.argv and arm not in "BCE":
                continue
            if "--part2" in sys.argv and arm not in "DF":
                continue
            path = ROOT / "results" / ("paired_" + arm + q["id"] + ".json")
            if path.exists():
                continue
            if "--live" not in sys.argv:
                run(q, fragments, daily, True, True)
                continue
            result = await evaluate(q, arm)
            if result["trace"][-1]["status"] in (
                "configuration",
                "probe_required",
                "budget",
                "balance",
                "rate",
                "authentication",
            ):
                return
            path.write_text(json.dumps(result, ensure_ascii=False, indent=1), "utf8")
    print("paired fixtures ready" if "--live" not in sys.argv else "complete")


if __name__ == "__main__":
    asyncio.run(main())
