"""Paired synthetic screen for the user's selected model only."""

import asyncio
import hashlib
import json
import statistics
import time
from pathlib import Path

from app.evolve import agent31

ROOT = Path(__file__).parents[1]


async def run():
    raw = (ROOT.parent / "v3/model_selection/cases.json").read_text("utf8")
    if (
        hashlib.sha256(raw.encode()).hexdigest()
        != "645aacddb542687ba8f71ae290b5b3982d2070dc1c826a0c37a74e9f736e30ca"
    ):
        raise ValueError("fixture changed")
    data = json.loads(raw)[:20]
    path = ROOT / ("results/screen-" + agent31.MODEL + ".json")
    rows = json.loads(path.read_text("utf8"))["rows"] if path.exists() else []
    for q in data[len(rows) :]:
        assert q["source"] == "v3_synthetic"

        async def read(focus):
            return dict(
                **q["history"],
                options={k: k for k in ("keep", "short", "ask", "rest", "move")},
            )

        trace = []
        t = time.monotonic()
        result = await agent31.run_turn(
            "理解与规划", q["text"], read, trace, phase="screen"
        )
        if trace[-1]["status"] in (
            "configuration",
            "probe_required",
            "authentication",
            "balance",
            "budget",
            "rate",
            "parameters",
        ):
            break
        a, b = set(result.events if result else []), set(q["gold"]["events"])
        hit = len(a & b)
        rows.append(
            dict(
                id=q["id"],
                trace=trace,
                status=bool(result),
                output=result.model_dump() if result else None,
                intent=result.intent if result else None,
                expected=q["gold"]["intent"],
                precision=hit / len(a) if a else int(not b and result is not None),
                recall=hit / len(b) if b else int(not a and result is not None),
                f1=2 * hit / (len(a) + len(b)) if a or b else int(result is not None),
                tool=trace[0].get("tool") == "read_self",
                action=bool(result and result.choice == q["gold"]["action"]),
                minutes=bool(result and result.minutes == q["gold"]["minutes"]),
                ms=round(1000 * (time.monotonic() - t)),
            )
        )
        calls = [t for r in rows for t in r["trace"]]
        n = len(rows)
        summary = {
            key: statistics.mean(r[key] for r in rows)
            for key in (
                "precision",
                "recall",
                "f1",
                "status",
                "tool",
                "action",
                "minutes",
            )
        }
        classes = set(r["expected"] for r in rows)
        summary["macro_intent"] = statistics.mean(
            2
            * sum(r["intent"] == r["expected"] == k for r in rows)
            / sum(int(r["intent"] == k) + int(r["expected"] == k) for r in rows)
            for k in classes
        )
        times = sorted(r["ms"] for r in rows)
        cost = sum(t.get("estimated_micro_cny", 0) for t in calls) / 1e6
        summary.update(
            p50=statistics.median(times),
            p95=times[int(0.95 * n)],
            estimated_cny=cost,
            daily_100=100 * cost / n,
            daily_1000=1000 * cost / n,
        )
        path.write_text(
            json.dumps(dict(rows=rows, summary=summary), ensure_ascii=False, indent=2),
            "utf8",
        )
    print(len(rows), "scored")


if __name__ == "__main__":
    asyncio.run(run())
