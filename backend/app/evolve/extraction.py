"""Conservative Chinese fragment extraction. No writes, guesses or remote calls."""

import re
import unicodedata
from datetime import date, timedelta

from app.services.agent_intent import contains_health_red_flag

DIGITS = "零一二三四五六七八九"
WHEN = r"\d{4}-\d{1,2}-\d{1,2}|上周[一二三四五六日天]|(?<!\d)\d{1,3}天前|前天|昨天|昨晚|今天|今日|今晚|今早"
MASS = re.compile(
    r"(?<![\d.-])(\d+(?:\.\d+)?)\s*(公斤|千克|kg|磅|lbs?|斤)", re.IGNORECASE
)
SLEEP = r"睡眠差|睡眠不好|睡得不好|没睡好|睡不好|睡得差|睡不够|失眠|熬夜|睡眠不足|睡了?\d+(?:\.\d+)?个?小时|睡得很好|睡得不错|睡好了"
FATIGUE = r"吃力|力竭|很累|疲劳|疲惫|太累|状态差|没力气|轻松|精力充沛"
PAIN = r"疼|痛|受伤|扭伤|拉伤|头晕|眩晕|不适(?!合)|胸闷|发烧|恶心|麻木|不舒服|心悸|气短|呼吸不畅|眼前发黑|晕倒"
TEMP = r"最近|暂时|今天|今早|今晚|这周|昨天|昨晚|这几天|这两天|这次|前天|明天"
SAFETY = (
    "先暂停训练，暂不建议调整负荷。若出现严重或持续的异常，请及时寻求专业医疗帮助。"
)
ALIASES = {"杠铃卧推": "卧推", "杠铃深蹲": "深蹲", "卧推举": "卧推", "俯卧撑": "俯卧撑"}


def unsafe(text: str) -> bool:
    return contains_health_red_flag(text) or bool(re.search(PAIN, text))


def _number(m):
    value = (m if isinstance(m, str) else m[0]).replace("两", "二").replace("〇", "零")
    if "十" not in value and "百" not in value:
        return "".join(str(DIGITS.index(ch)) for ch in value)
    total = current = 0
    for ch in value:
        if ch in DIGITS:
            current = DIGITS.index(ch)
        else:
            total += (current or 1) * (100 if ch == "百" else 10)
            current = 0
    return str(total + current)


def normalize(text: str) -> str:
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text.replace("\n", "，")))
    text = re.sub(
        r"([零一二两三四五六七八九十百]+)点([零一二三四五六七八九]+)(?=公斤|斤|磅|千克)",
        lambda m: _number(m[1]) + "." + _number(m[2]),
        text,
    )
    text = re.sub(
        r"(?<!最后)[零〇一二两三四五六七八九十百]+(?=天前|组|次|个|下|公斤|千克|磅|斤|小时|点|\*|×)",
        _number,
        text,
    )
    text = re.sub(
        r"(\d+)点([零一二三四五六七八九]+)(?=公斤|斤|磅|千克)",
        lambda m: m[1] + "." + _number(m[2]),
        text,
    )
    text = re.sub(r"(睡了?)(\d+)个?半小时", r"\g<1>\g<2>.5小时", text)
    return text


def day_of(marker: str, today: date) -> date:
    if marker.startswith("上周"):
        return today - timedelta(
            days=today.weekday()
            + 7
            - "一二三四五六日".index(marker[-1].replace("天", "日"))
        )
    if marker.endswith("天前"):
        return today - timedelta(days=int(marker[:-2]))
    if "-" in marker:
        return date(*map(int, marker.split("-")))
    return today - timedelta(days={"前天": 2, "昨天": 1, "昨晚": 1}.get(marker, 0))


def kg(match):
    return round(
        float(match[1])
        * {"斤": 0.5, "lb": 0.45359237, "lbs": 0.45359237, "磅": 0.45359237}.get(
            match[2].lower(), 1
        ),
        2,
    )


