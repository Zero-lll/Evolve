"""Offline regression against the archived synthetic scenarios. Never call a provider."""

import json
from datetime import date, timedelta

from compare import ROOT, daily, fragments, past, run
from v3_1.longitudinal_evaluation.unseen import TYPES, queries


def replay():
    cases = json.loads((past / "planning_agent/held.json").read_text("utf8"))
    old = json.loads((past / "results/F_local_held.json").read_text("utf8"))["rows"]
    current = [run(q, fragments, daily, True) for q in cases]
    assert [r["id"] for r in old] == [q["id"] for q in cases]
    summary = {}
    for label, rows in [("baseline", old), ("revision", current)]:
        summary[label] = {
            k: sum(r[k] for r in rows) for k in ("valid", "unchanged", "ok")
        }
        summary[label]["n"] = len(rows)
        summary[label]["first_action"] = sum(
            r["action"][0] in q["allowed"].get("0", ["KEEP"])
            for r, q in zip(rows, cases)
            if not q["allowed"] or "0" in q["allowed"]
        )
        summary[label]["first_action_n"] = sum(
            not q["allowed"] or "0" in q["allowed"] for q in cases
        )
    day = date(2026, 7, 6)
    out = []
    for text, topic, offset, value in queries:
        got = fragments.signals(text, day)
        hit = any(
            TYPES.get(e["topic"], e["topic"]) == topic
            and e["date"] == str(day + timedelta(days=offset))
            and e["fields"].get("minutes", e["fields"].get("window")) == value
            for e in got
        )
        out.append({"text": text, "target": [topic, offset, value], "hit": hit})
    summary["semantic_hits"] = sum(x["hit"] for x in out)
    for name, obj in [("semantics", out), ("offline", summary)]:
        (ROOT / (name + ".json")).write_text(
            json.dumps(obj, ensure_ascii=False, indent=2) + "\n", "utf8"
        )
    print(summary)


if __name__ == "__main__":
    replay()
