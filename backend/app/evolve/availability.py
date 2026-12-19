"""Scope spoken time limits to a date before interpreting certainty and corrections."""

import re
from datetime import timedelta

from app.evolve.extraction import _number

MARKERS = r"今天|明天|大后天|后天|周[一二三四五六日天]|(?<!\d)[1-6]天后|隔(?:一|1)天"
MAYBE = r"等通知|等.*回复|等我消息|还要看|说不好|还两说|不好说|还说不准|未确定|不一定|未必|(?<!尽)可能|也许|或许|没准|看情况|不确定|说不准|还没定|待定|不清楚|不知道|还没决定|如果|假如|要是|二选一|还是.{0,5}分钟"
RELEASE = r"不限时|不再限时|时间限制取消|取消.{0,4}时间限制|恢复正常训练|照常训练|能正常练|可以正常练|有空|有时间"
ZERO = r"没(?:有)?(?:时间|空)|一点时间也没有|抽不出时间|练不了|没时间练|无法训练"
DURATION = re.compile(r"半个?小时|(?<![\d.])(\d+)(分钟|分左右|小时)")


DENIED = re.compile(r"(?:没有说|没说|没讲过|并没表示|没表示|没提过|并未说)[^,。!;]*")


def parse(s, today, add):
    s = re.sub(r"周([1-7])", lambda m: "周" + "一二三四五六日"[int(m[1]) - 1], s)
    s = re.sub(r"[一二两三四五六七八九十百]+(?=分钟|天后)", _number, s)
    s = re.sub(r"[一二两三四五六七八九十百]+(?=[、,][0-9]+分钟)", _number, s)
    for a, b in (
        ("今晚", "今天晚上"),
        ("明晚", "明天晚上"),
        ("明早", "明天早上"),
        ("一刻钟", "15分钟"),
        ("过两天", "后天"),
        ("过2天", "后天"),
        ("半个钟头", "半小时"),
        ("半钟头", "半小时"),
    ):
        s = s.replace(a, b)
    # Avoid mapping out-of-window references to this week.
    if re.search(r"下周|上周末|(?<!\d)(?:[7-9]|\d{2,})天后", s):
        return
    # Distinguish when an estimate was made from the day it concerns.
    s = re.sub("是我?(?:昨天|之前|刚才)的(?:估计|预计|猜测)", "是原估计", s)
    s = re.sub(r"(?:从)?\d+个?小时(?:缩到|压到|改成|改为)", "现在只有", s)
    s = re.sub(
        r"("
        + MARKERS
        + r")(?:和|、|与)("
        + MARKERS
        + r")分别(?:只剩|只有|最多|限时|有)?(\d+)(?:分钟)?[、,和](\d+)分钟",
        r"\1只有\3分钟,\2只有\4分钟",
        s,
    )
    sequence = re.search(
        r"(?:今明后三天|今明后|今天、明天、后天)(?:分别|各)?(?:只有|剩|最多)?(\d+)[、,](\d+)[、,](\d+)分钟",
        s,
    )
    if sequence:
        s = s.replace(
            sequence[0],
            ",".join(
                f"{d}只有{v}分钟"
                for d, v in zip(
                    ("今天", "明天", "后天"), sequence.groups(), strict=True
                )
            ),
        )
    s = re.sub(r"(可能|也许|如果|不是|假如|要是|或许)(" + MARKERS + r")", r"\2\1", s)
    grouped = {}
    marker = ""
    day = today
    chunks = re.split(r"(" + MARKERS + r"|昨天|前天|上周[一二三四五六日天])", s)
    for i, c in enumerate(chunks):
        if i % 2:
            marker = c
            if c.startswith("隔"):
                if day is not None:
                    day += timedelta(days=2)
                    if day > today + timedelta(days=6):
                        day = None
                continue
            if c.startswith("周"):
                n = (
                    "一二三四五六日".index(c[1].replace("天", "日")) - today.weekday()
                ) % 7
            else:
                n = (
                    int(c[0])
                    if c[0].isdigit()
                    else {"今天": 0, "明天": 1, "后天": 2, "大后天": 3}.get(c, -1)
                )
            day = today + timedelta(days=n) if n >= 0 else None
        elif c and day is not None:
            grouped.setdefault(day, []).append(marker + c)
    for day, parts in grouped.items():
        text = ",".join(parts)
        if not text.strip(" ,。!"):
            continue
        if (
            re.search(MAYBE, text.replace("可能只能练", "只能练"))
            and re.search("时间|练|分钟|小时|空|定|看情况|说不准", text)
        ) or re.search(r"分钟(?:吗|[?])|\d+(?:分钟)?(?:到|至|或|[-~])\d+分钟", text):
            add("schedule_constraint", text, {"uncertain": True}, day)
            continue
        if "周末比较空" in text:
            for i in range(7):
                free = today + timedelta(days=i)
                if free.weekday() >= 5 and free > day:
                    add("schedule_constraint", "周末比较空", {"value": "free"}, free)
        window = re.search("只有(上午|下午|晚上)有时间", text)
        if window:
            add("schedule_constraint", text, {"window": window[1]}, day)
            continue
        if re.search("不能练|不打算练|不愿练|不练了", text) and not re.search(
            "不是|更正|说错", text
        ):
            add("schedule_constraint", text, {"value": "busy"}, day)
            continue
        values = []
        for clause in re.split("[,。!;]", text):
            if re.search(
                "另外|其余|其他日|其他天|别的日子|午饭|午餐|晚饭|吃饭|热身用|会议时长",
                clause,
            ):
                continue
            clause = re.sub(r"从?\d+分钟(?:缩到|压到|改成|改为)", "现在只有", clause)
            if re.search(
                "睡了|睡眠|跑了|练了|做了|已经练|练完|用了|耗时|花了|不止|不只|不是|至少|超过了|休息了|热身了|通勤|路上",
                clause,
            ):
                continue
            minutes = list(DURATION.finditer(clause))
            if re.search("并非|不能正常|不可以|不可能|没有说|未必|限时没取消", clause):
                continue
            if minutes and re.search(
                "只|最多|顶多|至多|能练|先留|不超过|限时|时间|腾出|挤出|抽得出|抽出|有|剩|仅|上限|空档|就|能训练",
                clause,
            ):
                for m in minutes:
                    n = (
                        30
                        if m[0].startswith("半")
                        else int(m[1]) * (60 if m[2] == "小时" else 1)
                    )
                    if 0 <= n <= 1440:
                        values.append(n)
            elif re.search("不想练", clause):
                # A decision to skip is not a numeric time budget.
                continue
            elif re.search(ZERO, clause):
                values.append(0)
            elif re.search(RELEASE, clause) or re.search(
                r"(?:可以|能)(?:补练?|练)(?:了|上)?$", clause
            ):
                values.append(None)
        correction = bool(
            re.search("说错|更正|改口|取消|不限时|恢复正常|改为|改成|现在", text)
        )
        if len(set(values)) > 1 and not correction:
            add("schedule_constraint", text, {"uncertain": True}, day)
            continue
        if re.search("开会|加班|实验.*忙|出差|忙不过来", text) and not re.search(
            "取消|不用加班|不加班", text
        ):
            add("schedule_constraint", text, {"value": "busy"}, day)
        if values:
            fields = {"minutes": values[-1]}
            if re.search(
                "不能换天|别动其他|不考虑延期|不考虑互换|不能调期|不要互换|请精简|今天减组|别挪|不挪|不要调期|不调期|别换日|别换天|不换天|不想调到|其他.*别动|后面.*不要动|后面.*别动|不改日期|别改日期|只改今天|想减量|想少做|少做几组",
                s,
            ) and not re.search("不想减量|不想少做|不要少做", s):
                fields["fixed_day"] = True
            if re.search(
                "不要减组|别删动作|动作别删|不许减组|不能减组|别减组|不要砍组|不能少一组|一组也不能少|不要删动作|不允许减量",
                s,
            ):
                fields["preserve"] = True
            if "可能只能练" in text:
                fields["tentative"] = True
            add("available_time", text, fields, day)
            if correction or re.search("说错|更正|改口", s):
                add("correction", text, {"value": "availability"}, day)