def _event(topic, day, evidence, fields=None, *, kind="episodic", ttl=None, key=None):
    return {
        "topic": topic,
        "kind": kind,
        "date": day.isoformat(),
        "evidence": evidence,
        "fields": fields or {},
        "ttl_days": ttl,
        "slot": key,
    }


GOAL = r"增肌|减脂|耐力|力量|减重|增重|塑形|维持"
SPLIT_REPS = re.compile(
    r"(?P<sets>\d{1,2})组[,，]?前(?P<n>\d{1,2})组(?:每组|各)?(?P<usual>\d+)(?:个|次|下)"
    r"[,，]?最后(?:一|1)组(?:只做了?|做了?)?(?P<last>\d+)(?:个|次|下)"
)


def _transition(text, day):
    """Only take an explicit new value. Do not infer a goal from rejecting an old one."""
    text = text.rstrip("。！!")
    change = re.fullmatch(
        rf"(?:我|最近|现在|以前|之前)*(?:不想|不再|不准备|想|打算)?(?:{GOAL})了?[,，]?(?:我)?(?:现在|准备|改成|改为|改|转为|开始|打算|想要)+(?:开始)?({GOAL})了?",
        text,
    )
    if change:
        return _event(
            "goal",
            day,
            "我的目标是" + change[1],
            {"goal": change[1]},
            kind="semantic",
            key="goal",
        )
    pref = re.fullmatch(
        r"(?:我)?(?:以前|之前|过去)(?:我)?(?:不喜欢|喜欢|讨厌|不爱)([\u4e00-\u9fa5]{1,10})[,，]?(?:但|不过)?现在(?:我)?(?:可以|能)?(接受|喜欢|不喜欢|不爱)([\u4e00-\u9fa5]{0,10})",
        text,
    )
    if pref and pref[3].rstrip("了") in ("", pref[1]):
        return _event(
            "preference",
            day,
            "现在" + pref[2] + pref[1],
            {"stance": pref[2], "subject": pref[1]},
            kind="semantic",
            key="preference:" + pref[1],
        )


def _workout(clause, day, exercise):
    clause = re.sub(r"^\d{4}-\d{1,2}-\d{1,2}", "", clause)
    mass = list(MASS.finditer(clause))
    pair = re.search(
        r"(\d+)组(?:每组|各|一组|1组|每组做)?(\d+)(?:次|个|下)|(\d+)[xX×*](\d+)", clause
    )
    if re.search(
        r"没有做|没有练|没做|没练|没完成|没能|未做|未练|不做|不练|打算|将要|可以|应该|要做|想练|尝试|计划|准备|目标|想做|下次|打算|预计|如果|大约|大概|可能|差不多|左右|接近|将近|好像|还是|或者|[-~到至]\d|[?？]|能不能|吗$|别记|不要记录",
        clause,
    ):
        return None, "请只填写已经完成的训练，确认准确的组数、次数和重量。"
    if (
        re.search(r"\d+\.\d+组|每组\d+\.\d+|\d+组\d+\.\d+|组\d+秒", clause)
        or len(mass) > 1
        or len(re.findall(r"\d+组", clause)) > 1
        or not pair
    ):
        return (
            None,
            "请按动作分别填写，例如“卧推60公斤4组每组8次”。不同重量请分开记录。",
        )
    if not mass and re.search(
        r"\d+(?=做|练|[，,])|负重|公斤|千克|磅|斤|kg", clause, re.IGNORECASE
    ):
        return None, "请补充明确的重量和单位。"
    sets, reps = map(int, pair.groups()[:2] if pair[1] else pair.groups()[2:])
    weight = kg(mass[0]) if mass else None
    if (
        not 1 <= sets <= 30
        or not 1 <= reps <= 1000
        or (weight is not None and not 0 < weight <= 1000)
    ):
        return None, "组数、次数或重量超出可记录范围。"
    if weight is None and not (
        "自重" in clause or exercise.name_zh in ("引体向上", "俯卧撑", "仰卧起坐")
    ):
        return None, "请说明重量和单位，或明确说自重。"
    return _event(
        "workout",
        day,
        clause,
        {
            "exercise": exercise.name_zh,
            "exercise_id": exercise.id,
            "sets": sets,
            "reps": reps,
            "weight_kg": weight,
        },
    ), None


