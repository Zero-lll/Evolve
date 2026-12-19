"""Local, exact per-set matching. No free text, weights or sets leave this module for AI."""

import math
import re
from collections import defaultdict


def actual_sets(data):
    """Keep the two measurements together, including an unreported load."""
    for row in data if isinstance(data, list) else ():
        if (
            not isinstance(row, dict)
            or type(row.get("reps")) is not int
            or not 1 <= row["reps"] <= 1000
        ):
            continue
        kg = row.get("weight_kg")
        if type(kg) not in (int, float) or not math.isfinite(kg) or not 0 <= kg <= 1000:
            kg = None
        yield (row["reps"], kg)


def minimum(value):
    if value is None or value == "":
        return 0
    m = re.fullmatch(r"\s*(\d{1,4})(?:\s*[-–—~至到]\s*(\d{1,4}))?\s*次?\s*", str(value))
    if m and 0 < int(m[1]) <= int(m[2] or m[1]) <= 1000:
        return int(m[1])
    return None


def matched(goals, records, *, unknown=False, reps=True, load=True):
    """Match each observed set at most once, including overlapping targets."""

    def fits(goal, row):
        count, kg = goal
        n, w = row
        return (
            not reps
            or count == 0
            or (unknown if count is None or n is None else n >= count)
        ) and (not load or not kg or (unknown if w is None else w >= kg))

    if not records:
        return 0
    if len(set(goals)) == 1:
        return min(len(goals), sum(fits(goals[0], row) for row in records))
    assigned = {}

    def place(i, seen):
        for j, row in enumerate(records):
            if j in seen or not fits(goals[i], row):
                continue
            seen.add(j)
            if j not in assigned or place(assigned[j], seen):
                assigned[j] = i
                return True
        return False

    return sum(place(i, set()) for i in range(len(goals)))


def evaluate(changes, observations):
    planned = verified = 0
    issues = set()
    for day, items in changes.items():
        goals = defaultdict(list)
        for item in items:
            goals[item["id"]].extend(
                [(minimum(item.get("reps")), item.get("weight") or 0)] * item["sets"]
            )
        for ex, target in goals.items():
            records = []
            for session in observations.get(day, {}).values():
                data = session.get(ex, [])
                # Legacy aggregate replays cannot establish weight or repetitions.
                records.extend([(None, None)] * data if type(data) is int else data)
            n = len(target)
            planned += n
            hits = matched(target, records)
            verified += hits
            if hits == n:
                continue
            if not records:
                issues.add("missing")
                continue
            if len(records) < n:
                issues.add("sets")
            if any(r is None for r, _ in target):
                issues.add("unsupported")
            if any(w for _, w in target) and any(w is None for _, w in records):
                issues.add("missing_weight")
            available = min(n, len(records))
            if matched(target, records, unknown=True, load=False) < available:
                issues.add("reps")
            if matched(target, records, unknown=True, reps=False) < available:
                issues.add("weight")
            if matched(
                target, records, unknown=True
            ) < available and not issues.intersection({"reps", "weight"}):
                issues.add("joint")
    if planned and verified == planned:
        status = "complete"
    elif issues.intersection({"sets", "reps", "weight", "joint"}):
        status = "partial"
    else:
        status = "unknown"
    return {
        "status": status,
        "planned": planned,
        "matched": verified,
        "issues": sorted(issues),
    }
