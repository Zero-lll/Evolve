"""Offline by default. Only the frozen synthetic menu enters the personal prompt."""

import asyncio
import hashlib
import json
import sys
from pathlib import Path
from app.evolve import personal_ai as ai

root = Path(__file__).resolve().parent
if "--validation" in sys.argv:
    root = root / "validation"
    policy, expected = (
        "70e65b72b30fb0be3da86119f21fd8e2525f1e0810ca64114c281a04e8829bfa",
        "2bc34cf1bf3518c7d038b557184fa386704c37a6c843ff49e67a6bd5676fbeee",
    )
else:
    policy, expected = (
        "171e529eb9fa823ba0fd1156c877262c00c0ba6091ada39e4bd02bac809e0f7a",
        "3f39dc147e8facd7e4baea23a295dfddb27b67798d3c996d510fbf2a97845a4d",
    )
raw = (root / "held.json").read_text("utf8")
if hashlib.sha256(raw.encode()).hexdigest() != expected:
    raise ValueError("Frozen input mismatch")
rows = json.loads(raw)
dest = root / "results"


def path(i):
    return dest / f"{i:02d}.json"


async def run():
    if hashlib.sha256(ai.PLAN_POLICY.encode()).hexdigest() != policy:
        raise ValueError("Prompt changed")
    dest.mkdir(exist_ok=True)
    limit = asyncio.Semaphore(3)
    stop = asyncio.Event()

    async def request(i, menu):
        async with limit:
            if stop.is_set() or path(i).exists():
                return
            messages = ai.build_messages("plan", menu)
            if (
                messages[0]["content"] != ai.PLAN_POLICY
                or json.loads(messages[1]["content"]) != menu
            ):
                raise ValueError("Unexpected payload")
            with path(i).open("x") as f:
                f.write('{"status":"pending"}')
            trace = []
            code = None
            try:
                msg = await asyncio.wait_for(
                    ai.closeai.chat(
                        ai.MODEL,
                        "plan",
                        messages,
                        trace,
                        phase="v36_synthetic",
                        limit=32,
                    ),
                    12,
                )
                if msg and trace[-1].get("served") == ai.MODEL:
                    choice = json.loads(
                        msg["content"], object_pairs_hook=ai.single_choice
                    )["choice"]
                    if choice in ("P", "T", "Q", "K") or choice in menu:
                        code = choice
            except (TimeoutError, TypeError, KeyError, IndexError, ValueError):
                pass
            meta = trace[-1]
            if meta["status"] not in ("ok", "timeout", "network"):
                stop.set()
            record = {k: v for k, v in meta.items() if k != "id"}
            record.update(choice=code, policy=policy)
            path(i).write_text(json.dumps(record, sort_keys=True) + "\n", "utf8")
            print(i, meta["status"], flush=True)

    await asyncio.gather(*(request(i, r["menu"]) for i, r in enumerate(rows)))


def report():
    results = [
        json.loads(path(i).read_text()) if path(i).exists() else {}
        for i in range(len(rows))
    ]
    for group in ("filtered", "stress"):
        pairs = {}
        for i, row in enumerate(rows):
            if row["group"] == group:
                pairs.setdefault(row["case"], []).append(i)
        idx = sum(pairs.values(), [])
        wrong = [i for i in idx if results[i].get("choice") != rows[i]["gold"]]
        changes = sum(
            len({results[i].get("choice") for i in indexes}) > 1
            for indexes in pairs.values()
        )
        print(
            "order differences", changes, "of", sum(len(p) > 1 for p in pairs.values())
        )
        from collections import Counter

        print(
            "expected / received",
            Counter((rows[i]["gold"], results[i].get("choice")) for i in idx),
        )
        print(
            group,
            "all",
            len(idx) - len(wrong),
            len(idx),
            "unique all orders",
            sum(not set(p).intersection(wrong) for p in pairs.values()),
            len(pairs),
            "wrong or absent",
            wrong,
        )
    print(
        "totals",
        {
            k: sum(r.get(k, 0) for r in results)
            for k in ("inputs", "outputs", "reserved", "estimated_micro_cny")
        },
    )


if __name__ == "__main__":
    if "--live-synthetic" in sys.argv:
        asyncio.run(run())
    report()
