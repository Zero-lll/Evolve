"""Synthetic acceptance contract. No imports from Evolve or archived assessments."""

import hashlib
import json
import random
from datetime import date, timedelta
from pathlib import Path

rng = random.Random(752103)
cases = []


def group(name, lines):
    for line in lines.split("|"):
        i = len(cases)
        day = date(2027, 1, 4) + timedelta(days=rng.randrange(200))
        n = rng.randint(7, 10)
        short = rng.choice([1, 2, 3])
        cap = rng.choice([17, 18, 19, 20])
        plan = [n, 0, 0, 0, 0, 0, 0]
        expected = [(j, x) if x else None for j, x in enumerate(plan)]
        limits = {}
        locks = []
        kind = "KEEP"
        if name == "fatigue":
            limits = {0: cap}
            plan[3] = short
            kind = "SHORTEN"
        if name == "swap":
            limits = {0: cap}
            plan[2] = short
            kind = "SWAP"
        if name == "chain":
            plan[1] = rng.randint(4, 7)
            locks = [3]
            kind = "RESCHEDULE"
            limits = {1: None}
        if name == "cycle":
            plan[2] = 5
            plan[4] = 2
            limits = {0: 26, 2: 14}
            kind = "RESCHEDULE"
        if name == "trim":
            plan[1] = 8
            plan[2] = 9
            limits = {0: cap, 1: 13, 2: 21}
            kind = "SHORTEN"
        if name == "move":
            plan[5] = rng.randint(3, 6)
            limits = {2: None}
            kind = "POSTPONE"
        if name == "unclear":
            kind = "ASK"
        if name == "locked":
            locks = [0]
            limits = {0: cap}
        if name == "retract":
            limits = {0: None}
        expected = [(j, x) if x else None for j, x in enumerate(plan)]
        if kind == "SHORTEN":
            for j, minutes in limits.items():
                expected[j] = (j, (minutes - 5) // 4)
        if name == "chain":
            expected[0], expected[1], expected[4] = None, expected[0], expected[1]
        if name == "cycle":
            expected[0], expected[2], expected[4] = (
                expected[2],
                expected[4],
                expected[0],
            )
        if name == "swap":
            expected[0], expected[2] = expected[2], expected[0]
        if name == "move":
            expected[0], expected[2] = None, expected[0]
        cases.append(
            {
                "id": f"hold-{i:03}",
                "case": name,
                "text": line.replace("N", str(cap)),
                "date": str(day),
                "layout": plan,
                "locks": locks,
                "limits": limits,
                "kind": kind,
                "final": expected,
            }
        )


group(
    "fatigue",
    "没睡好，今天只剩N分钟|今天累得够呛，训练最多N分钟|我很疲惫，今天能挤出N分钟|减脂期，今天实在太累了，只有N分钟|我今天挺累的，能练N分钟|今天好累，就N分钟能动一动",
)
group(
    "swap",
    "今天开会只留了N分钟|今天最多能训练N分钟，尽量别砍组数|今天空档仅N分钟|我今天最多抽得出N分钟|今天练的时间就N分钟|今天有N分钟可以练，能换就换",
)
group(
    "chain",
    "今天去不了，明天有时间补上|今天没去健身，明天能补，原来那次往后放|今天没练成，明天有空补练|今天没法去训练，明天有空|今天临时取消训练，明天能练|今天不练了，明天可以补",
)
group(
    "cycle",
    "今天只有26分钟，后天只有14分钟，尽量都保留|今天最多26分钟，后天最多14分钟，别减少总组数|今天限时26分钟，隔一天只有14分钟，想换着练|今天剩26分钟，后天剩14分钟，不想丢组数|今天能练26分钟，后天能练14分钟，尽量不减量|我今天挤出26分钟，两天后只能抽出14分钟，能调换就调换",
)
group(
    "trim",
    "今天仅N分钟，明天只有13分钟，后天最多21分钟|今天限时N分钟，明天限时13分钟，后天限时21分钟|今天剩N分钟，明早能练13分钟，后天能练21分钟|今天只有N分钟，明天只有十三分钟，后天只有二十一分钟|今明后三天分别只有N、13、21分钟|今天最多N分钟，明天剩13分钟，后天只有21分钟",
)
group(
    "move",
    "今天不去了，后天有空补|今天没练，过两天能补练|今天没去成，后天可以正常练|今天没训练，后天有时间|今天临时取消，后天能练|今天不能练，两天后有空",
)
group(
    "unclear",
    "今天可能只剩一刻钟，还没定|今天不一定能练，时间待定|今天或许能腾出20分钟|今天没准只能练半小时|今天不知道能练多久|今天只有十分钟还是二十分钟，我也说不准",
)
group(
    "locked",
    "今天只能腾出N分钟|今天就剩下N分钟|今天仅能练N分钟|今天开完会还剩N分钟|今天挤一挤只有N分钟|今天训练时长上限N分钟",
)
group(
    "retract",
    "今天本来只有10分钟，会议取消了，现在能照常训练|今天说错了，不限时了|今天不是只能练15分钟，已经有空了|今天原本只有20分钟，现在恢复正常训练|今天之前的时间限制取消了|今天改口，还是能正常练",
)
group(
    "nochange",
    "今天刚练完，花了20分钟|要是今天只有15分钟怎么办，先别动计划|昨天忙到没练，今天照旧|今天差点没练，不过最后练完了|不想减少组数，也不需要改计划|今天不是没练，跑了半个小时",
)
assert len({c["text"] for c in cases}) == 60
data = json.dumps(cases, ensure_ascii=False, indent=1) + "\n"
p = Path(__file__).with_name("frozen.json")
if p.exists():
    assert p.read_text("utf8") == data
else:
    p.write_bytes(data.encode())
print(hashlib.sha256(data.encode()).hexdigest())
