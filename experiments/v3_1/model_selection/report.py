"""Aggregate redacted synthetic usage. Never read credentials or account identifiers."""

import json
import sqlite3
import statistics
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).parents[1]
OUT = ROOT / "results"
PRIVATE = ROOT.parents[1] / ".venv"


def load(p):
    return json.loads(p.read_text("utf8"))


def save(name, x):
    (OUT / name).write_text(json.dumps(x, ensure_ascii=False, indent=2), "utf8")


def main():
    traces = []
    for p in OUT.glob("probe-*.json"):
        traces.extend(load(p)["trace"])
    screens = {}
    for p in OUT.glob("screen-*.json"):
        d = load(p)
        for row in d["rows"]:
            traces.extend(row["trace"])
        screens[p.stem[-4:]] = d["summary"]
    paired = {}
    for arm in "BCDEF":
        rows = [load(p) for p in sorted(OUT.glob("paired_" + arm + "*.json"))]
        for row in rows:
            traces.extend(row["trace"])
        paired[arm] = dict(
            n=len(rows),
            match=sum(r["action_ok"] for r in rows),
            candidate_or_keep=sum(r["feasible_candidate"] for r in rows),
            parsed=sum(bool(r["answer"]) for r in rows),
            median_ms=statistics.median(sum(t["ms"] for t in r["trace"]) for r in rows),
        )
    h5 = [
        json.loads(l)
        for l in (PRIVATE / "closeai-trace.jsonl").read_text("utf8").splitlines()
    ]
    for row in h5:
        traces.extend(t for t in row["trace"] if isinstance(t, dict))
    save("integrated.json", h5)
    with closing(
        sqlite3.connect((PRIVATE / "v3-budget.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as c:
        ids = {row[0] for row in c.execute("select id from closeai")}
    assert ids == {t["id"] for t in traces} and len(ids) == len(traces)
    totals = {
        k: sum(t.get(k, 0) for t in traces)
        for k in ("inputs", "outputs", "cached", "reserved", "estimated_micro_cny")
    }
    usd = (
        sum(
            (t.get("inputs", 0) * 0.31 + t.get("outputs", 0) * 1.22)
            * (0.8 if t["model"].endswith("1017") else 1)
            for t in traces
        )
        / 1e6
    )
    totals.update(
        requests=len(ids),
        http200=sum(t.get("http") == 200 for t in traces),
        list_usd=round(usd, 6),
        reference_cny=round(usd * 6.706, 5),
        probe_reserve=sum(
            t["reserved"]
            for t in traces
            if t["task"] in ("plain", "json")
            or any(
                t["id"] == v["id"]
                for p in OUT.glob("probe-*.json")
                for v in load(p)["trace"]
            )
        ),
    )
    print(totals, paired)
    save("commercial.json", dict(totals=totals, screen=screens, paired=paired))


if __name__ == "__main__":
    main()
