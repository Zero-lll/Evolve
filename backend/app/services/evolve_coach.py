"""Read-only local coach plus an explicit handoff to RepLoop's v2 proposal executor."""

import re
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select

from app.config import settings
from app.models.agent import AgentMemory as Memory
from app.models.agent import AgentProposal as Proposal
from app.models.exercise import Exercise
from app.models.profile import UserProfile
from app.models.workout import SessionExercise, WorkoutPlan, WorkoutSession
from app.schemas.plan_management_proposal import (
    CreatePlanAdjustmentProposalRequest,
    PlanCandidate,
)
from app.services.agent_intent import resolve_intent
from app.services.custom_exercises import visible_exercise
from app.services.evolve_extract import SAFETY, unsafe
from app.services.evolve_local import embed
from app.services.evolve_memory import live, now
from app.services.plan_management_proposals import (
    PlanProposalError,
    build_plan_snapshot_v2,
    create_manual_plan_adjustment_proposal,
    plan_snapshot_fingerprint,
)
from app.services.plan_safety import evaluate_plan_safety
from app.services.training_lifecycle import lock_training_user, training_today
from app.services.workout_queries import sets_metrics

FACTS = {
    "goal": "目标",
    "routine": "习惯|流程|怎么热身",
    "weight": "体重",
    "preference": "偏好|喜欢|爱好|什么时间|倾向",
    "sleep": "睡|休息得",
    "effort": "累|疲劳|吃力",
    "meal_note": "吃了|饮食|早餐|午餐|晚餐",
    "feedback": "反馈|采纳|接受|拒绝",
}
GOALS = {
    "muscle_gain": "增肌",
    "fat_loss": "减脂",
    "strength": "力量提升",
    "general_fitness": "综合体能",
    "endurance": "耐力提升",
}


async def recall(db, uid, query, *, topics, moment):
    """Bound both branches before union. Scope, confirmation and TTL apply to each."""
    scope = live(uid, moment)
    topic = Memory.value_data["topic"].astext
    recent = (
        select(
            Memory.id,
            func.row_number()
            .over(partition_by=topic, order_by=(Memory.occurred_at.desc(), Memory.updated_at.desc()))
            .label("n"),
        )
        .where(*scope, topic.in_(topics))
        .subquery()
    )
    exact = select(Memory).join(recent, recent.c.id == Memory.id).where(*scope, recent.c.n <= 6)
    rows = (await db.scalars(exact)).all()
    matches = {x.id: x for x in rows}
    scores = {}
    vector = await embed(query)
    if vector is not None:
        distance = Memory.embedding.cosine_distance(vector)
        rank = (
            select(Memory, distance)
            .where(*scope, Memory.embedding.is_not(None))
            .order_by(distance)
            .limit(8)
        )
        for row, delta in await db.execute(rank):
            if delta <= 0.5:
                scores[row.id] = round(1 - delta, 4)
                matches[row.id] = row

    def priority(row):
        age = max((moment - row.occurred_at).days, 0)
        topic = row.value_data["topic"]
        relevant = 2 if topic in topics else 0
        recovery = 2 if topic in ("sleep", "effort", "state") and topic in topics else 0
        return (
            relevant + recovery + scores.get(row.id, 0) * 0.4 + row.confidence * 0.3 + 1 / (1 + age),
            row.created_at,
        )

    ordered = sorted(matches.values(), key=priority, reverse=True)
    return ordered, scores, "hybrid" if vector is not None else "structured"


async def _history(db, uid, question):
    q = (
        select(WorkoutSession, SessionExercise)
        .join(SessionExercise)
        .where(
            WorkoutSession.user_id == uid,
            WorkoutSession.status == "completed",
            WorkoutSession.trained_at <= training_today(),
        )
    )
    names = (await db.scalars(select(Exercise.name_zh).where(visible_exercise(uid)))).all()
    name = max(
        (n for n in [*names, "卧推", "深蹲", "硬拉", "引体向上", "俯卧撑"] if n and n in question),
        key=len,
        default=None,
    )
    if name:
        q = q.where(SessionExercise.exercise_name == name)
    q = q.order_by(
        WorkoutSession.trained_at.desc(), WorkoutSession.created_at.desc(), SessionExercise.order_index
    ).limit(6)
    result = []
    for session, item in await db.execute(q):
        sets, reps, volume = sets_metrics(item.sets_data)
        if not sets:
            continue
        weights = [s["weight_kg"] for s in item.sets_data if s.get("weight_kg") is not None]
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


def _history_line(row):
    weight = f"，最高 {row['max_weight_kg']:g} kg" if row["max_weight_kg"] is not None else ""
    return f"{row['date']} {row['exercise']}完成 {row['sets']} 组，共 {row['reps']} 次{weight}。"


