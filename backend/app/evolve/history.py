"""Read the signed-in user’s original meal, weight and training journals."""

import re
from datetime import timedelta

from sqlalchemy import select, tuple_

from app.evolve.memory import now, start_of
from app.models.exercise import Exercise
from app.models.meal import MealItem, MealLog
from app.models.profile import WeightLog
from app.models.workout import SessionExercise, WorkoutSession
from app.services.custom_exercises import visible_exercise
from app.services.training_lifecycle import (
    TRAINING_TIMEZONE,
    training_today,
)
from app.services.workout_queries import sets_metrics


async def journal_entries(db, uid, fact, question, day):
    """Look up current records in RepLoop itself, even when no memory was captured."""
    if fact == "weight":
        query = select(WeightLog).where(
            WeightLog.user_id == uid, WeightLog.recorded_at <= now()
        )
        if day:
            start = start_of(day.isoformat())
            query = query.where(
                WeightLog.recorded_at >= start,
                WeightLog.recorded_at < start + timedelta(days=1),
            )
        logs = await db.scalars(query.order_by(WeightLog.recorded_at.desc()).limit(3))
        return [
            {
                "type": "weight",
                "id": x.id,
                "date": x.recorded_at.astimezone(TRAINING_TIMEZONE).date(),
                "text": f"体重 {x.weight_kg:g} kg",
            }
            for x in logs
        ]
    if fact == "meal_note":
        meal = re.search("早餐|午餐|晚餐|加餐", question)
        query = select(MealLog).where(
            MealLog.user_id == uid, MealLog.logged_at <= training_today()
        )
        if day:
            query = query.where(MealLog.logged_at == day)
        if meal:
            query = query.where(MealLog.meal_type == meal[0])
        logs = list(
            await db.scalars(
                query.order_by(
                    MealLog.logged_at.desc(), MealLog.created_at.desc()
                ).limit(3)
            )
        )
        foods = {}
        for item in await db.scalars(
            select(MealItem).where(MealItem.meal_id.in_([x.id for x in logs]))
        ):
            foods.setdefault(item.meal_id, []).append(
                f"{item.food_name} {item.amount_g:g} 克"
            )
        return [
            {
                "type": "meal",
                "id": x.id,
                "date": x.logged_at,
                "text": x.meal_type + "吃了" + "、".join(foods[x.id]),
            }
            for x in logs
            if x.id in foods
        ]
    return []


async def named_movement(db, uid, question):
    names = (
        await db.scalars(select(Exercise.name_zh).where(visible_exercise(uid)))
    ).all()
    return max(
        (
            n
            for n in [*names, "卧推", "深蹲", "硬拉", "引体向上", "俯卧撑"]
            if n and n in question
        ),
        key=len,
        default=None,
    )


async def workout_history(db, uid, question, day, session_id, exercise_id):
    q = (
        select(WorkoutSession, SessionExercise)
        .join(SessionExercise)
        .where(
            WorkoutSession.user_id == uid,
            WorkoutSession.status == "completed",
            WorkoutSession.trained_at <= training_today(),
        )
    )
    name = await named_movement(db, uid, question)
    if name:
        q = q.where(SessionExercise.exercise_name == name)
    elif session_id and exercise_id:
        # A client pointer is a hint only. Re-check scope and the completed exercise on every turn.
        ref = (
            await db.execute(
                q.where(
                    WorkoutSession.id == session_id,
                    SessionExercise.exercise_id == exercise_id,
                )
            )
        ).first()
        if not ref:
            return []
        session = ref[0]
        q = q.where(SessionExercise.exercise_id == exercise_id)
        if re.search("再上|上一次呢|之前那次|更早|往前", question):
            q = q.where(
                tuple_(
                    WorkoutSession.trained_at,
                    WorkoutSession.created_at,
                    WorkoutSession.id,
                )
                < tuple_(session.trained_at, session.created_at, session.id)
            )
        elif not day:
            q = q.where(WorkoutSession.id == session.id)
    if day:
        q = q.where(WorkoutSession.trained_at == day)
    q = q.order_by(
        WorkoutSession.trained_at.desc(),
        WorkoutSession.created_at.desc(),
        WorkoutSession.id.desc(),
        SessionExercise.order_index,
    ).limit(6)
    result = []
    for session, item in await db.execute(q):
        sets, reps, volume = sets_metrics(item.sets_data)
        if not sets:
            continue
        weights = [
            s["weight_kg"]
            for s in item.sets_data
            if isinstance(s, dict)
            and isinstance(s.get("weight_kg"), (int, float))
            and isinstance(s.get("reps"), int)
            and s["reps"] > 0
        ]
        result.append(
            {
                "session_id": session.id,
                "date": session.trained_at,
                "exercise": item.exercise_name,
                "exercise_id": item.exercise_id,
                "sets": sets,
                "reps": reps,
                "volume_kg": volume,
                "max_weight_kg": max(weights, default=None),
            }
        )
    return result


def history_line(row):
    weight = (
        f"，最高 {row['max_weight_kg']:g} kg"
        if row["max_weight_kg"] is not None
        else ""
    )
    return f"{row['date']} {row['exercise']}完成 {row['sets']} 组，共 {row['reps']} 次{weight}。"
