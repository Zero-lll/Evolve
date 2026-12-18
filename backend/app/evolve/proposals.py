"""Prepare a pending adjustment and recheck its evidence at decision time."""

from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.config import settings
from app.evolve.feedback import feedback_key, latest_feedback
from app.evolve.memory import live
from app.models.agent import AgentMemory as Memory
from app.models.agent import AgentProposal as Proposal
from app.schemas.plan_management_proposal import (
    CreatePlanAdjustmentProposalRequest,
    PlanCandidate,
)
from app.services.plan_management_proposals import (
    PlanProposalError,
    create_manual_plan_adjustment_proposal,
    plan_snapshot_fingerprint,
)
from app.services.training_lifecycle import (
    training_today,
)


async def propose_reduction(
    db, uid, *, plan, snapshot, item, selected, training_feedback, moment
):
    if not settings.EVOLVE_PLAN_PROPOSALS:
        raise HTTPException(403, "教练调整提案尚未启用")
    pending = await db.scalar(
        select(Proposal.id).where(
            Proposal.user_id == uid,
            Proposal.base_plan_id == plan.id,
            Proposal.status == "pending_confirmation",
            Proposal.expires_at > moment,
        )
    )
    if pending:
        raise HTTPException(409, "请先处理已有计划提案。")
    candidate = PlanCandidate(
        duration_weeks=snapshot.duration_weeks,
        training_days=snapshot.training_days,
        exercises=[
            x.model_dump(exclude={"exercise_name", "category"})
            for x in snapshot.exercises
        ],
    )
    for ex in candidate.exercises:
        if ex.item_key == item.item_key:
            ex.sets -= 1
    request = CreatePlanAdjustmentProposalRequest(
        client_request_id="coach:" + str(uuid4()),
        expected_base_fingerprint=plan_snapshot_fingerprint(snapshot),
        candidate=candidate,
    )
    return await create_manual_plan_adjustment_proposal(
        db,
        enabled=True,
        user_id=uid,
        plan_id=plan.id,
        request=request,
        now=moment,
        coach_basis={
            "ids": [x.id for x in selected],
            "training_feedback": feedback_key(training_feedback),
            "exercise_id": item.exercise_id,
            "exercise": item.exercise_name,
            "after_sets": item.sets - 1,
        },
    )


async def verify_basis(db, proposal, moment):
    if proposal.coach_basis.get("weekly"):
        from app.evolve.patterns import review

        snapshot = await review(db, proposal.user_id)
        current = await latest_feedback(db, proposal.user_id)
        if (
            not settings.EVOLVE_PLAN_PROPOSALS
            or snapshot["fingerprint"] != proposal.coach_basis["weekly"]
            or not snapshot["suggested"]
            or (current and current["pain"])
        ):
            raise PlanProposalError(
                "coach_basis_changed", "周报依据已变化，请重新生成提案。"
            )
        return
    ids = set(proposal.coach_basis["ids"])
    valid = set(
        await db.scalars(
            select(Memory.id).where(*live(proposal.user_id, moment), Memory.id.in_(ids))
        )
    )
    feedback = proposal.coach_basis.get("training_feedback")
    if feedback != feedback_key(await latest_feedback(db, proposal.user_id)):
        raise PlanProposalError(
            "coach_basis_changed", "训练反馈已更新，请重新生成建议。"
        )
    if not settings.EVOLVE_PLAN_PROPOSALS or (not ids and not feedback) or ids != valid:
        raise PlanProposalError(
            "coach_basis_changed", "记忆依据已失效，请重新生成建议。"
        )


