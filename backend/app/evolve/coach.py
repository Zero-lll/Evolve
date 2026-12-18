"""Interpret the question, select private evidence and route read or planning requests."""

import re

from sqlalchemy import select

from app.evolve.dashboard import GOALS
from app.evolve.extraction import SAFETY, WHEN, day_of, normalize, unsafe
from app.evolve.history import history_line, journal_entries, workout_history
from app.evolve.memory import now
from app.evolve.planning import CoachingContext, advise
from app.evolve.recall import recall
from app.models.profile import UserProfile
from app.services.agent_intent import resolve_intent
from app.services.training_lifecycle import (
    lock_training_user,
    training_today,
)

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
    fact = next((k for k, pattern in FACTS.items() if re.search(pattern, question)), None)
    followup = bool(re.search("那次|再上|上一次呢|更早|往前|那天|那组|这个动作", question))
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
        result["journal"] = await journal_entries(db, uid, fact, question, day)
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
            and (row.occurred_at, row.confirmed_at) > (prior.occurred_at, prior.confirmed_at)
        ):
            facts[topic] = row
    if advice:
        # Separate independent long-term preferences and short-lived reactions.
        preferences = [x for x in selected if x.value_data["topic"] == "preference"][:3]
        selected = [
            x for key, x in facts.items() if key not in ("preference", "feedback")
        ] + preferences
        if "feedback" in facts and not facts["feedback"].value_data["fields"].get("decision"):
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
            lines += [f"{x['date']} 你记录过「{x['text']}」。" for x in result["evidence"][:3]]
        if not lines and fact == "goal" and goal_text and not day:
            lines.append(f"个人档案里的目标是{goal_text}。")
        return {
            **result,
            "reply": "".join(lines) or "暂时没有相关的有效记录。能补充一下吗？",
            "action": "answer" if lines else "clarify",
        }

    history = await workout_history(
        db, uid, question, day, reference_session_id, reference_exercise_id
    )
    if followup and (not history or not reference_session_id or not reference_exercise_id):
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
        reply = history_line(history[0])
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

    context = CoachingContext(
        uid=uid,
        moment=moment,
        profile=profile,
        goal_text=goal_text,
        facts=facts,
        selected=selected,
        history=history,
    )
    return await advise(db, question, context, propose=propose, result=result)
