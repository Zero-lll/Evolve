"""Offline replay. Model responses are injected; API integration has separate tests."""

import hashlib
import json
from collections import Counter
from pathlib import Path

from app.evolve import (
    autoplan,
    completion,
    daily,
    fragments,
    personal_ai,
    ranking,
)
from v3_1.planning_agent.challenge import run

root = Path(__file__).parent
raw = (root / "held.json").read_text("utf8")
assert (
    hashlib.sha256(raw.encode()).hexdigest()
    == "6d8880704854eb7937c0eed99ba213ac2c22b40dfe07e61f2a9caa14ae128c4f"
)
held = json.loads(raw)


def performance():
    expected = Counter()
    missed = []
    old_wrong = 0
    for i, row in enumerate(held["sets"]):
        sets = list(completion.actual_sets(row["sets"]))
        counts = {"d": {"s1": {"press": sets[::2]}, "s2": {"press": sets[1::2]}}}
        measured = completion.evaluate({"d": row["targets"]}, counts)
        expected[row["status"]] += 1
        old_wrong += int(
            len(sets) >= len(row["targets"]) and row["status"] != "complete"
        )
        if measured["status"] != row["status"]:
            missed.append(i)
    return {
        "gold": dict(expected),
        "mismatch": missed,
        "legacy_false_completions": old_wrong,
    }


def replay(q, response):
    inputs = {
        **q,
        "date": "2027-08-02",
        "prior": "none",
        "pair": False,
        "locks": [],
        "done": [],
    }
    week, cs = run(inputs, fragments, daily, True, True)
    for d in week:
        d["restore"] = False
    snap = {
        "week": week,
        "candidates": cs,
        "base": {"id": "test"},
        "events": [],
        "blocked": False,
    }
    ids = {e for c in cs for e in c["evidence_ids"]}
    options = [
        c
        for c in autoplan.eligible(snap, ids, include_review=True)
        if ranking.compatible(snap, c)
    ]
    data = personal_ai.planning_menu(snap, options)
    if not data:
        return "ABSTAIN"
    msg = personal_ai.build_messages("plan", data)
    assert q["text"] not in msg[1]["content"]
    for kind, days in json.loads(msg[1]["content"]).values():
        assert kind in personal_ai.ACTIONS
        assert all(
            len(row) == 4 and all(x is None or type(x) is int for x in row)
            for row in days
        )
    c = personal_ai.resolve_plan(snap, options, data, response)
    if not c:
        return "ABSTAIN"
    if c["action_type"] == "RESCHEDULE" and len(c["affected_dates"]) >= 3:
        assert not autoplan.eligible(snap, ids)
        return "REVIEW"
    return c["action_type"]


def planning():
    outcomes = Counter()
    misses = []
    for i, row in enumerate(held["plans"]):
        actual = replay(row, row["reply"])
        outcomes[actual] += 1
        if actual != row["expected"]:
            misses.append(i)
    return {"outcomes": dict(outcomes), "mismatch": misses}


def archived():
    import sys

    sys.path.insert(0, str(root.parent / "v3_4"))
    from final import scene, test

    outcomes = Counter()
    for i, (_, label) in enumerate(test):
        row = json.loads(
            (root.parent / "v3_4/final" / f"{i:02d}-C.json").read_text("utf8")
        )
        assert row["mode"] == "api"
        q = scene(i)
        q["layout"] = [(q["before"][0] - 5) // 4, 0, 6, 0, 3, 0, 0]
        action = replay(q, row["intent"])
        expected = {"S": "SWAP", "R": "REVIEW", "T": "SHORTEN"}[label]
        outcomes["hit" if action == expected else action] += 1
    return dict(outcomes)


result = {
    "measurements": performance(),
    "planning": planning(),
    "historical_replay": archived(),
}
print(result)
assert not result["measurements"]["mismatch"] and not result["planning"]["mismatch"]
out = root / "result.json"
data = json.dumps(result, indent=2) + "\n"
if not out.exists():
    out.write_bytes(data.encode())
assert out.read_text("utf8") == data
