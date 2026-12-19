"""Join daily plan edits to actual sets, including quick logs and full sessions."""

from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import select

from app.evolve.completion import actual_sets, evaluate
from app.models.workout import PlannedExercise, SessionExercise, WorkoutSession


async def observations(db, uid, today, *, trial=None, plan_id=None, trained_days=None):
    rows = await db.execute(
        select(
            WorkoutSession.trained_at,
            WorkoutSession.id,
            SessionExercise.exercise_id,
            SessionExercise.sets_data,
            WorkoutSession.day_of_week,
            WorkoutSession.plan_id,
            WorkoutSession.feedback_data,
        )
        .join(SessionExercise, SessionExercise.session_id == WorkoutSession.id)
        .order_by(SessionExercise.id)
        .where(
            WorkoutSession.user_id == uid,
            WorkoutSession.status == "completed",
            WorkoutSession.completed_at.between(*trial) if trial else True,
            WorkoutSession.trained_at.between(today - timedelta(days=28), today),
        )
    )
    counts = {}
    sources = {}
    for day, sid, exercise, sets, weekday, owner, feedback in rows:
        rows_for_exercise = list(actual_sets(sets))
        if not rows_for_exercise:
            continue
        if trained_days is not None:
            trained_days.add(str(day))
        if owner and weekday and weekday != day.isoweekday():
            continue
        if (feedback or {}).get("evolve_attribution") == "extra" or (
            owner and plan_id and owner != plan_id
        ):
            continue
        sources[sid] = bool(owner)
        counts.setdefault(str(day), {}).setdefault(sid, {}).setdefault(
            exercise, []
        ).extend(rows_for_exercise)
    counts = attributed(counts, sources)
    active = await db.scalar(
        select(WorkoutSession)
        .where(WorkoutSession.user_id == uid, WorkoutSession.status == "in_progress")
        .order_by(WorkoutSession.started_at.desc())
        .limit(1)
    )
    return counts, active


def attributed(counts, sources):
    """One owner per exercise/day. Never resolve ties using performance."""
    result = {}
    for day, sessions in counts.items():
        owners = {}
        for sid, items in sessions.items():
            for exercise in items:
                owners.setdefault(exercise, []).append(sid)
        for exercise, ids in owners.items():
            linked = [sid for sid in ids if sources[sid]]
            candidates = linked or ids
            if len(candidates) == 1:
                sid = candidates[0]
                result.setdefault(day, {}).setdefault(sid, {})[exercise] = sessions[
                    sid
                ][exercise]
    return result


def followed(changes, counts):
    return evaluate(changes, counts)["status"] == "complete"


def route_key(kind, source, target, items):
    return (
        kind,
        date.fromisoformat(source).weekday(),
        date.fromisoformat(target).weekday(),
        tuple(
            sorted(
                (x["id"], x["sets"], str(x.get("reps")), str(x.get("weight")))
                for x in items
            )
        ),
    )


def route_scores(history, counts, today):
    """Only matched sessions count. No entry is not evidence of failure."""
    samples = {}
    for h in history:
        if (
            h["kind"] not in {"SWAP", "POSTPONE"}
            or h.get("automatic")
            or not h["valid"]
            or h["stale"]
        ):
            continue
        source = h["date"]
        items = h["before"].get(source)
        if not items:
            continue
        for target, moved in h["after"].items():
            if (
                target == source
                or moved != items
                or not 1 <= (today - date.fromisoformat(target)).days <= 28
            ):
                continue
            key = route_key(h["kind"], source, target, items)
            status = evaluate({target: items}, counts)["status"]
            if status != "unknown":
                samples.setdefault(key, {})[target] = 1 if status == "complete" else -1
    scores = {}
    for k, by_day in samples.items():
        latest = sorted(by_day, reverse=True)
        if len(latest) < 2:
            continue
        # Require recent corroboration. A reversal must not be masked by older wins.
        a, b = latest[:2]
        if (
            by_day[a] != by_day[b]
            or (today - date.fromisoformat(a)).days > 14
            or (date.fromisoformat(a) - date.fromisoformat(b)).days > 14
        ):
            continue
        scores[k] = by_day[a] * sum(v == by_day[a] for v in by_day.values())
    return scores


def paused_actions(log, basis, now):
    """One undo pauses that kind of automation for seven days on this plan."""
    automatic = {}
    paused = set()
    for row in log:
        if row.base_plan_fingerprint != basis:
            continue
        data = row.payload_data
        if data.get("automatic"):
            automatic[row.id] = data.get("kind")
        if data["action"] == "resume_edits":
            paused.clear()
        elif data["action"] == "undo" and row.created_at > now - timedelta(days=7):
            kind = automatic.get(data.get("undo"))
            if kind:
                paused.add(kind)
    return sorted(paused)


async def planned_today(db, uid, plan, body):
    from app.evolve.rolling import schedule

    snapshot = await schedule(db, uid)
    day = snapshot["week"][0]
    if (
        body.rolling_revision != snapshot["revision"]
        or snapshot["blocked"]
        or not snapshot["base"]
        or snapshot["base"]["id"] != plan.id
        or day["done"]
        or not day["items"]
        or snapshot["weekday"] != body.day_of_week
        or day["cap"] is not None
        and day["minutes"] > day["cap"]
    ):
        raise HTTPException(409, "今天的安排已变化或超出可用时间，请刷新今日计划。")
    # Transient target objects only. Never edit the underlying workout plan.
    return [
        PlannedExercise(
            plan_id=plan.id,
            day_of_week=body.day_of_week,
            exercise_id=x["id"],
            sets=x["sets"],
            reps=x["reps"],
            rest_seconds=x["rest"],
            order_index=i,
            recommended_weight_kg=x["weight"],
        )
        for i, x in enumerate(day["items"])
    ]
