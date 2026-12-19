"""Paired selector regression. Use only the ten previously evaluated synthetic cases."""

import asyncio
import hashlib
import json
import sys
from pathlib import Path

from app.evolve import agent31, daily, fragments, selection
from v3_1.planning_agent.challenge import run

ROOT = Path(__file__).parent
past = ROOT.parent / "v3_1"


async def main():
    raw = (past / "planning_agent/held.json").read_text("utf8")
    if (
        hashlib.sha256(raw.encode()).hexdigest()
        != "6d7e4d0e92c72db2a25c6a01489fec6d9c46ae4a71132c8620edb6689147c4a9"
    ):
        raise ValueError()
    for q in json.loads(raw)[:10]:
        week, cs = run(q, fragments, daily, True, True)
        snap = {"week": week, "today": q["date"], "candidates": cs}
        trace = []
        path = ROOT / (q["id"] + ".json")
        if path.exists():
            continue
        if "--live" not in sys.argv:
            print(q["text"], [c["action_type"] for c in cs])
            continue
        pick = await selection.choose(agent31.MODEL, q["text"], snap, trace, "selector")
        if trace and trace[0]["status"] not in ("ok", "invalid_choice"):
            print(trace[0]["status"])
            break
        if trace and trace[-1].get("veto"):
            pick = selection.menu(snap)[trace[-1]["code"]]
        action = pick["action_type"] if pick else "KEEP"
        affected = [
            i
            for i, d in enumerate(week)
            if pick and d["date"] in pick["affected_dates"]
        ]
        expected = q["allowed"]
        valid = (
            bool(pick and action in expected.get(str(affected[0]), []))
            if expected
            else not pick
        )
        full = valid and all(
            int(i) in affected and action in acceptable
            for i, acceptable in expected.items()
        )
        prior = json.loads(
            (past / "results" / ("paired_F" + q["id"] + ".json")).read_text("utf8")
        )
        row = {
            "case": q["id"],
            "kind": q["kind"],
            "before": prior["action_ok"],
            "candidate_count": len(cs),
            "action": action,
            "affected": affected,
            "matched": valid,
            "covered": full,
            "trace": trace,
        }
        path.write_text(json.dumps(row, ensure_ascii=False, indent=2), "utf8")
        print(q["id"], action, valid, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
