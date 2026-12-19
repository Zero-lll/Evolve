"""Additional spoken signals. Uncertain sets never become actual workouts."""

import re
from datetime import timedelta

from sqlalchemy import select

from app.evolve.extraction import MASS, _event, kg, normalize, unsafe
from app.evolve.history import workout_history
from app.models.agent import AgentMemory
from app.models.workout import PlannedExercise, SessionExercise, WorkoutPlan

TYPES = {
    "workout": "workout_performance",
    "effort": "subjective_fatigue",
    "goal": "goal_change",
    "state": "workout_intention",
    "feedback": "free_note",
    "routine": "preference",
}


def envelope(row):
    data = row.value_data
    f = data["fields"]
    return {
        "event_id": row.id,
        "user_id": row.user_id,
        "event_type": TYPES.get(data["topic"], data["topic"]),
        "occurred_at": row.occurred_at,
        "reported_at": row.confirmed_at,
        "effective_from": row.occurred_at,
        "effective_until": row.valid_until,
        "source": data.get("source", "text"),
        "original_text": data["evidence"],
        "structured_fields": f,
        "confidence": row.confidence,
        "evidence_ids": [row.id, *f.get("references", [])],
        "related_workout_id": data.get("session_id"),
        "related_plan_id": f.get("plan_id"),
        "confirmation_status": "confirmed",
        "correction_of": row.replaces_id,
        "version": row.version,
    }


