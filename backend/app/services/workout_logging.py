"""Shared RepLoop workout validation and transaction-neutral history logging."""

from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.exercise import Exercise
from app.models.profile import UserProfile
from app.models.workout import SessionExercise, WorkoutPlan, WorkoutSession
from app.schemas.workout import WorkoutSessionCreate
from app.services.custom_exercises import visible_exercise
from app.services.exercise_energy import classification_snapshot
from app.services.training_lifecycle import lock_training_user


async def validate_owned_exercises(db, user_id, exercise_ids):
    if not exercise_ids:
        return {}
    rows = (
        (
            await db.execute(
                select(Exercise).where(
                    Exercise.id.in_(exercise_ids),
                    Exercise.is_active.is_(True),
                    visible_exercise(user_id),
                )
            )
        )
        .scalars()
        .all()
    )
    if len(rows) != len(exercise_ids):
        raise HTTPException(422, "动作不存在、已停用或不属于当前用户")
    profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
    if profile is not None:
        from app.services.personalized_planner import is_exercise_compatible

        if any(not is_exercise_compatible(profile, row) for row in rows):
            raise HTTPException(409, "动作与当前健康或训练条件存在冲突，请先复核")
    return {row.id: row for row in rows}


async def stage_manual_session(db: AsyncSession, user_id: str, body: WorkoutSessionCreate, *, session_key: str | None = None):
    """Shared validation and staging. The caller owns the transaction."""
    await lock_training_user(db, user_id)
    catalog = await validate_owned_exercises(db, user_id, {item.exercise_id for item in body.exercises})
    plan_name = None
    if body.plan_id:
        plan = await db.scalar(
            select(WorkoutPlan).where(
                WorkoutPlan.id == body.plan_id,
                WorkoutPlan.user_id == user_id,
            )
        )
        if not plan:
            raise HTTPException(status_code=404, detail="训练计划不存在")
        plan_name = plan.name
    now = datetime.now(UTC)
    session = WorkoutSession(
        user_id=user_id,
        plan_id=body.plan_id,
        plan_name=plan_name,
        status="completed",
        trained_at=body.trained_at,
        duration_min=body.duration_min,
        notes=body.notes,
        started_at=now,
        completed_at=now,
    )
    if session_key:
        session.id = session_key
    db.add(session)
    await db.flush()

    for ex in body.exercises:
        db.add(
            SessionExercise(
                session_id=session.id,
                exercise_id=ex.exercise_id,
                exercise_name=catalog[ex.exercise_id].name_zh,
                **classification_snapshot(catalog[ex.exercise_id]),
                target_sets=len(ex.sets_data),
                sets_data=[s.model_dump() for s in ex.sets_data],
            )
        )

    return session
