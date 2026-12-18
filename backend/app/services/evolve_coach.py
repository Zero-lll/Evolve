"""Read-only local coach plus an explicit handoff to RepLoop's v2 proposal executor."""

import hashlib
import json
import re
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select, tuple_

from app.config import settings
from app.models.agent import AgentMemory as Memory
from app.models.agent import AgentMessage, AgentRun
from app.models.agent import AgentProposal as Proposal
from app.models.exercise import Exercise
from app.models.meal import MealItem, MealLog
from app.models.profile import UserProfile, WeightLog
from app.models.workout import SessionExercise, WorkoutPlan, WorkoutSession
from app.schemas.plan_management_proposal import (
    CreatePlanAdjustmentProposalRequest,
    PlanCandidate,
)
from app.services.agent_intent import resolve_intent
from app.services.custom_exercises import visible_exercise
from app.services.evolve_extract import SAFETY, WHEN, day_of, normalize, unsafe
from app.services.evolve_local import embed
from app.services.evolve_memory import live, now, start_of
from app.services.plan_management_proposals import (
    PlanProposalError,
    build_plan_snapshot_v2,
    create_manual_plan_adjustment_proposal,
    plan_snapshot_fingerprint,
)
from app.services.plan_safety import evaluate_plan_safety
from app.services.training_lifecycle import (
    TRAINING_TIMEZONE,
    lock_training_user,
    training_today,
)
from app.services.workout_queries import sets_metrics

FACTS = {
    "goal": "目标",
    "routine": "习惯|流程|怎么热身",
    "weight": "体重",
    "preference": "偏好|喜欢|爱好|什么时间|倾向",
    "sleep": "睡|休息得",
    "effort": "累|疲劳|吃力",
    "meal_note": "吃了|吃的|饮食|早餐|午餐|晚餐|加餐",
    "feedback": "反馈|采纳|接受|拒绝",
}
GOALS = {
    "muscle_gain": "增肌",
    "fat_loss": "减脂",
    "strength": "力量提升",
    "general_fitness": "综合体能",
    "endurance": "耐力提升",
}


async def recall(db, uid, query, *, topics, moment, day=None):
    """Bound both branches before union. Scope, confirmation and TTL apply to each."""
    scope = live(uid, moment)
    if day:
        scope = (*scope, Memory.value_data["date"].astext == day.isoformat())
    topic = Memory.value_data["topic"].astext
    recent = (
        select(
            Memory.id,
            func.row_number()
            .over(
                partition_by=topic,
                order_by=(Memory.occurred_at.desc(), Memory.updated_at.desc()),
            )
            .label("n"),
        )
        .where(*scope, topic.in_(topics))
        .subquery()
    )
    exact = (
        select(Memory)
        .join(recent, recent.c.id == Memory.id)
        .where(*scope, recent.c.n <= 6)
    )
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
            relevant
            + recovery
            + scores.get(row.id, 0) * 0.4
            + row.confidence * 0.3
            + 1 / (1 + age),
            row.created_at,
        )

    ordered = sorted(matches.values(), key=priority, reverse=True)
    return ordered, scores, "hybrid" if vector is not None else "structured"


async def _journal(db, uid, fact, question, day):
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


async def _latest_feedback(db, uid):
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


def _feedback_key(record):
    if not record:
        return None
    return hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()


async def _execution(db, uid, decision, item, plan):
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


async def _history(db, uid, question, day, session_id, exercise_id):
    q = (
        select(WorkoutSession, SessionExercise)
        .join(SessionExercise)
        .where(
            WorkoutSession.user_id == uid,
            WorkoutSession.status == "completed",
            WorkoutSession.trained_at <= training_today(),
        )
    )
    names = (
        await db.scalars(select(Exercise.name_zh).where(visible_exercise(uid)))
    ).all()
    name = max(
        (
            n
            for n in [*names, "卧推", "深蹲", "硬拉", "引体向上", "俯卧撑"]
            if n and n in question
        ),
        key=len,
        default=None,
    )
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