def signals(text, today, names=()):
    s = normalize(text).replace("和朋友出去吃饭", "出去吃饭")
    if unsafe(s) or re.search(
        "朋友|同事|家人|别人|不是我|不要记|别记|不要保存|不记录|他今天|她今天", s
    ):
        return []
    items = []

    def add(topic, evidence, fields, day=today, ttl=1):
        items.append(
            _event(topic, day, evidence, fields, ttl=ttl, key=f"v3:{topic}:{day}")
        )

    before = bool(
        re.search(
            "想瘫着|不太想动|提不起劲.{0,4}训练|不想动|不太想练|不想练|没心思训练|没动力",
            s,
        )
    )
    done = bool(re.search("练完|已经练了|训练结束", s))
    if before and not re.search("不想练腿|不想练胸|不想练背|不是不想", s):
        add(
            "workout_intention",
            "训练前不太想练" if done else "暂时不想训练",
            {"value": "low", "phase": "before" if done else "current"},
        )
    if "动力" in s:
        add("motivation", s, {"value": "low" if "没动力" in s else "unknown"})
    if (
        re.search(
            "健身没去成|没能去健身房|没去成健身房|没练|没去健身|没有训练|没去训练|没去健身房|今天休息了",
            s,
        )
        and not done
        and not re.search(
            "没练[腿胸背肩](?!,明天)|明天没练|还没练|没练完|没有训练计划", s
        )
    ):
        add(
            "workout_skip",
            text,
            {
                "value": "skipped",
                "reason": "个人安排" if re.search("玩了|聚会|出游", s) else "unknown",
            },
        )
    if done and not re.search("没练完|还没|明天练完", s):
        add("workout_completion", "已练完", {"value": "reported"})
    mood = re.search(
        "太烦|开心|高兴|心情(?:特别|很|挺)?好|心情不错|心情不好|心情低落|很沮丧", s
    )
    if mood and not re.search("不开心|不高兴", s):
        add(
            "emotional_state",
            mood[0],
            {
                "value": "negative"
                if re.search("太烦|不好|低落|沮丧", mood[0])
                else "positive"
            },
        )
    if re.search("恢复好了|恢复不错|练完.*感觉.*好|练完特别舒服|缓过来", s):
        add("recovery_feedback", text, {"value": "feeling_good"}, ttl=2)
    if re.search("好累|累坏|累死|太累|很累|疲惫|疲劳", s) and not re.search(
        "不累|不太累|没有?很累|不疲劳|没那么累|不算|不怎么累", s
    ):
        motion = next((n for n in names if n in s), None)
        add(
            "effort",
            text,
            {"state": "hard", **({"exercise": motion} if motion else {})},
            ttl=2,
        )
    if re.search(
        "不用调整|别调整|不改计划|不要调整|不要改计划|不用改|先别改|只是聊聊", s
    ):
        return [_event("free_note", today, text, {"no_adjust": True}, ttl=1)]
    for phrase, request in [("调换动作顺序", "reorder"), ("换个动作", "substitute")]:
        if phrase in s:
            add("schedule_constraint", text, {"request": request})
    day = today
    from app.evolve.extraction import _number

    s = re.sub(r"周([1-7])", lambda m: "周" + "一二三四五六日"[int(m[1]) - 1], s)
    s = re.sub(r"[一二两三四五六七八九十百]+(?=分钟)", _number, s)
    s = (
        s.replace("明晚", "明天晚上")
        .replace("明早", "明天早上")
        .replace("一刻钟", "15分钟")
        .replace("过两天", "后天")
        .replace("过2天", "后天")
        .replace("半个钟头", "半小时")
        .replace("半钟头", "半小时")
    )
    for clause in re.split(r"[,。!;]|(?=明天|后天|今天)", s):
        if not clause:
            continue
        if clause.startswith(("今天", "明天", "后天")):
            day = today + timedelta(days={"今天": 0, "明天": 1, "后天": 2}[clause[:2]])
        if re.search("明天|后天", clause) and re.search(
            "看情况|还不确定|说不准", clause
        ):
            add("schedule_constraint", clause, {"uncertain": True}, day)
            continue
        if match := re.match("周([一二三四五六日天])", clause):
            day = today + timedelta(
                days=(
                    "一二三四五六日".index(match[1].replace("天", "日"))
                    - today.weekday()
                )
                % 7
            )
        if "周末比较空" in clause:
            for i in range(7):
                free = today + timedelta(days=i)
                if free.weekday() >= 5 and free > day:
                    add("schedule_constraint", clause, {"value": "free"}, free)
        if re.search("只有(上午|下午|晚上)有时间", clause):
            add(
                "schedule_constraint",
                clause,
                {"window": clause.split("只有")[1][:2]},
                day,
            )
        elif re.search("开会|加班|实验.*忙|出差|忙不过来", clause):
            add("schedule_constraint", clause, {"value": "busy"}, day)
        minutes = re.search(r"半个?小时|(\d+)(?:分钟|分钟?左右|小时)", clause)
        if (
            minutes
            and not re.search(
                "睡|休息|跑了|练了|做了|已经|昨天|用了|不止|不只|不是|至少|超过了",
                clause,
            )
            and re.search(
                "只|最多|顶多|至多|能练|限时|时间|腾出|挤出|抽得出|抽出|有|剩", clause
            )
        ):
            n = (
                30
                if minutes[0].startswith("半")
                else int(minutes[1]) * (60 if "小时" in minutes[0] else 1)
            )
            if 0 <= n <= 1440:
                add("available_time", clause, {"minutes": n}, day)
        elif (
            re.search(
                "可以正常练|照常训练|能正常练|有时间|有空|没有?时间|没有?空", clause
            )
            and not re.search("只有(上午|下午|晚上)", clause)
            and not any(
                x["topic"] == "available_time" and x["date"] == str(day) for x in items
            )
        ):
            add(
                "available_time",
                clause,
                {"minutes": 0 if re.search("没有?时间|没有?空", clause) else None},
                day,
            )
    if re.search("说错|更正|改口", s) and any(
        x["topic"] == "available_time" for x in items
    ):
        add("correction", text, {"value": "availability"}, day)
    return items


