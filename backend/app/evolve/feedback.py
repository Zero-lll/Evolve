"""Read actual training outcomes and detect changes to the basis of a proposal."""

import hashlib
import json
from datetime import timedelta

from sqlalchemy import select

from app.models.workout import SessionExercise, WorkoutSession
from app.services.training_lifecycle import (
    TRAINING_TIMEZONE,
    training_today,
)
from app.services.workout_queries import sets_metrics


async def latest_feedback(db, uid):
    """Only explicitly submitted feedback from a recent completed session counts."""
    data = WorkoutSession.feedback_data
    session = await db.scalar(
        select(WorkoutSession)
        .where(
            WorkoutSession.user_id == uid,
            WorkoutSession.status == "completed",
            WorkoutSession.trained_at.between(
                training_today() - timedelta(days=2), training_today()
            ),
            (
                data["difficulty_feedback"].astext.in_(
                    ["too_easy", "just_right", "too_hard"]
                )
            )
            | (data["pain_level"].astext.in_([str(n) for n in range(1, 11)])),
        )
        .order_by(
            WorkoutSession.trained_at.desc(),
            WorkoutSession.completed_at.desc().nulls_last(),
            WorkoutSession.created_at.desc(),
        )
        .limit(1)
    )
    if not session:
        return None
    return {
        "id": session.id,
        "date": session.trained_at.isoformat(),
        "difficulty": session.feedback_data.get("difficulty_feedback"),
        "pain": str(session.feedback_data.get("pain_level", 0)) not in ("0", "None"),
    }


def feedback_key(record):
    if not record:
        return None
    return hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()


async def latest_execution(db, uid, decision, item, plan):
    """Resolve from source on every read so a correction or erasure cannot leave a derived fact."""
    row = (
        await db.execute(
            select(WorkoutSession, SessionExercise)
            .join(SessionExercise)
            .where(
                WorkoutSession.user_id == uid,
                WorkoutSession.status == "completed",
                WorkoutSession.trained_at.between(
                    decision.confirmed_at.astimezone(TRAINING_TIMEZONE).date(),
                    training_today(),
                ),
                WorkoutSession.completed_at > decision.confirmed_at,
                (WorkoutSession.plan_id == plan.id) | WorkoutSession.plan_id.is_(None),
                SessionExercise.exercise_id == item.exercise_id,
            )
            .order_by(
                WorkoutSession.trained_at.desc(), WorkoutSession.completed_at.desc()
            )
            .limit(1)
        )
    ).first()
    if not row:
        return None
    session, exercise = row
    sets, _, _ = sets_metrics(exercise.sets_data)
    if not sets:
        return None
    return {
        "id": session.id,
        "type": "execution",
        "date": session.trained_at.isoformat(),
        "sets": sets,
        "text": f"调整后记录的{item.exercise_name}完成 {sets} 组，计划为 {item.sets} 组",
    }
