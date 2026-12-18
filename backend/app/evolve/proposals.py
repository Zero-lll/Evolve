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


async def propose_reduction(db, uid, *, plan, snapshot, item, selected, training_feedback, moment):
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
        exercises=[x.model_dump(exclude={"exercise_name", "category"}) for x in snapshot.exercises],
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
        },
    )


async def verify_basis(db, proposal, moment):
    ids = set(proposal.coach_basis["ids"])
    valid = set(
        await db.scalars(
            select(Memory.id).where(*live(proposal.user_id, moment), Memory.id.in_(ids))
        )
    )
    feedback = proposal.coach_basis.get("training_feedback")
    if feedback != feedback_key(await latest_feedback(db, proposal.user_id)):
        raise PlanProposalError("coach_basis_changed", "训练反馈已更新，请重新生成建议。")
    if not settings.EVOLVE_PLAN_PROPOSALS or (not ids and not feedback) or ids != valid:
        raise PlanProposalError("coach_basis_changed", "记忆依据已失效，请重新生成建议。")


async def remember_decision(db, proposal, moment):
    evidence = (
        "接受了减少训练组数的调整"
        if proposal.decision_action == "confirm"
        else "拒绝了减少训练组数的调整"
    )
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
                "evidence": evidence + "（" + proposal.coach_basis.get("exercise", "原计划") + "）",
                "fields": {
                    "decision": proposal.decision_action,
                    "exercise_id": proposal.coach_basis.get("exercise_id"),
                    "plan_id": proposal.result_plan_id or proposal.base_plan_id,
                },
                "date": training_today().isoformat(),
                "source": "proposal",
                "origin": "user_decision",
            },
        )
    )
