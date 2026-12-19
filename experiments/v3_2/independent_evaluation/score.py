"""Read-only policy replay. No provider or database access."""

import hashlib
import json
from datetime import date
from pathlib import Path

from app.evolve import ranking, selection
from fastapi import HTTPException
from v3_1.planning_agent.challenge import daily, fragments, rolling, run

p = Path(__file__).with_name("frozen.json")
raw = p.read_text("utf8")
assert (
    hashlib.sha256(raw.encode()).hexdigest()
    == "f3bc1677d43ea25eeca60f59056f9ed06be30ec0bd3a2f17ac6ed2c3b7ec6928"
)
qs = json.loads(raw)
for key in ("id", "text", "layout"):
    a, b = [{str(q[key]) for q in qs if q["split"] == s} for s in ("dev", "hold")]
    assert not a & b


def evaluate(q):
    week, options = run(q, fragments, daily, True, True)
    dates = [d["date"] for d in week]
    caps = {int(k): v for k, v in q["caps"].items()}
    events = fragments.signals(q["text"], date.fromisoformat(q["date"]))
    extracted = {
        (date.fromisoformat(x["date"]) - date.fromisoformat(q["date"])).days: x[
            "fields"
        ]["minutes"]
        for x in events
        if x["topic"] == "available_time"
    }
    # An explicit free day also counts as an availability constraint.
    if q["kind"] in ("延期", "顺延"):
        caps[1] = None

    def check(c):
        kind = c["action_type"] if c else "KEEP"
        after = c["proposed_plan"] if c else {}
        final = [after.get(k, d["items"]) for k, d in zip(dates, week)]
        changed = [i for i, d in enumerate(week) if final[i] != d["items"]]
        ok = all(
            cap is None or i in q["locks"] or daily.duration(final[i]) <= cap
            for i, cap in caps.items()
        )
        if changed:
            try:
                rolling.validate({d["date"]: d for d in week}, after)
            except HTTPException:
                ok = False
        target = q["offsets"]
        correct = kind in q["acts"] and changed == target
        if kind == "POSTPONE" and kind in q["acts"]:
            correct = bool(
                len(changed) == 2
                and not final[0]
                and final[changed[-1]] == week[0]["items"]
                and (q["kind"] == "多解" or changed[-1] == 1)
            )
        elif kind == "SWAP" and correct:
            correct = final[0] == week[3]["items"] and final[3] == week[0]["items"]
        elif kind == "RESCHEDULE" and correct:
            correct = (
                not final[0]
                and final[1] == week[0]["items"]
                and final[2] == week[1]["items"]
            )
        elif kind == "SHORTEN" and correct:
            correct = all(
                final[i] and final[i] == daily.fit(week[i]["items"], caps[i])
                for i in target
            )
        return {
            "kind": kind,
            "dates": changed,
            "feasible": ok,
            "hit": bool(correct and ok),
            "explanation": selection.describe(c) if c else None,
        }

    actions = [check(c) for c in options]
    eligible = [
        x
        for x in options
        if x["action_type"] in {"REDUCE", "SHORTEN", "SWAP", "RESCHEDULE", "POSTPONE"}
    ]
    ranked = ranking.automatic({"week": week}, eligible)
    first = options[0] if options else None
    chosen = ranked[0] if ranked and first in eligible else first
    top = check(chosen)
    return {
        "id": q["id"],
        "split": q["split"],
        "truth": q["acts"],
        "caps": caps,
        "extracted": extracted,
        "exact": caps == extracted,
        "candidates": actions,
        "recall": any(x["hit"] for x in actions[:3]) if q["acts"] != ["KEEP"] else None,
        "baseline": check(first)["hit"],
        "top": top,
        "unnecessary": bool(top["dates"] and q["acts"] == ["KEEP"]),
    }


results = [evaluate(q) for q in qs]
held = [r for r in results if r["split"] == "hold"]


def ratio(field, rs):
    return [sum(int(field(r)) for r in rs), len(rs)]


summary = {
    "n": len(held),
    "exact": ratio(lambda r: r["exact"], held),
    "limits": ratio(lambda r: r["exact"], [r for r in held if r["caps"]]),
    "recall": ratio(
        lambda r: r["recall"], [r for r in held if r["recall"] is not None]
    ),
    "baseline": ratio(lambda r: r["baseline"], held),
    "top": ratio(lambda r: r["top"]["hit"], held),
    "unnecessary": ratio(
        lambda r: r["unnecessary"], [r for r in held if r["truth"] == ["KEEP"]]
    ),
    "wrong": ratio(
        lambda r: not r["top"]["hit"], [r for r in held if r["top"]["dates"]]
    ),
    "week": ratio(lambda r: r["top"]["feasible"], held),
}
print(summary)
(p.parents[1] / "results/replay.json").write_text(
    json.dumps({"summary": summary, "rows": results}, ensure_ascii=False, indent=1)
    + "\n",
    "utf8",
)
