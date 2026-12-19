"""Enumerate bounded permutations of existing sessions, never invent an exercise."""

from itertools import combinations, permutations

from fastapi import HTTPException

from app.evolve.daily import duration


def rotation(days, conflicts, excluded, validate):
    """Smallest feasible change, then least total displacement and calendar order."""
    if not 2 <= len(conflicts) <= 4 or excluded.intersection(conflicts):
        return None
    active = [
        k
        for k, d in days.items()
        if d["items"]
        and not (d["done"] or d["locked"] or d["override"] or k in excluded)
        and (k in conflicts or d["proposal"]["action"] == "keep")
    ]
    if not set(conflicts) <= set(active):
        return None
    pos = {k: i for i, k in enumerate(days)}
    extras = [k for k in active if k not in conflicts]
    for n in range(min(4, len(active)) - len(conflicts) + 1):
        valid = []
        for more in combinations(extras, n):
            keys = tuple(sorted([*conflicts, *more]))
            for src in permutations(keys):
                changes = {k: days[t]["items"] for k, t in zip(keys, src, strict=True)}
                if any(
                    days[k]["items"] == items
                    or (days[k]["cap"] is not None and duration(items) > days[k]["cap"])
                    for k, items in changes.items()
                ):
                    continue
                try:
                    validate(days, changes)
                except HTTPException:
                    continue
                distance = sum(
                    abs(pos[k] - pos[t]) for k, t in zip(keys, src, strict=True)
                )
                valid.append((distance, keys, src, changes))
        if valid:
            return min(valid, key=lambda x: x[:3])[-1]
    return None
