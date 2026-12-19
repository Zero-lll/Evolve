"""Independent paired baseline / intent. Record raw intent before local resolution."""

import asyncio
import hashlib
import json
import os
import sys
from pathlib import Path

from app.evolve import closeai, plan_intent
from app.evolve.agent31 import MODEL
from local import choose
from paired import messages

root = Path(__file__).parent
raw = (root / "blind.json").read_text("utf8")
assert (
    hashlib.sha256(raw.encode()).hexdigest()
    == "28289a019f62f39d0f6217250084d2129c58af2f5cccd2aa4e1e0d46bb77e22c"
)
cases = json.loads(raw)
folder = root / "confirm"
folder.mkdir(exist_ok=True)


async def cell(i, arm):
    path = folder / f"{i:02d}-{arm}.json"
    if path.exists() or "--live-synthetic" not in sys.argv:
        return
    q = cases[i]
    prompt = (
        messages(q, "A")
        if arm == "A"
        else plan_intent.messages(q["text"], plan_intent.ORIGINAL)
    )
    trace = []
    with path.open("x", encoding="utf8") as f:
        f.write('{"status":"pending"}')
    msg = await closeai.chat(
        MODEL, "confirm", prompt, trace, phase="v34_synthetic", limit=40
    )
    t = trace[-1]
    result = {k: v for k, v in t.items() if k != "id"}
    result.update(index=i, arm=arm, prediction=None)
    if msg and t.get("served") == MODEL:
        if arm == "C":
            result["prediction"] = plan_intent.parse(msg)
        else:
            try:
                d = json.loads(msg["content"])
                if set(d) == {"choice"} and d["choice"] in {"1", "2", "3", "4", "5"}:
                    result["prediction"] = q["order"][int(d["choice"]) - 1]
            except (ValueError, KeyError, TypeError):
                pass
    path.write_text(json.dumps(result, indent=2) + "\n", "utf8")
    print(i, arm, t["status"], flush=True)


async def pair(i):
    for arm in "AC" if i % 2 else "CA":
        await cell(i, arm)


async def main():
    for i in range(0, len(cases), 3):
        await asyncio.gather(*(pair(j) for j in range(i, min(i + 3, len(cases)))))
    for arm in "AC":
        rows = [
            json.loads(p.read_text("utf8"))
            for p in sorted(folder.glob(f"*-{arm}.json"))
        ]
        print(
            arm,
            len(rows),
            sum(r.get("reserved", 0) for r in rows),
            [
                (r["index"], r.get("prediction"))
                for r in rows
                if r.get("prediction")
                != (
                    "P"
                    if arm == "C" and cases[r["index"]]["gold"] in ("R", "S")
                    else cases[r["index"]]["gold"]
                )
            ],
        )
    print(
        "local misses",
        [(i, choose(q)) for i, q in enumerate(cases) if choose(q) != q["gold"]],
    )


if __name__ == "__main__":
    if "--live-synthetic" in sys.argv:
        os.environ["EVOLVE_V34_SYNTHETIC_DAY"] = "2026-12-19"
    asyncio.run(main())
