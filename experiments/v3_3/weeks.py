"""Exhaustive synthetic decision replay for four prior weeks, never user outcomes."""

from collections import Counter
from datetime import date, timedelta
from itertools import product

from app.evolve import candidates, daily, execution, rolling

today = date(2027, 4, 5)
session = [{"name": "卧推", "id": "x", "sets": 8, "rest": 180}]
other = [{"name": "深蹲", "id": "y", "sets": 2, "rest": 180}]


def replay(states, kind, *, expected=None):
    history = []
    counts = {}
    for i, s in enumerate(states, 1):
        origin = today - timedelta(weeks=i)
        target = str(origin + timedelta(days=4))
        history.append(
            {
                "date": str(origin),
                "kind": kind,
                "valid": True,
                "stale": False,
                "before": {str(origin): session},
                "after": {
                    str(origin): [] if kind == "POSTPONE" else other,
                    target: session,
                },
            }
        )
        if s == "full":
            counts[target] = {"a": Counter(x=5), "b": Counter(x=3)}
        if s == "part":
            counts[target] = {"a": Counter(x=2)}
        if s == "other":
            counts[target] = {"a": Counter(y=8)}
    routes = execution.route_scores(history, counts, today)
    days = []
    for i in range(7):
        items = session if not i else other if i in (2, 4) and kind == "SWAP" else []
        context = {}
        if not i:
            if kind == "SWAP":
                context["available_time"] = {"value": {"minutes": 15}, "evidence": []}
            else:
                context["workout_skip"] = {"evidence": []}
        p = daily.recommend(items, context)
        days.append(
            {
                "date": str(today + timedelta(days=i)),
                "items": items,
                "proposal": p,
                "cap": p["cap"],
                "locked": False,
                "done": False,
                "override": None,
            }
        )
    snap = {
        "today": str(today),
        "week": days,
        "routes": routes,
        "events": [],
        "history": [],
        "revision": "trial",
        "blocked": False,
        "base": {"id": "synthetic"},
        "weekly": None,
    }

    def choose():
        result = candidates.build(snap, rolling.validate, rolling.digest)[0]
        assert result["action_type"] == kind
        return result["affected_dates"][1]

    baseline = days[2 if kind == "SWAP" else 1]["date"]
    selected = choose()
    if expected is None:
        expected = states.count("full") - states.count("part") >= 2
    assert selected == (days[4]["date"] if expected else baseline)
    snap["learning_enabled"] = False
    assert choose() == baseline
    snap["learning_enabled"] = True
    days[4]["locked"] = True
    assert choose() == baseline
    return selected != baseline


if __name__ == "__main__":
    for k in ("SWAP", "POSTPONE"):
        decisions = [
            replay(s, k) for s in product(("full", "part", "none", "other"), repeat=4)
        ]
        print(k, len(decisions), sum(decisions))
