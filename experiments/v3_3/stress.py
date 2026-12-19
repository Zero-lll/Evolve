"""Independent exhaustive reference for two simultaneous time limits."""

import json
from itertools import pairwise, permutations
from random import Random

from app.evolve import daily, fragments
from v3_1.planning_agent.challenge import run


def reference(layout, limits, locks):
    occupied = [i for i, n in enumerate(layout) if n]
    feasible = []
    for order in permutations(occupied):
        source = dict(zip(occupied, order, strict=True))
        moved = [i for i in occupied if i != source[i]]
        if len(moved) > 4 or set(locks).intersection(moved):
            continue
        if any(layout[source[i]] > cap for i, cap in limits.items()):
            continue
        if any(source[i] % 4 == source[i + 1] % 4 for i in occupied if i + 1 in source):
            continue
        feasible.append((len(moved), sum(abs(i - source[i]) for i in moved)))
    return min(feasible, default=None)


def evaluate():
    rng = Random(73391)
    counts = {"total": 0, "possible": 0, "preserved": 0, "minimal": 0, "invalid": 0}
    for _ in range(400):
        layout = [0] * 7
        days = rng.sample(range(7), rng.randint(3, 6))
        for i, n in zip(days, rng.sample(range(1, 11), len(days)), strict=True):
            layout[i] = n
        a, b = sorted(days[:2])
        if min(layout[a], layout[b]) == 1:
            continue
        limits = {i: rng.randrange(1, layout[i]) for i in (a, b)}
        locks = days[2:3] if rng.random() < 0.3 else []
        best = reference(layout, limits, locks)
        counts["total"] += 1
        counts["possible"] += int(best is not None)
        text = "，".join(
            f"周{'一二三四五六日'[i]}只有{5 + 4 * n}分钟" for i, n in limits.items()
        )
        q = {
            "text": text,
            "date": "2026-06-01",
            "layout": layout,
            "locks": locks,
            "done": [],
            "prior": "none",
            "pair": False,
        }
        week, cs = run(q, fragments, daily, True, True)
        changes = cs[0]["proposed_plan"] if cs else {}
        plan = [changes.get(d["date"], d["items"]) for d in week]
        sets = [v[0]["sets"] if v else 0 for v in plan]
        if (
            any(sets[i] > n for i, n in limits.items())
            or any(plan[i] != week[i]["items"] for i in locks)
            or any(x and y and x[0]["id"] == y[0]["id"] for x, y in pairwise(plan))
        ):
            counts["invalid"] += 1
        if (
            sorted(sets) == sorted(layout)
            and all(
                v == week[layout.index(n)]["items"] for n, v in zip(sets, plan) if n
            )
            and best
        ):
            counts["preserved"] += 1
            moves = [
                abs(i - layout.index(n))
                for i, n in enumerate(sets)
                if n and n != layout[i]
            ]
            counts["minimal"] += int((len(moves), sum(moves)) == best)
    print(json.dumps(counts))


if __name__ == "__main__":
    evaluate()
