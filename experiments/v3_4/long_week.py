"""Independent oracle for whole multi-exercise session rotations up to seven dates."""

from datetime import date, timedelta
from itertools import permutations
from random import Random

from app.evolve import candidates, daily, rolling


def check(n, rng, force):
    days = [str(date(2027, 6, 7) + timedelta(days=i)) for i in range(n)]
    lengths = list(range(n, 0, -1)) if force else rng.sample(range(1, 12), n)
    caps = lengths[1:] + lengths[:1] if force else [rng.randint(1, 12) for _ in days]
    locked = None if force else rng.choice([None, None, n - 1])
    if locked is not None:
        caps[locked] = lengths[locked]
    conflict = [i for i in range(n) if caps[i] < lengths[i]]
    if len(conflict) < 2:
        return None
    weekly = []
    for i, k in enumerate(days):
        items = [
            {"id": f"{i}-{j}", "name": "练习", "sets": v, "rest": 60, "reps": "10"}
            for j, v in enumerate([lengths[i], 2])
        ]
        limit = 9 + 2 * caps[i]
        p = daily.recommend(
            items,
            {"available_time": {"value": {"minutes": limit}, "evidence": [str(i)]}},
            locked=i == locked,
        )
        weekly.append(
            {
                "date": k,
                "items": items,
                "done": False,
                "locked": i == locked,
                "override": None,
                "proposal": p,
                "cap": limit,
            }
        )
    snapshot = {
        "week": weekly,
        "today": days[0],
        "revision": "test",
        "events": [],
        "history": [],
        "base": {"id": "p"},
        "blocked": False,
        "weekly": None,
    }
    valid = []
    for order in permutations(range(n)):
        if locked is not None and order[locked] != locked:
            continue
        if any(lengths[x] > caps[i] for i, x in enumerate(order)):
            continue
        valid.append(
            (
                sum(i != x for i, x in enumerate(order)),
                sum(abs(i - x) for i, x in enumerate(order)),
            )
        )
    c = candidates.build(snapshot, rolling.validate, rolling.digest)[0]
    plan = [
        c["proposed_plan"].get(k, w["items"]) for k, w in zip(days, weekly, strict=True)
    ]
    assert all(
        5 + 2 * sum(v["sets"] for v in s) <= 9 + 2 * caps[i] for i, s in enumerate(plan)
    )
    if locked is not None:
        assert plan[locked] == weekly[locked]["items"]
    if not valid:
        return 0
    source = [w["items"] for w in weekly]
    actual = [source.index(s) for s in plan]
    assert sorted(actual) == list(range(n))
    cost = (
        sum(i != x for i, x in enumerate(actual)),
        sum(abs(i - x) for i, x in enumerate(actual)),
    )
    assert c["action_type"] == "RESCHEDULE" and cost == min(valid)
    return cost[0]


if __name__ == "__main__":
    rng = Random(57119)
    for n in [5, 6, 7]:
        assert check(n, rng, True) == n
        results = [check(n, rng, False) for _ in range(80)]
        print(
            n,
            sum(x is not None for x in results),
            sum(bool(x) for x in results),
            sum((x or 0) > 4 for x in results),
        )