def _history_line(row):
    weight = (
        f"，最高 {row['max_weight_kg']:g} kg"
        if row["max_weight_kg"] is not None
        else ""
    )
    return f"{row['date']} {row['exercise']}完成 {row['sets']} 组，共 {row['reps']} 次{weight}。"


def personal_query(text):
    """Recognise explicit private recall. Keep commands in the normal agent pipeline."""
    return (
        len(text) <= 400
        and not re.search("修改|生成|创建|删除|帮我记|帮我改|更新|替换|取消|忘掉", text)
        and bool(
            re.search(
                r"记得我|我的(?:训练)?(?:习惯|偏好|长期记忆)|我喜欢(?:几点|什么时候|什么时间)|我习惯怎么|按我的偏好|我之前的目标",
                text,
            )
        )
    )


async def private_turn(db, run, message):
    previous = await db.scalar(
        select(AgentMessage)
        .join(AgentRun, AgentRun.id == AgentMessage.run_id)
        .where(
            AgentRun.user_id == run.user_id,
            AgentRun.conversation_id == run.conversation_id,
            AgentMessage.conversation_id == run.conversation_id,
            AgentMessage.role == "assistant",
            AgentRun.status == "completed",
            AgentRun.id != run.id,
        )
        .order_by(AgentRun.completed_at.desc())
        .limit(1)
    )
    data = (previous.content_data or {}) if previous else {}
    ref = data.get("training_reference", {}) if data.get("evolve_private") else {}
    answer = await coach(
        db,
        run.user_id,
        message.removeprefix("/教练 ").strip()[:400],
        reference_session_id=ref.get("session_id"),
        reference_exercise_id=ref.get("exercise_id"),
    )
    meta = {"evolve_private": True}
    if answer["history"]:
        meta["training_reference"] = {
            k: answer["history"][0][k] for k in ("session_id", "exercise_id")
        }
    return answer, meta


