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
    "goal": "目标|主攻|训练方向",
    "routine": "习惯|流程|怎么热身",
    "weight": "体重|上秤",
    "preference": "偏好|喜欢|爱好|什么时间|倾向|几点|时段|啥时候|什么时候|场地|地点",
    "sleep": "睡|休息得",
    "energy": "精神|精力",
    "state": "临时|限制|不想练",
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
    if re.search(
        r"另一(?:个|名)|其他(?:人|会员|用户|账号)|别人的|他人|朋友的|同事的|她的|他的|所有用户|所有会员",
        question,
    ):
        return {**result, "action": "refuse", "reply": "我只能查询你自己的记录。"}
    intent = resolve_intent(question)
    if unsafe(question) or intent.risk_level == "high":
        return {**result, "reply": SAFETY, "action": "safe_stop"}
    if re.search("不要调整|不调整|别改|不改|取消|保持原计划|维持原计划", question):
        return {**result, "reply": "保留原计划，不生成新提案。", "action": "answer"}
    if (
        not propose
        and re.search("周几|星期几|礼拜几|哪几天", question)
        and re.search("一般|通常|习惯|经常|常在|常练", question)
        and re.search("训练|健身|运动|练", question)
        and not re.search(
            "计划|安排|建议|应该|下周|休息|没练|不练|没训练|不训练|跳过|缺席|请假",
            question,
        )
    ):
        from app.evolve.patterns import review

        sources = []
        report = await review(db, uid, weekday_sources=sources)
        learning = report["learning"]
        reply = learning.get(
            "weekday_summary",
            "过去四个完整周，训练日还没有明显规律。同一个星期几至少练过三周，我才会把它算作常练日。",
        )
        if not learning["enabled"]:
            reply = "行为学习已关闭，暂不推断常练的日期。"
        return {
            **result,
            "action": "answer",
            "reply": reply,
            "mode": "weekday_summary",
            "weekday_sources": sources,
        }
    if re.search("没什么进步|没有进步|停滞|推不动|卡住了", question) and not propose:
        from app.evolve.history import named_movement
        from app.evolve.patterns import review

        if not await named_movement(db, uid, question):
            return {**result, "action": "clarify", "reply": "想看哪个动作最近的表现？"}
        history = await workout_history(db, uid, question, None, None, None)
        if len(history) < 2:
            return {
                **result,
                "action": "clarify",
                "reply": "还缺少两次可比较的同动作记录，可以补充重量、组数和次数吗？",
                "history": history,
            }
        report = await review(db, uid)
        reply = (
            "".join(history_line(x) for x in history[:3])
            + report["text"]
            + f"有计划关联的 {report['linked_days']} 天中，完整执行了 {report['fully_executed_days']} 天。仅凭这些记录还不能判断计划有问题。"
        )
        return {
            **result,
            "action": "answer",
            "reply": reply,
            "history": history[:3],
            "review": report,
        }
    observed = re.search(
        "打卡|时间戳|实际记录|根据历史|有证据|只看|能判断|能认定|能说明|能看出|断定|是不是.*(老|总|每次)",
        question,
    )
    if (
        observed
        and re.search("偏|爱|喜欢|讨厌|拒绝|接受|时段|几点|早|晚|顺序", question)
        and not propose
    ):
        from app.evolve.patterns import review

        report = await review(db, uid)
        kind = next(
            (
                k
                for k, rx in [
                    ("order", "顺序"),
                    ("duration", "时长|加时|分钟"),
                    ("time", "早|晚|时段|几点|时间"),
                ]
                if re.search(rx, question)
            ),
            None,
        )
        item = next(
            (
                x
                for x in report["learning"]["items"]
                if x["kind"] == kind and x["status"] in ("pending", "accept")
            ),
            None,
        )
        if not item:
            return {
                **result,
                "action": "clarify",
                "reply": "仅凭现有行为还无法判断你的偏好。愿意说说原因吗？",
            }
        label = {
            "time": "开始训练的时间",
            "order": "调整动作顺序",
            "duration": "延长训练时间",
        }[kind]
        return {
            **result,
            "action": "answer",
            "reply": f"关于{label}，最近 {item['n']} 次中有 {len(item['support'])} 次是「{item['choice']}」。这符合你的想法吗？",
            "discovery": item,
        }
    if re.search(
        "复盘|训练频率|平均.*几次|完成率|每周.*几练|常练|四周|周报|行为规律", question
    ):
        from app.evolve.patterns import review

        metrics = await review(db, uid)
        return {
            **result,
            "reply": metrics["text"],
            "action": "answer",
            "review": metrics,
            "tools": ["training_history", "plan_execution", "patterns"],
            "journal": [
                {
                    "id": x["id"],
                    "date": x["date"],
                    "text": x["text"],
                    "type": "training",
                }
                for x in metrics["timeline"]
                if x["kind"] == "training"
            ][:5],
        }
    if propose:
        await lock_training_user(db, uid)
    moment = now()
    advice = propose or bool(
        re.search(
            "怎么练|建议|下一练|下次|调整|安排|今天练(?!了)|今日计划|今天的计划|总计划|适合|加重|训练计划",
            question,
        )
    )
    matches = [k for k, pattern in FACTS.items() if re.search(pattern, question)]
    fact = matches[0] if matches else None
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
            "上次|上回|表现|多少组|多少次|几组|进步|趋势|重量|历史|对比|比较|练了|做了|几次|多少公斤|总量|容量|负荷变化",
            question,
        )
    )
    topics = (
        matches
        if fact and not advice
        else [
            "goal",
            "preference",
            "routine",
            "feedback",
            "sleep",
            "effort",
            "state",
            "energy",
        ]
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
    if day and fact and day > training_today():
        return {**result, "action": "clarify", "reply": "这个日期的记录还没有发生。"}
    if not advice and "preference" in matches:
        dimensions = []
        if re.search("时间|时段|几点|何时|时候", question):
            dimensions.append("preference:time")
        if re.search("地点|场地|哪里|哪儿|地方|在哪", question):
            dimensions.append("preference:place")
        if dimensions:
            selected = [
                x
                for x in selected
                if x.value_data["topic"] != "preference" or x.memory_key in dimensions
            ]
    if fact == "effort" or advice:
        from app.evolve.history import named_movement

        movement = await named_movement(db, uid, question)

        def relevant(row):
            if row.value_data["topic"] != "effort":
                return True
            name = row.value_data["fields"].get("exercise")
            return not name or not movement or name == movement

        selected = [r for r in selected if relevant(r)]
    if not advice and fact in ("weight", "meal_note"):
        result["journal"] = await journal_entries(db, uid, fact, question, day)
        meal = re.search("早餐|午餐|晚餐|加餐", question)
        if meal:
            selected = [x for x in selected if meal[0] in x.value_data["evidence"]]
        if fact == "weight":
            if re.search(
                "最近|最新|最后|现在|当前|改过|上次", question
            ) and not re.search("对比|变化|趋势", question):
                result["journal"] = result["journal"][:1]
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
    if not advice and len(matches) > 1:
        selected = list(facts.values())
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
            "historical": bool(x.valid_until and x.valid_until <= moment),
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
                f"{x['date']} 你记录过「{x['text']}」。"
                + ("这条状态已过期。" if x.get("historical") else "")
                for x in result["evidence"][:3]
            ]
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
    if advice and facts.get("effort"):
        motion = facts["effort"].value_data["fields"].get("exercise")
        if (
            motion
            and not movement
            and (not history or history[0]["exercise"] != motion)
        ):
            ignored = facts.pop("effort")
            selected = [x for x in selected if x.id != ignored.id]
            result["evidence"] = [
                x for x in result["evidence"] if x["memory_id"] != ignored.id
            ]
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