async def enrich(
    db, uid, body, catalog, today, moment, events, errors, scope, default_day=None
):
    if body.as_note:
        return None
    s = normalize(body.text).replace("和朋友出去吃饭", "出去吃饭")
    if unsafe(s) or re.search(
        "朋友|同事|别人|家人|他今天|她今天|不是我|不要记|别记|不要保存|不记录", s
    ):
        return None
    from app.evolve.rhythm import reported_skip

    skipped = reported_skip(body.text, today, default_day)
    if skipped:
        return [skipped], [], None
    correction = re.search(
        r"不是(?:做了?)?(\d+)(?:个|下|次),?(?:应该)?是(\d+)(?:个|下|次)", s
    )
    if correction and not body.replace_id:
        rows = list(
            await db.scalars(
                select(AgentMemory)
                .where(
                    *scope,
                    AgentMemory.confirmed_at >= moment - timedelta(minutes=15),
                    AgentMemory.value_data["topic"].astext.in_(
                        ["workout", "workout_performance"]
                    ),
                )
                .order_by(AgentMemory.confirmed_at.desc())
            )
        )
        before, after = map(int, correction.groups())
        if not rows or not 1 <= after <= 1000:
            return [], ["请在记忆页选择对应的训练记录。"], None
        matches = []
        for row in rows:
            d = row.value_data
            f = d["fields"].copy()
            if row.source_event_id != rows[0].source_event_id:
                continue
            if d["topic"] == "workout":
                reps = f.get("reps_by_set", [f["reps"]] * f["sets"])
                if reps.count(before) != 1:
                    continue
                f["reps_by_set"] = [after if x == before else x for x in reps]
                f["reps"] = f["reps_by_set"][0]
            elif f.get("actual") == before:
                f["actual"] = after
                if f.get("expected") is not None:
                    f["delta"] = after - f["expected"]
            else:
                continue
            item = _event(
                d["topic"],
                today,
                f"{f['exercise']} 更正为 {after} 次",
                f,
                ttl=d.get("ttl_days"),
                key=row.memory_key,
            )
            item["date"] = d["date"]
            matches.append((item, row))
        if len(matches) != 1:
            return [], ["请指出要纠正的动作和组次。"], None
        return [matches[0][0]], [], matches[0][1]
    names = {x.name_zh: x for x in reversed(catalog)}
    extra = signals(body.text, today, names)
    movement = max((n for n in names if n in s), key=len, default=None)
    diff = re.search(r"比(上次|计划)(?:多|少)做了?(\d+)(?:个|次|下)", s)
    both = re.search(
        r"(?:打算|计划|预计)(?:做)?(\d+)(?:个|次|下).*?(?:最后|实际)(?:做了?)?(\d+)(?:个|次|下)",
        s,
    )
    if movement and (diff or both) and not re.search("明天|后天|没做|没有做", s):
        ex = names[movement]
        weight = MASS.search(s)
        fields = {
            "exercise": movement,
            "exercise_id": ex.id,
            "weight_kg": kg(weight) if weight else None,
            "references": [],
        }
        if both:
            a, b = map(int, both.groups())
            fields.update(expected=a, actual=b, delta=b - a)
        else:
            fields.update(delta=int(diff[2]) * (-1 if "少做" in diff[0] else 1))
        if diff and diff[1] == "上次":
            rows = await workout_history(db, uid, movement, None, None, None)
            if rows:
                h = rows[0]
                item = await db.scalar(
                    select(SessionExercise).where(
                        SessionExercise.session_id == h["session_id"],
                        SessionExercise.exercise_id == h["exercise_id"],
                    )
                )
                fields.update(
                    previous_sets=[
                        {"kg": x.get("weight_kg"), "reps": x.get("reps")}
                        for x in item.sets_data
                    ],
                    references=[h["session_id"]],
                )
        else:
            plans = list(
                await db.scalars(
                    select(PlannedExercise)
                    .join(WorkoutPlan)
                    .where(
                        WorkoutPlan.user_id == uid,
                        WorkoutPlan.is_active,
                        WorkoutPlan.hidden_at.is_(None),
                        PlannedExercise.exercise_id == ex.id,
                        PlannedExercise.day_of_week == today.isoweekday(),
                    )
                )
            )
            if len(plans) == 1:
                p = plans[0]
                fields.update(
                    plan_id=p.plan_id,
                    planned_sets=p.sets,
                    planned_reps=p.reps,
                    references=[p.id],
                )
        fields["question"] = (
            "对应哪一组、实际重量和次数是多少？确认完整训练前仅作表现随记。"
        )
        extra.append(_event("workout_performance", today, body.text, fields, ttl=14))
    if any(e["fields"].get("no_adjust") for e in extra):
        return extra, [], None
    if not extra:
        return None
    if re.search(
        "昨天|前天|上周|天前|不是|不确定|取消|下周|不打算", s
    ) and not re.search("说错|更正", s):
        return None
    if (
        any(x["topic"] == "workout" for x in events)
        and errors
        and re.search("未来|日期|重复|多个动作|次数与", str(errors))
    ):
        return None
    if (
        re.search(r"\d+组", s)
        and errors
        and not (both or diff or any(x["topic"] == "workout" for x in events))
    ):
        return None
    if not errors and all(
        (x["topic"], x["date"]) in {(e["topic"], e["date"]) for e in events}
        for x in extra
    ):
        return None
    keep = [
        e for e in events if e["topic"] not in ("state", "feedback") or "不想练腿" in s
    ]
    for e in extra:
        if not any(x["topic"] == e["topic"] and x["date"] == e["date"] for x in keep):
            keep.append(e)
    if len(keep) > 12:
        return [], ["请分批记录。"], None
    return keep, [], None