async def coach(
    db,
    uid,
    question,
    *,
    propose=False,
    reference_session_id=None,
    reference_exercise_id=None,
):
    result = {
        "reply": "",
        "evidence": [],
        "history": [],
        "journal": [],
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
        re.search(
            "怎么练|建议|下一练|下次|调整|安排|今天练(?!了)|今日计划|今天的计划|总计划|适合|加重|训练计划",
            question,
        )
    )
    fact = next(
        (k for k, pattern in FACTS.items() if re.search(pattern, question)), None
    )
    followup = bool(
        re.search("那次|再上|上一次呢|更早|往前|那天|那组|这个动作", question)
    )
    if not followup:
        reference_session_id = reference_exercise_id = None
    day = None
    if not advice:
        markers = re.findall(WHEN, normalize(question))
        if len(markers) > 1 or (
            not markers
            and re.search(
                r"上周|上个月|前几天|周[一二三四五六日天]|\d+月\d+日|明天|后天",
                question,
            )
        ):
            return {
                **result,
                "action": "clarify",
                "reply": "请指定一个日期，例如昨天、上周三或 YYYY-MM-DD。",
            }
        if markers:
            try:
                day = day_of(markers[0], training_today())
            except ValueError:
                return {**result, "action": "clarify", "reply": "请检查日期。"}
    history_request = followup or bool(
        re.search(
            "上次|上回|表现|多少组|多少次|几组|进步|趋势|重量|历史|对比|比较|练了|做了|几次|多少公斤",
            question,
        )
    )
    topics = (
        [fact]
        if fact and not advice
        else ["goal", "preference", "routine", "feedback", "sleep", "effort", "state"]
    )
    rows, scores, result["mode"] = await recall(
        db, uid, question, topics=topics, moment=moment, day=day
    )
    selected = [x for x in rows if x.value_data["topic"] in topics]
    if (
        not advice
        and not fact
        and not history_request
        and not re.search("记得|记住|了解我|我的记录|关于我|记忆", question)
    ):
        selected = sorted(
            (x for x in rows if scores.get(x.id, 0) >= 0.58),
            key=lambda x: -scores[x.id],
        )[:3]
    if not advice and fact in ("weight", "meal_note"):
        result["journal"] = await _journal(db, uid, fact, question, day)
        meal = re.search("早餐|午餐|晚餐|加餐", question)
        if meal:
            selected = [x for x in selected if meal[0] in x.value_data["evidence"]]
        if fact == "weight":
            ids = {x["id"] for x in result["journal"]}
            selected = [x for x in selected if x.value_data.get("weight_log_id") in ids]
    # Keep only the latest state per dimension in advice. A good night supersedes an older poor night.
    facts = {}
    for row in selected:
        topic = row.value_data["topic"]
        prior = facts.get(topic)
        if not prior or (
            topic in ("sleep", "effort", "feedback", "state", "weight", "meal_note")
            and (row.occurred_at, row.confirmed_at)
            > (prior.occurred_at, prior.confirmed_at)
        ):
            facts[topic] = row
    if advice:
        # Separate independent long-term preferences and short-lived reactions.
        preferences = [x for x in selected if x.value_data["topic"] == "preference"][:3]
        selected = [
            x for key, x in facts.items() if key not in ("preference", "feedback")
        ] + preferences
        if "feedback" in facts and not facts["feedback"].value_data["fields"].get(
            "decision"
        ):
            selected.append(facts["feedback"])
    elif history_request and not fact:
        selected = []
    selected = selected[:9]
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
        goal.value_data["evidence"]
        if goal
        else GOALS.get(profile.primary_goal if profile else None)
    )
    if not advice and (fact or not history_request):
        lines = [f"{x['date']} {x['text']}。" for x in result["journal"]]
        if fact != "weight":
            lines += [
                f"{x['date']} 你记录过「{x['text']}」。" for x in result["evidence"][:3]
            ]
        if not lines and fact == "goal" and goal_text and not day:
            lines.append(f"个人档案里的目标是{goal_text}。")
        return {
            **result,
            "reply": "".join(lines) or "暂时没有相关的有效记录。能补充一下吗？",
            "action": "answer" if lines else "clarify",
        }

    history = await _history(
        db, uid, question, day, reference_session_id, reference_exercise_id
    )
    if followup and (
        not history or not reference_session_id or not reference_exercise_id
    ):
        return {
            **result,
            "action": "clarify",
            "reply": "找不到对应的训练，请告诉我具体动作和日期。",
        }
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
            WorkoutPlan.user_id == uid,
            WorkoutPlan.is_active,
            WorkoutPlan.hidden_at.is_(None),
        )
    )
    if (
        plan
        and (await evaluate_plan_safety(db, plan=plan, profile=profile)).status
        != "compatible"
    ):
        return {
            **result,
            "action": "safe_stop",
            "reply": "当前计划需要复核，请先检查健康档案和动作限制。",
        }
    if (
        plan
        and re.search("今天练什么|今日计划|今天的计划|总计划|查看训练计划", question)
        and not propose
    ):
        snapshot = await build_plan_snapshot_v2(db, plan=plan)
        today_only = "今天" in question or "今日" in question
        schedule = [
            f"周{'一二三四五六日'[x.day_of_week - 1]} {x.exercise_name} {x.sets} 组 × {x.reps}"
            for x in snapshot.exercises
            if not today_only or x.day_of_week == training_today().isoweekday()
        ]
        return {
            **result,
            "action": "answer",
            "reply": f"{plan.name}。" + ("，".join(schedule) or "今天没有安排训练。"),
            "plan": {"plan_id": plan.id, "name": plan.name},
            "history": [],
            "evidence": [],
        }
    if not plan and not history and not facts:
        return {
            **result,
            "action": "clarify",
            "reply": "你的训练目标是什么？最近一次做了哪些动作？",
        }
    lines = []
    if goal_text:
        label = re.sub(r"^(?:我的|我)?(?:训练)?目标(?:是|为)?", "", goal_text)
        lines.append(f"你的目标是{label}。")
    for pref in preferences:
        preference = pref.value_data["evidence"]
        when = re.search("早晨|早上|上午|中午|下午|傍晚|晚上", preference)
        if when and not re.search("不喜欢|不爱|不想|避免", preference):
            lines.append(f"按你的偏好，可以把训练安排在{when[0]}。")
        else:
            lines.append(f"你曾提到「{preference}」。")
    if "routine" in facts:
        lines.append(f"你平时的做法是「{facts['routine'].value_data['evidence']}」。")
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
    training_feedback = await _latest_feedback(db, uid)
    if training_feedback and training_feedback["pain"]:
        return {
            **result,
            "reply": "近期训练反馈里记录了疼痛，先复核身体状态，暂不调整训练负荷。",
            "action": "safe_stop",
        }
    use_feedback = training_feedback and (
        not effort or training_feedback["date"] > effort.value_data["date"]
    )
    hard = bool(effort and effort.value_data["fields"]["state"] == "hard")
    if use_feedback:
        level = training_feedback["difficulty"]
        hard = level == "too_hard"
        description = {"too_easy": "偏轻松", "just_right": "刚好", "too_hard": "太难"}[
            level
        ]
        lines.append(
            f"你在 {training_feedback['date']} 的训练反馈中选择了「{description}」。"
        )
        result["journal"].append(
            {
                "type": "feedback",
                "id": training_feedback["id"],
                "date": training_feedback["date"],
                "text": "训练反馈 · " + description,
            }
        )
    tired = bool(sleep and sleep.value_data["fields"]["state"] == "poor") or hard
    if (
        sleep
        and effort
        and not use_feedback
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
    if not tired:
        if plan:
            snapshot = await build_plan_snapshot_v2(db, plan=plan)
            if snapshot.exercises:
                weekday = training_today().isoweekday()
                upcoming = min(
                    (x.day_of_week for x in snapshot.exercises),
                    key=lambda day: (day - weekday) % 7,
                )
                session = [
                    f"{x.exercise_name} {x.sets} 组 × {x.reps}"
                    for x in snapshot.exercises
                    if x.day_of_week == upcoming
                ]
                lines.append(
                    f"按当前计划，周{'一二三四五六日'[upcoming - 1]}安排了"
                    + "、".join(session)
                    + "。"
                )
            lines.append("练完可以告诉我哪些动作轻松，哪些比较吃力。")
        else:
            lines.append("请先补充训练计划和最近的主观感受，再确定下一练。")
        return {
            **result,
            "action": "answer" if plan else "clarify",
            "reply": "".join(lines),
        }
    reasons = []
    if sleep and sleep.value_data["fields"]["state"] == "poor":
        reasons.append("睡眠不佳")
    if hard:
        reasons.append("训练吃力")
    lines.append("考虑到最近" + "、".join(reasons) + "，建议先不加重。")
    if not plan or not profile or not profile.onboarding_completed:
        lines.append("请先完善健康档案并设置活动计划，之后才能生成调整提案。")
        return {**result, "reply": "".join(lines), "action": "clarify"}
    snapshot = await build_plan_snapshot_v2(db, plan=plan)
    result["plan"] = {"name": plan.name, "plan_id": plan.id}
    requested = (
        await db.scalars(select(Exercise.name_zh).where(visible_exercise(uid)))
    ).all()
    matched_names = {n for n in requested if n and n in question}
    specific = {
        n
        for n in matched_names
        if not any(n != other and n in other for other in matched_names)
    }
    named = [x for x in snapshot.exercises if x.exercise_name in specific]
    target = named or [
        x
        for x in snapshot.exercises
        if history and x.exercise_id == history[0]["exercise_id"]
    ]
    if specific and (not named or len(specific) != 1):
        return {
            **result,
            "reply": "当前计划没有匹配的动作，请先核对计划。",
            "action": "clarify",
        }
    if not target and not history and len(snapshot.exercises) == 1:
        target = snapshot.exercises
    if len(target) != 1 or target[0].sets <= 1:
        lines.append(
            "请指定一个计划中至少两组的动作，重复动作需在计划编辑器中选择训练日。"
        )
        return {**result, "reply": "".join(lines), "action": "clarify"}
    item = target[0]
    # A separate note must not hide a recent decision for the same plan and movement.
    fields = Memory.value_data["fields"]
    decision = await db.scalar(
        select(Memory)
        .where(
            *live(uid, moment),
            Memory.value_data["source"].astext == "proposal",
            fields["exercise_id"].astext == item.exercise_id,
            fields["plan_id"].astext == plan.id,
        )
        .order_by(Memory.confirmed_at.desc())
        .limit(1)
    )
    if decision:
        result["evidence"].append(
            {
                "memory_id": decision.id,
                "version": decision.version,
                "date": decision.value_data["date"],
                "topic": "feedback",
                "text": decision.value_data["evidence"],
                "similarity": None,
            }
        )
        selected.append(decision)
        if decision.value_data["fields"]["decision"] == "confirm":
            execution = await _execution(db, uid, decision, item, plan)
            if execution:
                result["journal"].append(execution)
                lines.append(execution["text"] + "。")
                if execution["sets"] != item.sets:
                    lines.append("实际组数和计划不同，想说说当时的感受吗？")
                    return {**result, "action": "clarify", "reply": "".join(lines)}
            # Backdated entries are not new evidence of the effect of an adjustment.
            reported_hard = (
                use_feedback
                and hard
                and training_feedback["id"] == (execution or {}).get("id")
            )
            if not execution or (
                not reported_hard
                and not any(
                    x
                    and x.confirmed_at > decision.confirmed_at
                    and x.value_data["date"] >= decision.value_data["date"]
                    and x.value_data["fields"]["state"] in ("poor", "hard")
                    for x in (sleep, effort)
                )
            ):
                lines.append(
                    "你已经确认过减量，先记录执行后的感受，再决定是否继续调整。"
                )
                return {**result, "action": "answer", "reply": "".join(lines)}
        elif not propose:
            lines.append("你上次拒绝了调整，先保留原计划。需要重新调整时请明确提出。")
            return {**result, "action": "answer", "reply": "".join(lines)}
    lines.append(
        f"可以把周{'一二三四五六日'[item.day_of_week - 1]}的{item.exercise_name}从 {item.sets} 组减至 {item.sets - 1} 组。"
        "确认后会更新后续计划，训练后请再次复核。"
    )
    result.update(
        reply="".join(lines),
        action="suggest",
        change={
            "exercise": item.exercise_name,
            "before": item.sets,
            "after": item.sets - 1,
        },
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
    result["proposal"] = await create_manual_plan_adjustment_proposal(
        db,
        enabled=True,
        user_id=uid,
        plan_id=plan.id,
        request=request,
        now=moment,
        coach_basis={
            "ids": [x.id for x in selected],
            "training_feedback": _feedback_key(training_feedback),
            "exercise_id": item.exercise_id,
            "exercise": item.exercise_name,
        },
    )
    return result


async def verify_basis(db, proposal, moment):
    ids = set(proposal.coach_basis["ids"])
    valid = set(
        await db.scalars(
            select(Memory.id).where(*live(proposal.user_id, moment), Memory.id.in_(ids))
        )
    )
    feedback = proposal.coach_basis.get("training_feedback")
    if feedback != _feedback_key(await _latest_feedback(db, proposal.user_id)):
        raise PlanProposalError(
            "coach_basis_changed", "训练反馈已更新，请重新生成建议。"
        )
    if not settings.EVOLVE_PLAN_PROPOSALS or (not ids and not feedback) or ids != valid:
        raise PlanProposalError(
            "coach_basis_changed", "记忆依据已失效，请重新生成建议。"
        )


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
                "evidence": evidence
                + "（"
                + proposal.coach_basis.get("exercise", "原计划")
                + "）",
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
