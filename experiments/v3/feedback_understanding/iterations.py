"""Replay two additive parser changes on a small, hand-labelled development set."""

import asyncio
import json
import statistics
import time
from pathlib import Path

import replay as r
from app.evolve.extraction import extract
from app.evolve.fragments import TYPES, signals

cases = [
    ("今天不想练了，好累啊", "workout_intention subjective_fatigue"),
    (
        "今天特别开心，卧推60公斤本来打算做8个，最后做了13个",
        "emotional_state workout_performance",
    ),
    ("今天卧推最后一组比计划多做了5个", "workout_performance"),
    ("今天卧推比上次多做了五个", "workout_performance"),
    (
        "最近实验太忙了，明天还要和导师开会，可能只能练半个小时",
        "schedule_constraint available_time",
    ),
    ("今天没练，出去玩了，心情特别好", "workout_skip emotional_state"),
    (
        "我今天虽然不太想练，但是练完以后感觉特别好",
        "workout_intention workout_completion recovery_feedback",
    ),
    ("明天只有30分钟", "available_time"),
    ("今天特别开心", "emotional_state"),
    ("今天没睡好", "sleep"),
    ("卧推60公斤3组每组8次", "workout_performance"),
    ("今天很累", "subjective_fatigue"),
]


async def run():
    r.prepare()
    out = {}
    async with r.scratch() as (factory, _), factory() as db:
        await r.catalog(db)
        await r.seed(db, dict(user="dev1", weekly_target=7))
        catalog = list(await db.scalars(r.select(r.Exercise)))
        for mode in ("extract", "signals", "preview"):
            rows = []
            for text, label in cases:
                start = time.perf_counter()
                if mode == "preview":
                    d = await r.memory.preview(db, "dev1", r.Capture(text=text))
                    ev = d["events"] if d["proposal_id"] else []
                else:
                    ev, err = extract(text, r.day, catalog)
                    if err:
                        ev = []
                    if mode == "signals":
                        ev = ev + signals(text, r.day, [e.name_zh for e in catalog])
                got = {TYPES.get(e["topic"], e["topic"]) for e in ev}
                gold = set(label.split())
                rows.append(
                    dict(
                        text=text,
                        missing=sorted(gold - got),
                        extra=sorted(got - gold),
                        exact=got == gold,
                        covered=gold <= got,
                        ms=round((time.perf_counter() - start) * 1000, 3),
                    )
                )
            out[mode] = dict(
                exact=sum(x["exact"] for x in rows),
                covered=sum(x["covered"] for x in rows),
                median_ms=statistics.median(x["ms"] for x in rows),
                rows=rows,
            )
            print(
                mode,
                out[mode]["exact"],
                out[mode]["covered"],
                out[mode]["median_ms"],
                [x["extra"] for x in rows if x["extra"]],
            )
    (Path(__file__).parents[1] / "results/iterations.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), "utf8"
    )


if __name__ == "__main__":
    asyncio.run(run())