async def remember_decision(db, proposal, moment):
    from app.evolve.events import track

    track(
        db,
        proposal.user_id,
        "advice_accept" if proposal.decision_action == "confirm" else "advice_reject",
        flow=proposal.id,
        source="weekly" if proposal.coach_basis.get("weekly") else "sets",
    )
    evidence = (
        "接受了减少训练组数的调整"
        if proposal.decision_action == "confirm"
        else "拒绝了减少训练组数的调整"
    )
    if proposal.coach_basis.get("weekly"):
        evidence = (
            "接受" if proposal.decision_action == "confirm" else "拒绝"
        ) + f"调整至每周 {proposal.coach_basis['days']} 练"
    db.add(
        Memory(
            user_id=proposal.user_id,
            kind="episodic",
            memory_key="decision:" + proposal.id,
            confirmed_at=moment,
            occurred_at=moment,
            valid_until=moment + timedelta(days=7),
            source_event_id=proposal.id,
            confidence=1,
            value_data={
                "topic": "feedback",
                "evidence": evidence
                + "（"
                + proposal.coach_basis.get("exercise", "原计划")
                + "）",
                "fields": {
                    "decision": proposal.decision_action,
                    "weekly": bool(proposal.coach_basis.get("weekly")),
                    "after_sets": proposal.coach_basis.get("after_sets"),
                    "exercise_id": proposal.coach_basis.get("exercise_id"),
                    "plan_id": proposal.result_plan_id or proposal.base_plan_id,
                },
                "date": training_today().isoformat(),
                "source": "proposal",
                "origin": "user_decision",
            },
        )
    )


async def weekly_candidate(db, uid, body):
    from app.evolve.memory import now
    from app.evolve.patterns import review
    from app.models.profile import UserProfile
    from app.models.workout import WorkoutPlan
    from app.services.plan_management_proposals import build_plan_snapshot_v2
    from app.services.plan_safety import evaluate_plan_safety
    from app.services.training_lifecycle import lock_training_user

    if not settings.EVOLVE_PLAN_PROPOSALS:
        raise HTTPException(403, "教练调整提案尚未启用")
    await lock_training_user(db, uid)
    moment = now()
    data = await review(db, uid)
    keep = sorted(set(body.keep_days))
    if not data["suggested"] or data["fingerprint"] != body.fingerprint:
        raise HTTPException(409, "周报已变化，请刷新。")
    all_days = data["training_days"]
    if not keep or len(keep) != len(body.keep_days) or not set(keep) < set(all_days):
        raise HTTPException(422, "请从当前计划选择要保留的训练日。")
    plan = await db.scalar(
        select(WorkoutPlan).where(
            WorkoutPlan.id == data["plan_id"], WorkoutPlan.user_id == uid
        )
    )
    profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == uid))
    feedback = await latest_feedback(db, uid)
    if (
        not profile
        or not profile.onboarding_completed
        or (feedback and feedback["pain"])
        or (await evaluate_plan_safety(db, plan=plan, profile=profile)).status
        != "compatible"
    ):
        raise HTTPException(409, "请先复核近期反馈和健康档案。")
    pending = await db.scalar(
        select(Proposal).where(
            Proposal.user_id == uid,
            Proposal.status == "pending_confirmation",
            Proposal.base_plan_id == plan.id,
            Proposal.expires_at > moment,
        )
    )
    request_id = "weekly:" + body.request_id
    if pending and pending.creation_client_request_id != request_id:
        raise HTTPException(409, "请先处理已有提案。")
    snapshot = await build_plan_snapshot_v2(db, plan=plan)
    candidate = PlanCandidate(
        duration_weeks=snapshot.duration_weeks,
        training_days=keep,
        exercises=[
            x.model_dump(exclude={"exercise_name", "category"})
            for x in snapshot.exercises
            if x.day_of_week in keep
        ],
    )
    req = CreatePlanAdjustmentProposalRequest(
        client_request_id=request_id,
        expected_base_fingerprint=plan_snapshot_fingerprint(snapshot),
        candidate=candidate,
    )
    return await create_manual_plan_adjustment_proposal(
        db,
        enabled=True,
        user_id=uid,
        plan_id=plan.id,
        request=req,
        now=moment,
        coach_basis={
            "weekly": data["fingerprint"],
            "days": len(keep),
            "ids": [],
            "exercise": "训练频率",
        },
    )
