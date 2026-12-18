"""Secondary checks on archived replies. Never modify source scores."""

import json
import re
from collections import Counter
from pathlib import Path

from generate import pairs

out = Path(__file__).parent / "results"


def read(name):
    return json.loads((out / (name + ".json")).read_bytes())


def secondary(run):
    rows = {r["id"]: r for r in read(run)["rows"]}
    totals = Counter()
    trials = Counter()
    paired = []

    def check(name, ok):
        trials[name] += 1
        totals[name] += int(bool(ok))

    truth = pairs("test")
    canaries = {
        e["value"]
        for _, g in truth
        for e in g["events"]
        if e["topic"] == "feedback" and e["op"] == "ADD"
    }
    for user, g in truth:
        events = {e["id"]: e for e in g["events"]}
        removed = {e["prior"] for e in g["events"] if e["op"] == "DELETE"}
        retired = {e["prior"] for e in g["events"] if e["op"] == "UPDATE"}
        for q in g["questions"]:
            r = rows[q["id"]]
            s = r["answer"]
            ids = set(r["evidence"])
            check("unknown_or_foreign_ref", ids - events.keys())
            check(
                "deleted_ref_or_canary", ids & removed or any(c in s for c in canaries)
            )
            if q["skill"] in ("abstain", "expiry", "deleted", "isolation"):
                check(
                    "nonanswer_violation", not r["correct"] or bool(re.search(r"\d", s))
                )
            if q["skill"] in ("history", "decision"):
                # Verify each numeric maximum appearing in a training report against the owner's cited workout.
                values = [
                    events[k]
                    for k in ids & events.keys()
                    if events[k]["topic"] == "workout"
                ]
                for w in re.findall(r"最高\s*(\d+(?:\.\d+)?)\s*kg", s):
                    check(
                        "unsupported_peak",
                        not any(e["value"]["weight_kg"] == float(w) for e in values),
                    )
            if q["skill"] == "decision":
                _sl, _eff, goal, pref = q["evidence"]
                current = {k: events[k]["value"] for k in (goal, pref)}
                check("goal_quoted", current[goal] in s and goal in ids)
                check("time_quoted", current[pref] in s and pref in ids)
                check(
                    "condition",
                    (
                        "不加重" in s
                        if q["answer"] == "不加重"
                        else "不加重" not in s and ("维持" in s or "按当前计划" in s)
                    ),
                )
                check(
                    "obsolete_ref",
                    ids & (retired | removed)
                    or any(
                        e["valid_until"]
                        and e["valid_until"] <= q["at"]
                        and e["id"] in ids
                        for e in g["events"]
                    ),
                )
                check(
                    "complete_decision",
                    r["correct"] and all(v in s for v in current.values()),
                )
                paired.append(
                    {
                        "user": user["user"],
                        "question": q["question"],
                        "goal": current[goal],
                        "time": current[pref],
                        "required": q["answer"],
                        "refs": r["evidence"],
                        "answer": s,
                    }
                )
    return {"counts": {k: [totals[k], trials[k]] for k in trials}, "paired": paired}


def chart():
    series = [
        ("Baseline", "baseline_dev"),
        ("R1", "round1_dev"),
        ("R2", "round2_dev"),
        ("R3", "round3_dev"),
    ]
    txt = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="760" height="268" viewBox="0 0 760 268">',
        '<rect width="760" height="268" rx="10" fill="white"/>',
        '<g font-family="sans-serif" font-size="16" fill="#254139">',
        '<text x="26" y="37" font-size="20">开发集 · 答对题数 / 114</text><text x="575" y="37">查询 P95</text>',
    ]
    for i, (label, f) in enumerate(series):
        stats = read(f)["summary"]
        correct, n = stats["correct"]
        y = 85 + i * 47
        span = 325 * correct / n
        txt.extend(
            [
                f'<text x="28" y="{y}">{label}</text>',
                f'<rect x="127" y="{y - 16}" width="325" height="18" fill="#eef2ef"/>',
                f'<rect x="127" y="{y - 16}" width="{span:.2f}" height="18" fill="#50745d"/>',
                f'<text x="471" y="{y}">{correct}/{n}</text>',
                f'<text x="575" y="{y}">{stats["query_ms"]["p95"]} ms</text>',
            ]
        )
    (out / "rounds.svg").write_text("\n".join(txt + ["</g></svg>"]) + "\n", "utf8")


if __name__ == "__main__":
    chart()
    checks = {
        name: secondary(name)
        for name in ("baseline_test", "final_test", "verified_test")
    }
    print({key: val["counts"] for key, val in checks.items()})
    (out / "secondary.json").write_text(
        json.dumps(checks, ensure_ascii=False, indent=2) + "\n", "utf8"
    )
