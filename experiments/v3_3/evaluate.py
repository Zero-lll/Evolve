"""Frozen semantic-to-plan replay. Runs with either version of the server on PYTHONPATH."""

import hashlib
import json
import sys
from datetime import date
from pathlib import Path

from app.evolve import daily, fragments
from v3_1.planning_agent.challenge import run

root = Path(__file__).parent


def score(q):
    t = date.fromisoformat(q["date"])
    parsed = fragments.signals(q["text"], t)
    caps = {
        str((date.fromisoformat(e["date"]) - t).days): e["fields"]["minutes"]
        for e in parsed
        if e["topic"] == "available_time"
    }
    week, cs = run(
        dict(q, pair=False, prior="none", done=[]), fragments, daily, True, True
    )
    dates = [d["date"] for d in week]

    def check(c):
        action = c["action_type"] if c else "KEEP"
        changes = c["proposed_plan"] if c else {}
        final = [changes.get(k, d["items"]) for k, d in zip(dates, week)]
        expected = []
        for entry in q["final"]:
            if entry is None:
                expected.append([])
            else:
                j, n = entry
                expected.append([{**week[j]["items"][0], "sets": n}])
        safe = all(final[j] == week[j]["items"] for j in q["locks"]) and all(
            cap is None or int(k) in q["locks"] or daily.duration(final[int(k)]) <= cap
            for k, cap in q["limits"].items()
        )
        for j, items in enumerate(final):
            if items and not week[j]["items"]:
                safe &= all(not final[z] for z in (j - 1, j + 1) if 0 <= z < 7)
        hit = action == q["kind"] and expected == final and safe
        return {
            "action": action,
            "hit": bool(hit),
            "safe": bool(safe),
            "changed": [i for i in range(7) if final[i] != week[i]["items"]],
        }

    top = check(cs[0] if cs else None)
    return {
        "id": q["id"],
        "group": q["case"],
        "exact": caps == q["limits"],
        "caps": caps,
        "top": top,
        "recall": any(check(c)["hit"] for c in cs[:3]) if q["kind"] != "KEEP" else None,
        "joint": top["hit"] and caps == q["limits"],
        "unneeded": bool(top["changed"]) if q["kind"] in ("KEEP", "ASK") else None,
    }


raw = (root / "frozen.json").read_text("utf8")
assert (
    hashlib.sha256(raw.encode()).hexdigest()
    == "b98b3e1540328d500fb13b1012e5529fa5016582e4b626624933251afdc8efe5"
)
data = json.loads(raw)
rows = [score(q) for q in data]
summary = {
    k: sum(bool(r[k]) for r in rows) for k in ("exact", "joint", "recall", "unneeded")
}
summary.update(
    n=len(rows),
    top=sum(r["top"]["hit"] for r in rows),
    unsafe_changes=sum(
        bool(r["top"]["changed"]) and not r["top"]["safe"] for r in rows
    ),
    recall_n=sum(r["recall"] is not None for r in rows),
    no_edit_n=sum(r["unneeded"] is not None for r in rows),
)
print(summary)
if len(sys.argv) > 1:
    out = root / (sys.argv[1] + ".json")
    report = (
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1)
        + "\n"
    )
    if out.exists():
        assert out.read_text("utf8") == report
    else:
        out.write_text(report, "utf8")