def extract(
    text, today, catalog, *, default_day=None, previous_text=None, as_note=False
):
    """Return separately reviewable claims and blockers. Split before assigning evidence."""
    normalized = normalize(text)
    if unsafe(normalized):
        return [], [SAFETY]
    if re.search(
        r"不是我|朋友|家人|同事|他今天|她今天|帮别人|替别人|别人|我哥|我弟|我姐|我妹",
        normalized,
    ):
        return [], ["这里只记录你本人的训练和感受，请确认记录对象。"]
    if as_note:
        if re.search("别记|不要记|不记录|取消", normalized):
            return [], ["这段话似乎是在取消记录。请核对一下。"]
        # A dated reflection, not a claim about sets, preferences or the user's plan.
        return [
            _event(
                "feedback",
                default_day or today,
                text.strip(),
                {"verbatim": True},
                ttl=3,
            )
        ], []
    if re.search(
        r"不应该|不打算|不要录入|没有?很累|不累|不吃力|不算吃力|不太吃力|没[有]?力竭|不疲劳|不轻松|没有失眠|不舒服|不是|别记|不要记|不记录|不确定|取消|将来|不打算",
        normalized,
    ):
        return [], ["有否定或不确定的描述，请确认实际发生的内容。"]
    if re.search(
        r"没有?[做练]|没有?完成|未完成(?!计划)|没有?训练|并非|不想记|不太累|没那么累|不怎么累|不要保存|尚未|没有?很轻松|不太轻松",
        normalized,
    ):
        return [], ["请确认实际完成的内容，未完成的动作不会补记。"]
    transition = _transition(normalized, default_day or today)
    if transition:
        return [transition], []
    if re.search(
        r"明天|后天|下周|上周(?![一二三四五六日天])|上个月|前几天|(?<!上)周[一二三四五六日天]|[0-9]{4,}天前|\d+月\d+日|前几次|上次",
        normalized,
    ):
        return [], ["请使用具体日期（YYYY-MM-DD），或从记忆列表选择要纠正的记录。"]

    def compact(m):
        return f"{m['sets']}组每组{m['usual']}次"

    if SPLIT_REPS.search(normalized):
        if re.search(r"[-~到至.]\d+组", normalized):
            return [], ["请明确每组完成的次数。"]
        parts = list(SPLIT_REPS.finditer(normalized))
        simplified = SPLIT_REPS.sub(compact, normalized)
        if (
            len(parts) != 1
            or simplified.count("组每组") != 1
            or len(re.findall(r"\d+组", simplified)) != 1
        ):
            return [], ["不同组次请逐个动作核对。"]
        m = parts[0]
        count, first, usual, last = map(int, m.groups())
        if count != first + 1 or not 1 <= first < 30 or not 1 <= last <= 1000:
            return [], ["各组次数与总组数不符，请核对。"]
        ev, issues = extract(
            simplified,
            today,
            catalog,
            default_day=default_day,
            previous_text=previous_text,
        )
        workouts = [x for x in ev if x["topic"] == "workout"]
        if issues or len(workouts) != 1:
            return [], issues or ["请补全动作、重量和各组次数。"]
        record = workouts[0]
        record["fields"]["reps_by_set"] = [usual] * first + [last]
        record["evidence"] = record["evidence"].replace(compact(m), m[0])
        return ev, []
    normalized = re.sub(
        r"(体重|称重)[,，](?=\d+(?:[.]\d+)?(?:公斤|斤|千克|kg))",
        r"\1",
        normalized,
        flags=re.IGNORECASE,
    )
    # ASR often omits punctuation. Keep repetitions attached to the exercise.
    normalized = re.sub(
        r"[,，](?=每组|各\d|\d+组|做了?\d|\d+(?:公斤|千克|磅|斤|kg))", "", normalized
    )
    normalized = re.sub(
        rf"(?<!^)(?={WHEN}|最后一组|最后1组)|(?<!称了下)(?<=次|个|下)(?=然后|接着|又做|还做|我|体重|早餐|午餐|晚餐)|(?<!^)(?=我的目标|我习惯|我喜欢|我的体重)",
        "，",
        normalized,
    )
    names = {}
    for x in catalog:
        names.setdefault(x.name_zh, x)
    for alias, real in ALIASES.items():
        if real in names:
            names.setdefault(alias, names[real])
    pattern = (
        re.compile("|".join(map(re.escape, sorted(names, key=len, reverse=True))))
        if names
        else None
    )
    events, questions = [], []
    current = default_day or today
    original_times = re.findall(WHEN, normalize(previous_text)) if previous_text else []
    # Retain the scope of a spoken time marker across an inserted separator.
    scoped = False
    for clause in filter(None, re.split(r"[,，。；;！!\n]+", normalized)):
        if clause in ("我", "但", "但是", "然后", "而且", "不过", "还有", "今天我"):
            continue
        times = re.findall(WHEN, clause)
        if times:
            try:
                # Revisiting a form days later must not move an event whose relative wording
                # was left unchanged. A changed marker or ISO date explicitly reschedules it.
                if not (
                    default_day and times == original_times and "-" not in times[0]
                ):
                    current = day_of(times[0], today)
                if current > today or len(times) > 1:
                    raise ValueError
            except ValueError:
                questions.append("请检查日期，不能记录未来的训练。")
                continue
        if re.fullmatch(WHEN, clause) or re.fullmatch(TEMP, clause):
            scoped = True
            continue
        if len(clause) > 180:
            questions.append("请分成更短的句子，每句最多 180 字。")
            continue
        if re.search(
            r"取消|别记录|不要记|不是|好像|可能|大致|差不多|大概|大约|左右|[?？]|吗$",
            clause,
        ):
            questions.append("请删除不确定的内容或改为明确陈述。")
            continue
        if re.search(r"\d+组", clause) and re.search(
            r"喜欢|习惯|目标|偏好|不想|打算|体重", clause
        ):
            questions.append("请把已完成训练与目标、偏好或体重分成两句。")
            continue
        if (
            re.search(r"想|准备|计划|目标|预计|应该|如果|可能|未做|没练|没做", clause)
            and "体重" in clause
            and "目标" not in clause
        ):
            questions.append("请说明实际测量的体重。")
            continue
        before = len(events)
        recent = scoped or bool(times) or bool(re.search(TEMP, clause))
        scoped = False
        exercises = pattern.findall(clause) if pattern else []
        if re.search(SLEEP, clause):
            if re.search(
                r"计划|希望|打算|想睡|需要睡|如果|可能|总是|通常|每天|一定要", clause
            ):
                questions.append("请说明实际睡眠情况。")
                continue
            hours = re.search(r"睡了?(\d+(?:\.\d+)?)个?小时", clause)
            duration = float(hours[1]) if hours else None
            if duration is not None and duration > 24:
                questions.append("请核对睡眠时长。")
                continue
            state = (
                "good"
                if re.search("睡得很好|睡得不错|睡好了", clause)
                else ("reported" if hours else "poor")
            )
            events.append(
                _event(
                    "sleep",
                    current,
                    clause,
                    {"state": state, "hours": duration},
                    ttl=3,
                    key=f"sleep:{current}",
                )
            )
        energy = re.search("精神(?:还可以|一般|不错|很好|很差|不太好)", clause)
        if energy:
            level = (
                "一般"
                if re.search("一般|还可以", clause)
                else ("好" if re.search("不错|很好", clause) else "差")
            )
            events.append(
                _event(
                    "energy",
                    current,
                    clause,
                    {"state": level},
                    ttl=1,
                    key=f"energy:{current}",
                )
            )
        effort = re.search(FATIGUE, clause)
        if effort:
            if len(exercises) > 1 or len(re.findall(FATIGUE, clause)) > 1:
                questions.append("请按动作分别说说感受。")
                continue
            state = (
                "easy"
                if re.search("轻松|精力充沛", clause)
                and not re.search("不轻松|并非轻松", clause)
                else "hard"
            )
            motion = names[exercises[0]] if exercises else None
            if (
                not motion
                and re.search(r"最后(?:一|1)组", clause)
                and events
                and events[-1]["topic"] == "workout"
                and events[-1]["date"] == current.isoformat()
            ):
                details = events[-1]["fields"]
                motion = names.get(details["exercise"])
            remark = motion.name_zh + " · " + effort[0] if motion else clause
            events.append(
                _event(
                    "effort",
                    current,
                    remark,
                    {
                        "state": state,
                        **(
                            {"exercise": motion.name_zh, "exercise_id": motion.id}
                            if motion
                            else {}
                        ),
                    },
                    ttl=3,
                    key=f"effort:{current}" + (":" + motion.id if motion else ""),
                )
            )
        if "体重" in clause and "目标" not in clause:
            weights = list(MASS.finditer(clause))
            if len(weights) != 1 or not 20 <= kg(weights[0]) <= 500:
                questions.append("请确认体重和单位。")
                continue
            events.append(
                _event(
                    "weight",
                    current,
                    clause,
                    {"weight_kg": kg(weights[0])},
                    key=f"weight:{current}",
                )
            )
        elif re.search(r"目标|想要增肌|想要减脂", clause):
            if recent:
                events.append(_event("state", current, clause, ttl=1))
                continue
            if not re.search(r"增肌|减脂|耐力|力量|减重|增重|塑形|维持|跑步", clause):
                questions.append("请写清楚训练目标。")
                continue
            events.append(_event("goal", current, clause, kind="semantic", key="goal"))
        elif re.search("喜欢|偏好|不想|倾向|习惯|通常|每次|一般都|不爱|更爱", clause):
            temporary = recent or "不想" in clause
            routine = bool(re.search("习惯|通常|每次|一般都", clause))
            topic = "state" if temporary else ("routine" if routine else "preference")
            area = next(
                (
                    k
                    for k, rx in (
                        ("time", "早|晚|上午|下午|中午|夜间"),
                        ("place", "家里|健身房|居家"),
                        ("legs", "腿|下肢"),
                        ("rest", "休息|间歇"),
                    )
                    if re.search(rx, clause)
                ),
                None,
            )
            if area is None and exercises:
                area = exercises[0]
            if not area and "跑步" in clause:
                area = "跑步"
            slot = f"{topic}:{area}" if area and not temporary else None
            events.append(
                _event(
                    topic,
                    current,
                    clause,
                    kind="episodic"
                    if temporary
                    else ("procedural" if routine else "semantic"),
                    ttl=1 if temporary else None,
                    key=slot,
                )
            )
        elif (
            exercises
            and effort
            and not re.search(r"\d|公斤|千克|自重", re.sub(WHEN, "", clause))
        ):
            continue
        elif exercises or (len(events) == before and re.search(r"\d+组", clause)):
            if len(exercises) != 1:
                questions.append("请核对动作名称，多个动作用逗号隔开。")
                continue
            item, error = _workout(clause, current, names[exercises[0]])
            if error:
                questions.append(error)
            else:
                events.append(item)
        elif re.search("早餐|午餐|晚餐|吃了|喝了", clause):
            events.append(_event("meal_note", current, clause))
        elif re.search(
            "反馈|建议有用|建议没用|没采纳|采纳了|按计划完成|未完成计划", clause
        ):
            events.append(_event("feedback", current, clause, ttl=14))
        if len(events) == before and not questions:
            questions.append(f"请补充具体信息或移除未识别的片段「{clause[:30]}」。")
    if len(events) > 12:
        return [], ["单次最多确认 12 条信息，请分批提交。"]
    if not events and not questions:
        questions.append("请说明要记录的训练、状态、目标或偏好。")
    return events, list(dict.fromkeys(questions))
