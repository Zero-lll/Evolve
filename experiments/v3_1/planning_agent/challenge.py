"""Frozen paired policy audit. Exercise fixtures are synthetic and contain no identities."""

import hashlib
import importlib.util
import json
import statistics
import time
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from app.evolve import candidates, daily, fragments, memory, rolling, state

ROOT = Path(__file__).parents[1]


def archive(name):
    src = ROOT.parents[1] / ".venv/ev31-base/backend/app/evolve" / (name + ".py")
    spec = importlib.util.spec_from_file_location("archived_" + name, src)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def item(n, sets):
    return dict(
        id=str(n),
        name=["卧推", "深蹲", "划船", "硬拉"][n],
        sets=sets,
        reps="8",
        rest=180,
        weight=None,
    )


def run(q, parser, policy, agent, context=False):
    from copy import deepcopy

    t = time.perf_counter()
    start = date.fromisoformat(q["date"])
    ev = []
    for i, x in enumerate(parser.signals(q["text"], start)):
        ev.append(
            dict(
                event_id=str(i),
                event_type=parser.TYPES.get(x["topic"], x["topic"]),
                effective_from=memory.start_of(x["date"]),
                effective_until=memory.expiry(x),
                reported_at=memory.start_of(str(start)),
                source="text",
                structured_fields=x["fields"],
                original_text=x["evidence"],
                confidence=1,
            )
        )
    layout = q["layout"]
    if q["prior"] == "progress":
        for i in (1, 4):
            day = start - timedelta(days=i)
            ev.append(
                dict(
                    event_id="eff" + str(i),
                    event_type="workout_performance",
                    effective_from=memory.start_of(str(day)),
                    effective_until=None,
                    reported_at=memory.start_of(str(day)),
                    source="text",
                    structured_fields={"delta": 2, "exercise_id": "0"},
                    original_text="卧推超额两次",
                    confidence=1,
                )
            )
    week = []
    for i, n in enumerate(layout):
        day = start + timedelta(days=i)
        items = [item(i % 4, n)] if n else []
        if i == 0 and q["pair"]:
            items.append(item(3, 2))
        current = state.project(ev, day)
        done = i in q["done"] or "workout_completion" in current
        locked = i in q["locks"]
        p = policy.recommend(items, current, done=done, locked=locked)
        week.append(
            dict(
                date=str(day),
                items=items,
                done=done,
                locked=locked,
                proposal=p,
                override=None,
                cap=p["cap"],
            )
        )
    orig = deepcopy(week)
    snap = dict(
        today=str(start),
        week=week,
        revision="frozen",
        history=[],
        base={"frequency": 3},
        blocked=False,
        events=ev,
        weekly=2 if q["prior"] == "weekly" else None,
        state={"completion": {"evidence": ["weeks"]}},
    )
    options = []
    if agent:
        options = candidates.build(snap, rolling.validate, rolling.digest)
    else:
        for row in week:
            p = row["proposal"]
            if p["action"] != "keep":
                act = {"rest": "REST", "short": "SHORTEN", "ask": "ASK"}[p["action"]]
                options.append(
                    dict(
                        action_type=act,
                        day=row["date"],
                        proposed_plan={row["date"]: p["items"]},
                        reason=p["reason"],
                        evidence_ids=p["evidence"],
                    )
                )
    if context:
        return week, options
    dates = [r["date"] for r in week]
    action = [r["action_type"] for r in options] or ["KEEP"]
    valid = True
    for c in options:
        changes = c["proposed_plan"]
        try:
            rolling.validate({r["date"]: r for r in week}, changes)
        except Exception:
            valid = False
        if not c["reason"] or not set(c["evidence_ids"]) <= {
            e["event_id"] for e in ev
        } | {"weeks"}:
            valid = False
    matched = (
        all(
            any(
                c["day"] == dates[int(i)] and c["action_type"] in accepted
                for c in options
            )
            for i, accepted in q["allowed"].items()
        )
        if q["allowed"]
        else not options
    )
    return dict(
        id=q["id"],
        kind=q["kind"],
        action=action,
        dates=[c["day"] for c in options],
        reasons=[c["reason"] for c in options],
        types=[x["event_type"] for x in ev],
        valid=valid,
        matched=matched,
        unchanged=orig == week,
        ok=matched and valid and orig == week,
        ms=round((time.perf_counter() - t) * 1000, 3),
    )


def compare(raw, label):
    for arm, parser, policy, agent in [
        ("A", archive("fragments"), archive("daily"), False),
        ("F_local", fragments, daily, True),
    ]:
        rows = [run(q, parser, policy, agent) for q in json.loads(raw)]
        counts = Counter(x["kind"] for x in rows if x["ok"])
        metrics = {
            k: sum(r[k] for r in rows) for k in ("ok", "valid", "unchanged", "matched")
        }
        metrics.update(
            n=len(rows),
            p50=statistics.median(x["ms"] for x in rows),
            by_kind=dict(counts),
        )
        (ROOT / "results" / (arm + "_" + label + ".json")).write_text(
            json.dumps(dict(metrics=metrics, rows=rows), ensure_ascii=False, indent=1),
            "utf8",
        )
        print(arm, metrics)


if __name__ == "__main__":
    import sys

    label = sys.argv[1]
    path = Path(__file__).with_name(
        "dev.json" if label.startswith("dev") else "held.json"
    )
    raw = path.read_text("utf8")
    assert (
        hashlib.sha256(raw.encode()).hexdigest()
        == path.with_suffix(".sha256").read_text().strip()
    )
    compare(raw, label)
