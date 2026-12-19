"""Offline only. Read actual recorded answers and keep abstentions in denominators."""

import json
from math import ceil
from pathlib import Path
from statistics import median

from confirm import cases as second
from final import resolve, scene, test
from local import cases as first

root = Path(__file__).parent
seen = set()
all_rows = []
report = {}
for folder, questions, arms in (
    ("paired", first, "AB"),
    ("confirm", second, "AC"),
    ("final", [dict(scene(i), gold=x) for i, (_, x) in enumerate(test)], "AC"),
):
    answers = [q["gold"] for q in questions]
    for q in questions:
        assert q["text"] not in seen
        seen.add(q["text"])
    for arm in arms:
        rows = [
            json.loads((root / folder / f"{i:02d}-{arm}.json").read_text("utf8"))
            for i in range(len(questions))
        ]
        assert all(
            r["index"] == i
            and r["arm"] == arm
            and r["status"] == "ok"
            and r["mode"] == "api"
            and r["served"] == "deepseek-v4.1-flash-1214"
            for i, r in enumerate(rows)
        )
        if folder == "final" and arm == "C":
            assert all(
                resolve(scene(i), r["intent"]) == r["prediction"]
                for i, r in enumerate(rows)
            )
        all_rows.extend(rows)
        raw = [r["prediction"] for r in rows]
        target = [
            "P" if x in ("R", "S") and folder == "confirm" and arm == "C" else x
            for x in answers
        ]
        ms = sorted(r["ms"] for r in rows)
        report[folder + arm] = {
            "n": len(rows),
            "hits": sum(a == b for a, b in zip(raw, target, strict=True)),
            "wrong_trim": sum(
                a == "T" and b != "T" for a, b in zip(raw, target, strict=True)
            ),
            "correct_trim": sum(
                a == b == "T" for a, b in zip(raw, target, strict=True)
            ),
            "required_trim": answers.count("T"),
            "null": raw.count(None),
            "p50_ms": median(ms),
            "p95_ms": ms[ceil(len(ms) * 0.95) - 1],
        }
        if folder == "confirm" and arm == "C":
            local = json.loads((root / "blind_local.json").read_text("utf8"))
            report["confirmC"]["both_intent_and_local_correct"] = sum(
                a == b and x == y
                for a, b, x, y in zip(raw, target, local, answers, strict=True)
            )
report["totals"] = {
    k: sum(r[k] for r in all_rows)
    for k in ["inputs", "outputs", "reserved", "estimated_micro_cny"]
}
report["totals"]["calls"] = len(all_rows)
assert report["totals"]["reserved"] <= 1000000
out = json.dumps(report, indent=2) + "\n"
print(out)
p = root / "metrics.json"
if not p.exists():
    p.write_bytes(out.encode())
assert p.read_text("utf8") == out