async def coach(db, uid, question, *, propose=False):
    result = {
        "reply": "",
        "evidence": [],
        "history": [],
        "proposal": None,
        "reflection": None,
        "mode": "structured",
    }
    intent = resolve_intent(question)
    if unsafe(question) or intent.risk_level == "high":
        return {**result, "reply": SAFETY, "action": "safe_stop"}
    if re.search("不要调整|不调整|别改|不改|取消|保持原计划|维持原计划", question):
        return {**result, "reply": "保留原计划，不生成新提案。", "action": "answer"}
    if propose:
        await lock_training_user(db, uid)
    moment = now()
    advice = propose or bool(
        re.search("怎么练|建议|下一练|下次|调整|安排|今天练|适合|加重|训练计划", question)
    )
    fact = next((k for k, pattern in FACTS.items() if re.search(pattern, question)), None)
    history_request = bool(
        re.search("上次|上回|表现|多少组|多少次|几组|进步|趋势|重量|历史|对比|比较", question)
    )
    topics = (
        [fact]
        if fact and not advice
        else ["goal", "preference", "routine", "feedback", "sleep", "effort", "state"]
    )
    rows, scores, result["mode"] = await recall(db, uid, question, topics=topics, moment=moment)
    selected = [x for x in rows if x.value_data["topic"] in topics]
    if (
        not advice
        and not fact
        and not history_request
        and not re.search("记得|记住|了解我|我的记录|关于我|记忆", question)
    ):
        selected = sorted((x for x in rows if scores.get(x.id, 0) >= 0.58), key=lambda x: -scores[x.id])[
            :3
        ]
    # Keep only the latest state per dimension in advice. A good night supersedes an older poor night.
    facts = {}
    for row in selected:
        topic = row.value_data["topic"]
        prior = facts.get(topic)
        if not prior or (
            topic in ("sleep", "effort", "feedback", "state")
            and (row.occurred_at, row.confirmed_at) > (prior.occurred_at, prior.confirmed_at)
        ):
            facts[topic] = row
    if advice:
        selected = list(facts.values())
    elif history_request and not fact:
        selected = []
    selected = selected[:7]
    result["evidence"] = [
        {
            "memory_id": x.id,
            "version": x.version,
            "date": x.value_data["date"],
            "topic": x.value_data["topic"],
            "text": x.value_data["evidence"][:100],
            "similarity": scores.get(x.id),
        }
        for x in selected
    ]
    profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == uid))
    goal = facts.get("goal")
    goal_text = (
        goal.value_data["evidence"] if goal else GOALS.get(profile.primary_goal if profile else None)
    )
    if not advice and (fact or not history_request):
        lines = [f"{x['date']} 你记录过「{x['text']}」。" for x in result["evidence"][:3]]
        if not lines and fact == "goal" and goal_text:
            lines.append(f"个人档案里的目标是{goal_text}。")
        return {
            **result,
            "reply": "".join(lines) or "暂时没有相关的有效记录。能补充一下吗？",
            "action": "answer" if lines else "clarify",
        }

    history = await _history(db, uid, question)
    result["history"] = history[:3]
    if not advice:
        if not history:
            return {
                **result,
                "action": "clarify",
                "reply": "还没有可对比的已完成记录，请先记录一次训练。",
            }
        reply = _history_line(history[0])
        previous = next(
            (
                x
                for x in history[1:]
                if x["exercise_id"] == history[0]["exercise_id"]
                and x["session_id"] != history[0]["session_id"]
            ),
            None,
        )
        if previous:
            result["history"] = [history[0], previous]
            delta = history[0]["volume_kg"] - previous["volume_kg"]
            reply += f"与 {previous['date']} 相比，外部负荷总量变化 {delta:+g} kg。"
        return {**result, "action": "answer", "reply": reply}

    plan = await db.scalar(
        select(WorkoutPlan).where(
            WorkoutPlan.user_id == uid, WorkoutPlan.is_active, WorkoutPlan.hidden_at.is_(None)
        )
    )
    if plan and (await evaluate_plan_safety(db, plan=plan, profile=profile)).status != "compatible":
        return {
            **result,
            "action": "safe_stop",
            "reply": "当前计划需要复核，请先检查健康档案和动作限制。",
        }
    if not plan and not history and not facts:
        return {**result, "action": "clarify", "reply": "你的训练目标是什么？最近一次做了哪些动作？"}
    lines = []
    if goal_text:
        label = re.sub(r"^(?:我的|我)?(?:训练)?目标(?:是|为)?", "", goal_text)
        lines.append(f"你的目标是{label}。")
    if "preference" in facts:
        preference = facts["preference"].value_data["evidence"]
        when = re.search("早晨|早上|上午|中午|下午|傍晚|晚上", preference)
        if when and not re.search("不喜欢|不爱|不想|避免", preference):
            lines.append(f"按你的偏好，可以把训练安排在{when[0]}。")
        else:
            lines.append(f"你曾提到「{preference}」。")
    if "state" in facts:
        temporary = facts["state"].value_data["evidence"]
        lines.append(f"今天你提到「{temporary}」。")
        if "不想" in temporary:
            lines.append("今天可以跳过不想做的内容。这不会改变长期偏好。")
            return {**result, "action": "answer", "reply": "".join(lines)}
    if history:
        lines.append(_history_line(history[0]))
    sleep = facts.get("sleep")
    effort = facts.get("effort")
    tired = (sleep and sleep.value_data["fields"]["state"] == "poor") or (
        effort and effort.value_data["fields"]["state"] == "hard"
    )
    if (
        sleep
        and effort
        and tired
        and sleep.value_data["fields"]["state"] == "poor"
        and effort.value_data["fields"]["state"] == "hard"
    ):
        result["reflection"] = {
            "kind": "reflective",
            "status": "unverified",
            "text": "睡眠不佳与训练吃力是否相关？还需更多反馈。",
            "sources": [sleep.id, effort.id],
        }
    if (
        "feedback" in facts
        and facts["feedback"].value_data["fields"].get("decision") == "confirm"
        and all(x.confirmed_at <= facts["feedback"].confirmed_at for x in (sleep, effort) if x)
    ):
        lines.append("你已经确认过减量，先记录执行后的感受，再决定是否继续调整。")
        return {**result, "action": "answer", "reply": "".join(lines)}
    if "feedback" in facts and facts["feedback"].value_data["fields"].get("decision") == "reject":
        lines.append("你上次拒绝了调整，先保留原计划。需要重新调整时请明确提出。")
        if not propose:
            return {**result, "action": "answer", "reply": "".join(lines)}
    if not tired:
        lines.append(
            "暂时没有明确的减量依据。先按原计划记录完成度和主观感受。"
            if plan
            else "请先补充训练计划和最近的主观感受，再确定下一练。"
        )
        return {**result, "action": "answer" if plan else "clarify", "reply": "".join(lines)}
    reasons = []
    if sleep and sleep.value_data["fields"]["state"] == "poor":
        reasons.append("睡眠不佳")
    if effort and effort.value_data["fields"]["state"] == "hard":
        reasons.append("训练吃力")
    lines.append("考虑到最近" + "、".join(reasons) + "，建议先不加重。")
    if not plan or not profile or not profile.onboarding_completed:
        lines.append("请先完善健康档案并设置活动计划，之后才能生成调整提案。")
        return {**result, "reply": "".join(lines), "action": "clarify"}
    snapshot = await build_plan_snapshot_v2(db, plan=plan)
    result["plan"] = {"name": plan.name, "plan_id": plan.id}
    requested = (await db.scalars(select(Exercise.name_zh).where(visible_exercise(uid)))).all()
    matched_names = {n for n in requested if n and n in question}
    specific = {
        n for n in matched_names if not any(n != other and n in other for other in matched_names)
    }
    named = [x for x in snapshot.exercises if x.exercise_name in specific]
    target = named or [
        x for x in snapshot.exercises if history and x.exercise_id == history[0]["exercise_id"]
    ]
    if specific and (not named or len(specific) != 1):
        return {**result, "reply": "当前计划没有匹配的动作，请先核对计划。", "action": "clarify"}
    if not target and not history and len(snapshot.exercises) == 1:
        target = snapshot.exercises
    if len(target) != 1 or target[0].sets <= 1:
        lines.append("请指定一个计划中至少两组的动作，重复动作需在计划编辑器中选择训练日。")
        return {**result, "reply": "".join(lines), "action": "clarify"}
    item = target[0]
    lines.append(
        f"可以把第 {item.day_of_week} 天的{item.exercise_name}从 {item.sets} 组减至 {item.sets - 1} 组。"
        "确认后会更新后续计划，训练后请再次复核。"
    )
    result.update(
        reply="".join(lines),
        action="suggest",
        change={"exercise": item.exercise_name, "before": item.sets, "after": item.sets - 1},
    )
    if not propose:
        return result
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
    result["proposal"] = await create_manual_plan_adjustment_proposal(
        db,
        enabled=True,
        user_id=uid,
        plan_id=plan.id,
        request=request,
        now=moment,
        coach_basis={"ids": [x.id for x in selected]},
    )
    return result


async def verify_basis(db, proposal, moment):
    ids = set(proposal.coach_basis["ids"])
    valid = set(
        await db.scalars(select(Memory.id).where(*live(proposal.user_id, moment), Memory.id.in_(ids)))
    )
    if not settings.EVOLVE_PLAN_PROPOSALS or not ids or ids != valid:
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
                "evidence": evidence,
                "fields": {"decision": proposal.decision_action},
                "date": training_today().isoformat(),
                "source": "proposal",
                "origin": "user_decision",
            },
        )
    )
