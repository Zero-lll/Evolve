"""Aggregate counts only. A trial begins with an explicit, authenticated action."""

from collections import Counter
from datetime import timedelta
from statistics import mean

from sqlalchemy import select

from app.evolve import memory
from app.evolve.rolling import records
from app.models.agent import AgentProposal
from app.models.workout import WorkoutSession
from app.services.training_lifecycle import TRAINING_TIMEZONE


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
    actual = {
        str(d)
        for d in await db.scalars(
            select(WorkoutSession.trained_at).where(
                WorkoutSession.user_id == uid,
                WorkoutSession.status == "completed",
                WorkoutSession.completed_at.between(begin, end),
            )
        )
    }
    accepted = [x for x in actions if x["action"] == "accept"]
    scheduled = [x for x in accepted if x["changes"].get(x["day"])]
    return {
        "active": True,
        "days": days,
        "records": len(data),
        "mean_ms": round(mean(times)) if times else None,
        "corrections": corrected,
        "correction_rate": corrected / len(data) if data else None,
        "acknowledged_questions": counts["dismiss"],
        "accepted": len(accepted),
        "rejected": counts["keep"],
        "executed_days": sum(x["day"] in actual for x in scheduled),
        "scheduled": len(scheduled),
        "unreasonable": counts["bad_plan"],
        "memory_errors": counts["bad_memory"],
    }
