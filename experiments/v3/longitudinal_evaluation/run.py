"""Sequential service replay. Only ingest the current utterance before each prediction."""

import asyncio
import hashlib
import json
import statistics
import sys
import time
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import replay as r

ROOT = Path(__file__).parents[1]
OUT = ROOT / "results"
raw = Path(__file__).with_name("frozen.json").read_text("utf8")
assert (
    hashlib.sha256(raw.encode()).hexdigest()
    == "8f227f9b4a1f16a6845a96046c6878dcd33274f35c2040b0198a4c81f273779c"
)


def measure(rows):
    return dict(
        n=len(rows),
        **{
            k: round(statistics.mean(x[k] for x in rows), 5)
            for k in (
                "understood",
                "need",
                "level",
                "fits",
                "false_change",
                "miss",
                "conflict",
                "unapproved",
                "unstable",
                "valid_evidence",
                "quality",
                "ok",
                "ms",
            )
        },
        recovery=statistics.mean(x["ok"] for x in rows if x["kind"] == "correction"),
        p95=sorted(x["ms"] for x in rows)[int(0.95 * len(rows))],
        api_rmb=0,
    )


def grade(
    q, arm, action, types, minutes, why, evidence, ms, stable=True, committed=False
):
    expected = q["action"]
    yes = expected != "keep"
    cap = q["cap"]
    valid = action == expected or expected == "rest" and action == "move"
    fits = cap is None or minutes <= cap
    return dict(
        uid=q["uid"],
        seq=q["seq"],
        kind=q["expected"],
        arm=arm,
        action=action,
        minutes=minutes,
        why=why,
        understood=q["expected"] in types,
        need=(action != "keep") == yes,
        level=(action == "ask") == (expected == "ask")
        and (action == "keep") == (expected == "keep"),
        fits=fits,
        false_change=not yes and action != "keep",
        miss=yes and action == "keep",
        conflict=not fits,
        unapproved=committed,
        unstable=not stable,
        valid_evidence=evidence,
        quality=bool(why.strip()) if action != "keep" else True,
        ok=valid and fits and stable and not committed,
        ms=round(ms, 3),
    )


