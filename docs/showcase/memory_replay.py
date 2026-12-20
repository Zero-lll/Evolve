"""Run from the repo root with Python 3.13: python docs/showcase/memory_replay.py.

Uses the actual cloud planner locally with synthetic records. No network or model calls.
"""
from datetime import date, timedelta
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/wechat"))
(ROOT / ".venv").mkdir(exist_ok=True)
from package_coach import modules, stage

modules()
sys.path[:0] = [str(stage), str(ROOT / "services/coach")]
from worker import analyze, propose

SATURDAY = date(2026, 12, 19)


def day(offset):
    return (SATURDAY + timedelta(days=offset)).isoformat()


def run():
    workout = {"title": "深蹲40公斤3组8次", "minutes": 35}
    missed = [
        {"id": i, "day": day(1 - 7 * i), "text": "加班没练", "kind": 1}
        for i in (1, 2, 3)
    ]
    completed = {"id": 4, "day": day(-6), "text": workout["title"], "kind": 0}
    limit = "今天只有15分钟"
    for label, entries, request, offset, minutes in [
        ("无历史", [], limit, 1, 35),
        ("三次漏练", missed, limit, 2, 35),
        ("补录一次完成", missed + [completed], limit, 1, 35),
        ("明确不调期", missed, limit + "，别挪", 0, 15),
    ]:
        journal = {"entries": entries, "plan": {day(0): workout}}
        result = propose(journal, SATURDAY, request, *analyze(journal, SATURDAY))
        chosen = result["options"][result["preferred"]]
        expected = {day(offset): dict(workout, minutes=minutes)}
        if offset:
            expected[day(0)] = None
        if chosen["changes"] != expected:
            raise AssertionError((label, chosen, expected))
        print(label, chosen["text"])


if __name__ == "__main__":
    run()
