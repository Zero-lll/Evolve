"""Read the owner’s plan, scheduled exercises and pending review."""

from sqlalchemy import select

from app.evolve.memory import now
from app.models.agent import AgentProposal
from app.models.workout import WorkoutPlan
from app.services.training_lifecycle import training_today
from app.services.workout_queries import build_plan_detail

GOALS = {
    "muscle_gain": "增肌",
    "fat_loss": "减脂",
    "strength": "力量提升",
    "general_fitness": "综合体能",
    "endurance": "耐力提升",
}


async def read_dashboard(db, uid):
    plan = await db.scalar(
        select(WorkoutPlan).where(
            WorkoutPlan.user_id == uid,
            WorkoutPlan.is_active,
            WorkoutPlan.hidden_at.is_(None),
        )
    )
    today = training_today()
    detail = await build_plan_detail(db, plan) if plan else None
    pending = await db.scalar(
        select(AgentProposal)
        .where(
            AgentProposal.user_id == uid,
            AgentProposal.coach_basis.is_not(None),
            AgentProposal.status == "pending_confirmation",
            AgentProposal.expires_at > now(),
        )
        .order_by(AgentProposal.created_at.desc())
        .limit(1)
    )
    return {
        "plan": (detail.display_name or detail.name) if detail else None,
        "goal": GOALS.get(detail.goal, detail.goal) if detail else None,
        "duration_weeks": detail.duration_weeks if detail else 0,
        "days_per_week": detail.days_per_week if detail else 0,
        "weekday": today.isoweekday(),
        "exercises": [
            {
                "name": item.exercise_name,
                "day": item.day_of_week,
                "sets": item.sets,
                "reps": item.reps,
                "rest": item.rest_seconds,
            }
            for item in (detail.exercises if detail else [])
        ],
        "pending": pending.id if pending else None,
        "today": today,
    }