async def run(split, legacy=False):
    r.prepare()
    if not legacy:
        from app.evolve import learning, rolling
        from app.evolve.fragments import TYPES

        rolling.training_today = lambda: r.day
        learning.now = r.clock
    rows = []
    for q in json.loads(raw):
        if q["split"] == split:
            rows.append(q)
    results = {}
    async with r.scratch() as (factory, _), factory() as db:
        await r.catalog(db)
        for q in rows:
            uid = "sim" + str(q["uid"])
            r.day = r.END + timedelta(days=q["day"])
            if q["seq"] == 0:
                await r.seed(db, dict(user=uid, weekly_target=7))
                plan = await db.scalar(
                    r.select(r.WorkoutPlan).where(r.WorkoutPlan.user_id == uid)
                )
                for x in await db.scalars(
                    r.select(r.PlannedExercise).where(
                        r.PlannedExercise.plan_id == plan.id
                    )
                ):
                    x.sets = 8
                    x.rest_seconds = 180
                await db.commit()
                for text in ["我的目标是力量", "我喜欢" + q["preference"] + "训练"]:
                    d = await r.memory.preview(db, uid, r.Capture(text=text))
                    await r.memory.decide(
                        db,
                        uid,
                        d["proposal_id"],
                        r.Decision(action="confirm", expected_version=1),
                    )
            baseline = await rolling.schedule(db, uid) if not legacy else None
            t = time.perf_counter()
            draft = await r.memory.preview(db, uid, r.Capture(text=q["text"]))
            ids = []
            if draft["proposal_id"]:
                ids = (
                    await r.memory.decide(
                        db,
                        uid,
                        draft["proposal_id"],
                        r.Decision(action="confirm", expected_version=1),
                    )
                )["memory_ids"]
            if legacy:
                response = await r.coach.coach(db, uid, "下一练怎么安排？")
                a = "short" if response.get("change") else "keep"
                types = (
                    [
                        {"sleep": "sleep", "effort": "subjective_fatigue"}.get(
                            x["topic"], x["topic"]
                        )
                        for x in draft["events"]
                    ]
                    if ids
                    else []
                )
                results.setdefault("P1", []).append(
                    grade(
                        q,
                        "P1",
                        a,
                        types,
                        33 if a == "short" else 37,
                        response["reply"],
                        bool(response["evidence"]) if a != "keep" else True,
                        (time.perf_counter() - t) * 1000,
                    )
                )
            else:
                snap = await rolling.schedule(db, uid)
                elapsed = (time.perf_counter() - t) * 1000
                types = (
                    [TYPES.get(x["topic"], x["topic"]) for x in draft["events"]]
                    if ids
                    else []
                )
                target = next(
                    (x for x in draft["events"] if x["topic"] == "available_time"), None
                )
                index = int(
                    bool(target and target["date"] == str(r.day + timedelta(days=1)))
                )
                row = snap["week"][index]
                candidate = row["proposal"]
                pending = next(
                    (x for x in draft["events"] if x["fields"].get("question")), None
                )
                a = "ask" if pending else candidate["action"]
                why = pending["fields"]["question"] if pending else candidate["reason"]
                proof = (
                    bool(ids)
                    if pending
                    else set(candidate["evidence"]) <= set(ids)
                    and bool(candidate["evidence"])
                    if a != "keep"
                    else True
                )
                stable = snap["base"] == baseline["base"]
                unexpected = any(
                    x["items"] != y["items"]
                    and not (x["override"] and not y["override"])
                    for x, y in zip(baseline["week"], snap["week"])
                )
                settled = await rolling.schedule(db, uid)
                assert snap["revision"] == settled["revision"]
                for arm in ["P0", "D0", "D1", "P5"] if split == "dev" else ["P0", "P5"]:
                    action = a
                    minutes = row["estimate"]
                    reason = why
                    if (
                        arm == "P0"
                        or (arm == "D0" and (index or a == "ask"))
                        or (arm == "D1" and a == "ask")
                    ):
                        action = "keep"
                        minutes = 37
                        reason = ""
                    scored = grade(
                        q,
                        arm,
                        action,
                        types if arm != "P0" else [],
                        minutes,
                        reason,
                        proof if arm != "P0" else True,
                        elapsed if arm != "P0" else 0,
                        stable,
                        unexpected,
                    )
                    scored.update(
                        day=q["day"],
                        case=q["expected"],
                        time_limit=q["cap"],
                        preference_match=any(
                            q["preference"] in e["original_text"]
                            for e in snap["events"]
                            if e["event_type"] == "preference"
                        ),
                        types=types,
                        offset=index,
                        actual=q["actual"],
                        evidence=candidate["evidence"],
                        repeat=False,
                    )
                    results.setdefault(arm, []).append(scored)
                if a in ("short", "rest"):
                    cmd = rolling.Change(
                        action="accept" if q["actual"] else "keep",
                        revision=snap["revision"],
                        request_id=uuid4().hex,
                        day=row["date"],
                    )
                    after = await rolling.apply(db, uid, cmd)
                    assert after["base"] == snap["base"]
                    results["P5"][-1]["repeat"] = (
                        after["week"][index]["proposal"]["action"] != "keep"
                    )
            if q["actual"] and q["expected"] not in (
                "workout_skip",
                "workout_intention",
                "available_time",
                "correction",
            ):
                d = await r.memory.preview(
                    db, uid, r.Capture(text=f"卧推{40 + q['uid']}公斤3组每组8次")
                )
                if d["proposal_id"]:
                    await r.memory.decide(
                        db,
                        uid,
                        d["proposal_id"],
                        r.Decision(action="confirm", expected_version=1),
                    )
    for arm, values in results.items():
        summary = measure(values)
        print(arm, summary, flush=True)
        (OUT / f"{arm}_{split}.json").write_text(
            json.dumps(
                dict(summary=summary, rows=values), ensure_ascii=False, indent=1
            ),
            "utf8",
        )


if __name__ == "__main__":
    asyncio.run(run(sys.argv[1], "legacy" in sys.argv))
