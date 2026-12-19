"""Exact menu equivalence at the seven-day proposal boundary."""

import hashlib
import json
import sys
from datetime import date, timedelta
from pathlib import Path

from app.evolve import daily, fragments
from v3_1.planning_agent.challenge import run

root = Path(__file__).parent
raw = (root / "held.json").read_text("utf8")
assert (
    hashlib.sha256(raw.encode()).hexdigest()
    == "8d744fc934c2a8a54d9a1e6d26fae8d6736f668f5b7cd7a4fa5e880f680961f3"
)
cases = json.loads(raw)


def choose(q):
    a, b, c = q["before"]
    day = date(2027, 5, 3)
    inputs = {
        "text": q["text"],
        "date": str(day),
        "layout": [(a - 5) // 4, 0, (b - 5) // 4, 0, (c - 5) // 4, 0, 0],
        "prior": "none",
        "pair": False,
        "done": [],
        "locks": [],
    }
    week, options = run(inputs, fragments, daily, True, True)
    if not options:
        return "K"
    first = options[0]
    if first["action_type"] == "ASK":
        return "Q"
    plan = [
        daily.duration(
            first["proposed_plan"].get(str(day + timedelta(days=i)), row["items"])
        )
        for i, row in enumerate(week)
    ]
    for k, expected in {
        "S": [c, 0, b, 0, a, 0, 0],
        "T": [c, 0, b, 0, c, 0, 0],
        "R": [b, 0, c, 0, a, 0, 0],
    }.items():
        if plan == expected:
            return k
    return "?"


if __name__ == "__main__":
    results = [choose(q) for q in cases]
    print(
        "mismatch",
        [
            (i, q["gold"], r)
            for i, (q, r) in enumerate(zip(cases, results, strict=True))
            if q["gold"] != r
        ],
    )
    if len(sys.argv) > 1:
        with (root / sys.argv[1]).open("x", encoding="utf8") as f:
            json.dump(results, f)
