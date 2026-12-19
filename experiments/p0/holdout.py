"""New fixed synthetic planning inputs. The two invalid menus exercise model abstention only."""

import asyncio
import json
import sys
from pathlib import Path

from app.evolve import personal_ai as ai

CASES = [
    (
        "two_limits",
        "plan",
        {
            "C1": ["SHORTEN", [[1, 19, 43, 16]]],
            "C2": ["SHORTEN", [[1, 19, 43, 16], [5, 14, 38, 12]]],
        },
        "C2",
    ),
    (
        "swap",
        "plan",
        {
            "C1": ["SHORTEN", [[3, 21, 39, 18]]],
            "C2": ["SWAP", [[3, 21, 39, 19], [6, 50, 19, 39]]],
        },
        "C2",
    ),
    ("cannot_fit", "plan", {"C1": ["SHORTEN", [[4, 8, 41, 26]]]}, "KEEP"),
    (
        "zero_time",
        "plan",
        {
            "C1": ["SHORTEN", [[2, 0, 32, 7]]],
            "C2": ["SWAP", [[2, 0, 32, 14], [5, 20, 14, 32]]],
        },
        "KEEP",
    ),
    ("uneven", "weekly", [0, 4, 1, 3], None),
    ("recent", "weekly", [2, 2, 2, 0], None),
]


async def run():
    for name, scope, data, expected in CASES:
        path = Path(__file__).with_name(name + ".json")
        if path.exists() or "--live-synthetic" not in sys.argv:
            continue
        trace = []
        msg = await ai.closeai.chat(
            ai.MODEL,
            scope,
            ai.build_messages(scope, data),
            trace,
            phase="p0_synthetic",
            limit=32,
        )
        if not msg:
            print(trace[-1]["status"])
            break
        try:
            raw = json.loads(msg["content"])
            code = raw["choice"] if set(raw) == {"choice"} else None
        except (ValueError, TypeError, KeyError):
            code = None
        if code not in ("TOTAL", "RECENT", "RANGE", "C1", "C2", "KEEP"):
            code = None
        ok = code == expected if expected else code in {"TOTAL", "RECENT", "RANGE"}
        answer = ai.render(data, code) if ok and scope == "weekly" else None
        row = {
            "case": name,
            "input": data,
            "expected": expected,
            "choice": code,
            "ok": ok,
            "answer": answer,
            "trace": trace,
        }
        path.write_text(json.dumps(row, ensure_ascii=False, indent=2) + "\n", "utf8")
        print(name, code, ok, answer, flush=True)


if __name__ == "__main__":
    asyncio.run(run())
