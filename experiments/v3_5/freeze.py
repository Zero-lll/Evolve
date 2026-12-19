"""Independent exhaustive matching oracle and schedule cases, no product imports."""

import hashlib
import json
import random
from itertools import permutations
from pathlib import Path

rng = random.Random(510942)
rows = []
for i in range(360):
    n = rng.randint(1, 4)
    weight = rng.choice([0, 30, 45.5, 70])
    lower = rng.choice([5, 8, 10, 12])
    targets = [(weight, lower)] * n
    if i % 4 == 0:
        targets[0] = (weight + 5, lower - 2)
    original = [
        {
            "id": "press",
            "sets": 1,
            "reps": f"{r}-{r + 3}" if i % 2 else str(r),
            "weight": w or None,
        }
        for w, r in targets
    ]
    actual = [
        {
            "reps": max(1, r + rng.choice([0, 1, 2, -1])),
            "weight_kg": rng.choice([None, w, w + 1, max(0, w - 2)]),
        }
        for w, r in targets
    ]
    if i % 5 == 0:
        actual.pop()
    if i % 6 == 0:
        actual.append({"reps": lower + 7, "weight_kg": weight + 10})
    if i % 17 == 0:
        actual = []
    rng.shuffle(actual)

    def ok(allow_unknown, actual=actual, n=n, targets=targets):
        for order in permutations(actual, n):
            if all(
                a["reps"] >= r
                and (
                    not w
                    or (
                        a["weight_kg"] >= w
                        if a["weight_kg"] is not None
                        else allow_unknown
                    )
                )
                for (w, r), a in zip(targets, order, strict=True)
            ):
                return True
        return False

    status = (
        "complete" if ok(False) else "unknown" if not actual or ok(True) else "partial"
    )
    rows.append({"targets": original, "sets": actual, "status": status})
plans = []
for i in range(96):
    short = rng.randint(2, 5)
    mid = short + rng.randint(2, 4)
    long = mid + rng.randint(2, 4)
    cap = 5 + 4 * short + rng.randrange(4)
    cap2 = 5 + 4 * mid + rng.randrange(4)
    intent, action, text = [
        ("P", "SWAP", f"今天只有{cap}分钟，可以换天。"),
        ("T", "SHORTEN", f"今天只有{cap}分钟，不能调期。"),
        ("P", "REVIEW", f"后天只有{cap}分钟，今天最多{cap2}分钟。"),
        ("T", "ABSTAIN", f"今天只能练{cap}分钟，尽量保留。"),
        ("Q", "ABSTAIN", f"今天有{cap}分钟，请帮我看看。"),
        ("P", "ABSTAIN", f"今天最多{cap}分钟，别挪日子。"),
        ("K", "ABSTAIN", f"今天最多能训练{cap}分钟。"),
        ("P", "ABSTAIN", f"今天也许能练{cap}分钟，还没定。"),
    ][i % 8]
    plans.append(
        {
            "text": text,
            "layout": [long, 0, mid, 0, short, 0, 0],
            "reply": intent,
            "expected": action,
        }
    )
data = (
    json.dumps(
        {"sets": rows, "plans": plans}, ensure_ascii=False, separators=(",", ":")
    )
    + "\n"
)
p = Path(__file__).with_name("held.json")
if not p.exists():
    p.write_bytes(data.encode())
assert data == p.read_text("utf8")
print(hashlib.sha256(data.encode()).hexdigest())
