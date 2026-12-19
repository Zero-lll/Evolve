"""Join daily plan edits to actual sets, including quick logs and full sessions."""

from collections import Counter
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import select

from app.models.workout import PlannedExercise, SessionExercise, WorkoutSession
from app.services.workout_queries import sets_metrics


async def observations(db, uid, today, *, trial=None):
    rows = await db.execute(
        select(
            WorkoutSession.trained_at,
            WorkoutSession.id,
            SessionExercise.exercise_id,
            SessionExercise.sets_data,
        )
        .join(SessionExercise, SessionExercise.session_id == WorkoutSession.id)
        .where(
            WorkoutSession.user_id == uid,
            WorkoutSession.status == "completed",
            WorkoutSession.completed_at.between(*trial) if trial else True,
            WorkoutSession.trained_at.between(today - timedelta(days=28), today),
        )
    )
    counts = {}
    for day, sid, exercise, sets in rows:
        n = sets_metrics(sets)[0]
        if n:
            counts.setdefault(str(day), {}).setdefault(sid, Counter())[exercise] += n
    active = await db.scalar(
        select(WorkoutSession)
        .where(WorkoutSession.user_id == uid, WorkoutSession.status == "in_progress")
        .order_by(WorkoutSession.started_at.desc())
        .limit(1)
    )
    return counts, active


def followed(changes, counts):
    """Every prescribed exercise and set must be present. Rest alone is not proof."""
    training = {day: items for day, items in changes.items() if items}
    if not training:
        return False
    for day, items in training.items():
        target = Counter()
        for item in items:
            target[item["id"]] += item["sets"]
        performed = Counter()
        for session in counts.get(day, {}).values():
            performed.update(session)
        if not target <= performed:
            return False
    return True


def route_key(kind, source, target, items):
    return (
        kind,
        date.fromisoformat(source).weekday(),
        date.fromisoformat(target).weekday(),
        tuple(sorted((x["id"], x["sets"]) for x in items)),
    )


def route_scores(history, counts, today):
    """Only matched sessions count. No entry is not evidence of failure."""
    scores = Counter()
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
            if followed({target: items}, counts):
                scores[key] += 1
            elif any(
                session.get(x["id"], 0) > 0
                for session in counts.get(target, {}).values()
                for x in items
            ):
                scores[key] -= 1
    return {k: v for k, v in scores.items() if abs(v) >= 2}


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
