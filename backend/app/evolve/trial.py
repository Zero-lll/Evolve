"""Aggregate counts only. A trial begins with an explicit, authenticated action."""

from collections import Counter
from datetime import timedelta
from statistics import mean

from sqlalchemy import select

from app.evolve import execution, memory
from app.evolve.events import Metric
from app.evolve.rolling import digest, records, schedule
from app.models.agent import AgentProposal
from app.models.workout import WorkoutPlan
from app.services.training_lifecycle import TRAINING_TIMEZONE, lock_training_user


async def report(db, uid):
    log = await records(db, uid)
    begin = next(
        (x.created_at for x in log if x.payload_data["action"] == "trial"), None
    )
    if not begin:
        return {"active": False}
    end = min(memory.now(), begin + timedelta(days=14))
    actions = [x.payload_data for x in log if begin <= x.created_at <= end]
    counts = Counter(x["action"] for x in actions)
    captures = list(
        await db.scalars(
            select(AgentProposal).where(
                AgentProposal.user_id == uid,
                AgentProposal.proposal_type == memory.CAPTURE,
                AgentProposal.status == "applied",
                AgentProposal.applied_at.between(begin, end),
            )
        )
    )
    data = [x.result_data for x in captures]
    days = Counter(
        (
            x.applied_at.astimezone(TRAINING_TIMEZONE).date()
            - begin.astimezone(TRAINING_TIMEZONE).date()
        ).days
        + 1
        for x in captures
    )
    corrected = sum(bool(x.get("corrected")) for x in data)
    times = [x["capture_ms"] for x in data if x.get("capture_ms") is not None]
    until = end.astimezone(TRAINING_TIMEZONE).date()
    plan_id = await db.scalar(
        select(WorkoutPlan.id).where(
            WorkoutPlan.user_id == uid,
            WorkoutPlan.is_active,
            WorkoutPlan.hidden_at.is_(None),
        )
    )
    actual, _ = await execution.observations(
        db, uid, until, trial=(begin, end), plan_id=plan_id
    )
    edits = [
        p
        for p in log
        if begin <= p.created_at <= end
        and p.payload_data["action"] in ("accept", "candidate")
    ]
    revoked = {x.get("undo") for x in actions}
    automatic = [p for p in edits if p.payload_data.get("automatic")]
    accepted = [p for p in edits if not p.payload_data.get("automatic")]
    scheduled = {}
    for p in edits:
        if p.id not in revoked:
            scheduled.update(p.payload_data["changes"])
    scheduled = {
        day: items for day, items in scheduled.items() if items and day <= str(until)
    }
    seen = Counter(
        await db.scalars(
            select(Metric.action).where(
                Metric.user_id == uid,
                Metric.cohort == "trial",
                Metric.at.between(begin, end),
            )
        )
    )
    decisions = counts["keep"] + len(accepted)
    executions = sum(
        execution.followed({day: items}, actual) for day, items in scheduled.items()
    )
    return {
        "suggestions_seen": seen["suggestion"],
        "questions_seen": seen["question"],
        "accept_rate": len(accepted) / decisions if decisions else None,
        "reject_rate": counts["keep"] / decisions if decisions else None,
        "execution_rate": executions / len(scheduled) if scheduled else None,
        "active": True,
        "days": days,
        "records": len(data),
        "mean_ms": round(mean(times)) if times else None,
        "corrections": corrected,
        "correction_rate": corrected / len(data) if data else None,
        "acknowledged_questions": counts["dismiss"],
        "accepted": len(accepted),
        "rejected": counts["keep"],
        "executed_days": executions,
        "automatic": len(automatic),
        "automatic_undone": sum(p.id in revoked for p in automatic),
        "manual_undone": sum(p.id in revoked for p in accepted),
        "scheduled": len(scheduled),
        "unreasonable": counts["bad_plan"],
        "memory_errors": counts["bad_memory"],
    }


async def seen(db, uid, day):
    await lock_training_user(db, uid)
    snap = await schedule(db, uid)
    if not snap["trial"]:
        return
    row = next((x for x in snap["week"] if x["date"] == day), None)
    if not row:
        return
    for action, value in [
        ("question", snap["follow"]),
        (
            "suggestion",
            [x["id"] for x in snap["candidates"] if x["day"] == day]
            or (row["proposal"] if row["proposal"]["action"] != "keep" else None),
        ),
    ]:
        if not value:
            continue
        key = digest(
            [uid, day if action == "suggestion" else snap["today"], action, value]
        )
        if not await db.scalar(
            select(Metric.id).where(
                Metric.user_id == uid, Metric.cohort == "trial", Metric.flow == key
            )
        ):
            db.add(Metric(user_id=uid, cohort="trial", action=action, flow=key))
    await db.commit()
