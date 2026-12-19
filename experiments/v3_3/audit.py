"""Read-only checks for conflicting references and rendered edit facts."""

import json
from collections import Counter
from pathlib import Path

from app.evolve import daily, fragments, rolling, selection
from app.evolve.extraction import normalize
from fastapi import HTTPException
from v3_1.planning_agent.challenge import run

root = Path(__file__).parent
old = json.loads(
    (root.parent / "v3_2/independent_evaluation/frozen.json").read_text("utf8")
)
new = json.loads((root / "frozen.json").read_text("utf8"))
assert not {normalize(q["text"]) for q in new} & {normalize(q["text"]) for q in old}
blocked = {}
for q in old:
    if q["split"] != "hold" or q["acts"] not in (["SWAP"], ["RESCHEDULE"]):
        continue
    week, _ = run(q, fragments, daily, True, True)
    items = [d["items"] for d in week]
    proposal = (
        {0: items[3], 3: items[0]}
        if q["acts"] == ["SWAP"]
        else {0: [], 1: items[0], 2: items[1]}
    )
    try:
        rolling.validate(
            {d["date"]: d for d in week},
            {week[i]["date"]: v for i, v in proposal.items()},
        )
    except HTTPException as exc:
        blocked[q["id"]] = exc.detail
print(blocked)


def fact(items):
    if not items:
        return "休息"
    assert len(items) == 1
    x = items[0]
    return f"{x['name']} {x['sets']}组（{5 + 4 * x['sets']}分钟）"


stats = Counter()
for q in new:
    week, options = run(
        dict(q, pair=False, prior="none", done=[]), fragments, daily, True, True
    )
    if not options:
        continue
    c = options[0]
    desc = selection.describe(c)
    for i, d in enumerate(week):
        k = d["date"]
        after = c["proposed_plan"].get(k, d["items"])
        if d["items"] != after:
            stats["edited_dates"] += 1
            assert f"{k} {fact(d['items'])} → {fact(after)}" in desc
            assert i not in q["locks"] and c["requires_confirmation"]
    if c["original_plan"] != c["proposed_plan"]:
        stats["plans"] += 1
        assert desc.endswith("确认后生效。")
print(dict(stats))
