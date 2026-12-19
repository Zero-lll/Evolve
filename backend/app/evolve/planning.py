"""Use the current plan, confirmed preferences and feedback to explain the next session."""

import re
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select

from app.evolve.feedback import latest_execution, latest_feedback
from app.evolve.history import history_line
from app.evolve.memory import live
from app.evolve.proposals import propose_reduction
from app.models.agent import AgentMemory as Memory
from app.models.exercise import Exercise
from app.models.profile import UserProfile
from app.models.workout import WorkoutPlan
from app.services.custom_exercises import visible_exercise
from app.services.plan_management_proposals import (
    build_plan_snapshot_v2,
)
from app.services.plan_safety import evaluate_plan_safety
from app.services.training_lifecycle import (
    training_today,
)


@dataclass(slots=True)
class CoachingContext:
    """Evidence from one read, scoped to the authenticated training user."""

    uid: str
    moment: datetime
    profile: UserProfile | None
    goal_text: str | None
    facts: dict[str, Memory]
    selected: list[Memory]
    history: list[dict]


async def advise(
    db, question: str, context: CoachingContext, *, propose: bool, result: dict
):
    uid, moment, profile = context.uid, context.moment, context.profile
    facts, selected = context.facts, context.selected
    history, goal_text = context.history, context.goal_text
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
    for pref in selected:
        if pref.value_data["topic"] != "preference":
            continue
        preference = pref.value_data["evidence"]
        when = re.search("早晨|早上|上午|中午|下午|傍晚|晚上", preference)
        if when and not re.search("不喜欢|不爱|不想|避免", preference):
            lines.append(f"按你的偏好，可以把训练安排在{when[0]}。")
        else:
            lines.append(f"你曾提到「{preference}」。")
    from app.evolve.patterns import review

    learned = (await review(db, uid))["learning"]["items"]
    avoid_sets = False
    for item in learned:
        if item["status"] != "accept":
            continue
        kind = item["kind"]
        choice = item["choice"]
        if kind == "time":
            lines.append(f"按你确认的时段，优先考虑{choice}训练。")
        elif kind == "sets" and choice == "保留":
            avoid_sets = True
        elif kind == "order" and choice == "采纳":
            lines.append("你倾向先调整动作顺序，可以先讨论顺序。")
        elif kind == "duration" and choice == "保留":
            lines.append("按你的选择，先不延长训练时间。")
        elif (
            kind in ("morning", "evening")
            and choice == "保留"
            and not any(x.value_data["topic"] == "preference" for x in selected)
        ):
            lines.append(
                "你之前希望避开"
                + ("早练" if kind == "morning" else "晚练")
                + "，这次还需要避开吗？"
            )
        elif item.get("movement") and choice == "采纳":
            lines.append(f"你倾向替换{item['movement']}，这次需要一起看替代动作吗？")
        elif kind == "swap" and choice == "采纳":
            lines.append("想换动作的话，请告诉我具体动作和原因。")
    if "routine" in facts:
        lines.append(f"你平时的做法是「{facts['routine'].value_data['evidence']}」。")
    if "state" in facts:
        temporary = facts["state"].value_data["evidence"]
        lines.append(f"今天你提到「{temporary}」。")
        if "不想" in temporary:
            lines.append("今天可以跳过不想做的内容。这不会改变长期偏好。")
            return {**result, "action": "answer", "reply": "".join(lines)}
    if history:
        lines.append(history_line(history[0]))
    sleep = facts.get("sleep")
    effort = facts.get("effort")
    training_feedback = await latest_feedback(db, uid)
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
    if avoid_sets and not propose:
        lines.append("你确认过倾向保留组数，这次先不提减组。")
        return {**result, "action": "answer", "reply": "".join(lines)}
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
            execution = await latest_execution(db, uid, decision, item, plan)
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
    result["proposal"] = await propose_reduction(
        db,
        uid,
        plan=plan,
        snapshot=snapshot,
        item=item,
        selected=selected,
        training_feedback=training_feedback,
        moment=moment,
    )
    return result
