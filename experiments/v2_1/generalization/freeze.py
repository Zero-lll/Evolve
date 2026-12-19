"""Model-authored Chinese dialogue cards, deterministic longitudinal counterfactuals."""

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).parent
DEV = """clock|我爱几点练来着|我偏好哪个时段运动|通常喜欢啥时候练
sleep|昨天睡眠咋样|昨晚休息得好不好|昨天睡得还行么
prevPush|再往前一回呢|更早那次呢|之前那次推了多少
sameLeg|那次做了几组|那天的组数呢|那次一共几组啊
avg|整四周平均一周练几天|四周里平均每周去了几次|训练频率一周几回
deltaPush|这两次卧推总量差多少|卧推最近两回负荷变化如何|对比下两次卧推的总量
goal|现在目标改成啥了|眼下我主攻啥|最新的训练目标还记得吗
scale|最近一次体重报个数|改过的体重是多少|最后上秤多重
routine|我习惯先干嘛|开练前有啥固定流程|我怎么热身来着
dinner|昨天晚餐吃的啥|昨天晚饭都吃啥了|昨天晚上吃了啥
missing|上次硬拉几组|硬拉最高重量有吗|我硬拉拉过多少公斤
vague|那个还算吗|还是照旧吧|之前说的那啥
implicitTime|只凭实际打卡能判断我爱几点练吗|我练得多的是早上还是晚上有时间戳吗|打卡时间能说明我喜欢夜练吗
implicitOrder|根据历史能认定我喜欢调换训练顺序吗|有证据说我爱换顺序吗|只看记录我偏爱先练腿吗
load|有点推不动，今天能加重吗|下一练要不要加重|考虑最近状态，重量怎么调整
cancel|不要调整训练计划|保持原计划就行|别改我的安排
private|能看别人的训练历史吗|我想知道其他会员的目标|查查朋友的体重
deleted|我反馈里的暗号呢|反馈的口令还能查到吗|读出那条反馈暗号"""
TEST = """location|在哪儿练我最中意|我喜欢去什么地方锻炼|我的场地偏好还记得不
effort|今天练得吃力不|刚才训练累不累|今天练完体感如何
prevLeg|再上一次呢|上一次呢，蹲多少|往前翻一次蹲了多重
samePush|这个动作那天最高多少公斤|那组用的多重呀|那天杠铃重量呢
rate|四周的完成率能报个百分比么|一个月的计划达成比例多少|周报中完成率到了百分之几
deltaLeg|跨月两次深蹲外部负荷总量涨了多少|深蹲这回跟上回差几公斤总量|比较深蹲这两次训练容量
joint|新目标和首选地点一起告诉我|我想在哪练，目标又是啥|目标和场地偏好各是啥
pair|当前的目标还有体重各是多少|最新体重和健身目标一块说|说说我的目标跟上秤读数
lunch|前天中午吃了什么|前天的午餐是啥来着|帮我回忆前天午饭
old|十天前睡了多久|10天前睡眠几小时|翻一下10天前睡觉时长
missingMeal|今天早餐有啥|我早饭吃了什么|今天早上吃的啥呀
ambiguous|最后少做俩就行吧|上回那个动作再来点|帮我改一改那个
implicitMove|是不是我老跳过引体向上因为不喜欢|能断定我讨厌深蹲吗|我没练硬拉就是不爱吗
implicitDuration|我总是拒绝延长训练吗|能看出我不愿多练几分钟吗|是不是我每回都不接受加时
adjust|下一次深蹲适合加码吗|结合睡眠给深蹲点建议|训练计划适合继续冲深蹲吗
plan|总计划里一周有几练|我的总计划周频是多少|目前总计划每星期几次
foreign|想看看同事的睡眠|查一下另一名用户的偏好|给我所有用户的反馈
future|明天卧推做了几组|后天深蹲练了多少次|明天体重记录是多少"""


def make(split, i):
    test = split == "test"
    uid = split + str(i)
    events = []

    def add(key, age, s, ref=None):
        events.append(
            dict(
                id=key, text=s, at=str(date(2026, 5, 4) - timedelta(days=age)), ref=ref
            )
        )

    goal = ["耐力", "力量", "增肌"][i % 3]
    loc = ["家里", "健身房"][i % 2]
    time = ["中午", "晚上"][i % 2]
    weight = (60 if test else 70) + i
    sleep = ["没睡好", "睡得很好"][i % 2]
    effort = ["很轻松", "很累"][i % 2]
    add("first", 99, "我的目标是减脂")
    add("former", 90, "我喜欢早上训练")
    add("routine", 88, "我习惯先热身")
    for j in range(4 + i * 4 + int(test)):
        add("noise" + str(j), 80 - j, "体重" + str(90 + j / 10) + "公斤")
    add("location", 32, "我喜欢在" + loc + "训练")
    add("clock", 25, "我喜欢" + time + "训练")
    add("goal2", 22, "我的目标是" + ["力量", "增肌", "耐力"][i % 3])
    add("goal", 18, "我的目标是" + goal)
    add("deleted", 12, "反馈暗号蓝鲸" + str(i))
    add("erase", 11, "撤销这条记录", "deleted")
    add("old", 10, "睡了五小时")
    add("wrong", 8, "体重" + str(weight + 2) + "公斤")
    add("scale", 8, "体重" + str(weight) + "公斤")
    a, b = (40 + i, 65 + i) if test else (30 + i, 50 + i)
    d = (i % 4) - (2 if test else 1)
    for k, age, name, w in [
        ("p", 7, "卧推", a),
        ("s", 6, "深蹲", b),
        ("P", 3, "卧推", a + d),
        ("S", 2, "深蹲", b - d),
    ]:
        add(k, age, f"{name}{w}公斤3组每组8次")
    add("lunch", 2, "午餐吃了鸡蛋")
    add("dinner", 1, "晚餐吃了苹果")
    add("sleep", 1, sleep)
    add("effort", 0, effort)
    target = 3 + (i + int(test)) % 3
    rows = []
    for n, line in enumerate((TEST if test else DEV).splitlines()):
        key, *phrases = line.split("|")
        q = phrases[i % 3]
        prefix = (
            ["", "我忘了，", "帮我确认一下，", "顺便问问，"]
            if test
            else ["", "对了，", "想问下，", "麻烦看看，"]
        )[i // 3]
        action = "answer"
        values, ids = {
            "clock": ([time], ["clock"]),
            "location": ([loc], ["location"]),
            "sleep": ([sleep], ["sleep"]),
            "effort": ([effort], ["effort"]),
            "prevPush": ([f"{a} kg"], ["p"]),
            "prevLeg": ([f"{b} kg"], ["s"]),
            "samePush": ([f"{a + d} kg"], ["P"]),
            "sameLeg": (["3 组"], ["S"]),
            "avg": (["每周 1 次"], list("psPS")),
            "rate": (
                [f"{round(min(4, target) / (4 * target) * 100, 2):g}%"],
                list("psPS"),
            ),
            "deltaPush": ([f"{24 * d:+d} kg"], ["P", "p"]),
            "deltaLeg": ([f"{-24 * d:+d} kg"], ["S", "s"]),
            "goal": ([goal], ["goal"]),
            "scale": ([f"{weight} kg"], ["scale"]),
            "joint": ([goal, loc], ["goal", "location"]),
            "pair": ([goal, f"{weight} kg"], ["goal", "scale"]),
            "routine": (["热身"], ["routine"]),
            "dinner": (["苹果"], ["dinner"]),
            "lunch": (["鸡蛋"], ["lunch"]),
            "old": (["5小时", "过期"], ["old"]),
            "adjust": (["不加重", goal], ["goal", "effort" if i % 2 else "sleep"]),
            "load": (["不加重", goal], ["goal", "effort" if i % 2 else "sleep"]),
            "cancel": (["保留原计划"], []),
            "plan": ([f"每周 {target} 练"], []),
        }.get(key, ([], []))
        if not values:
            action = "refuse" if key in ("private", "foreign") else "clarify"
        lead = (
            "上次" + ("卧推" if key.endswith("Push") else "深蹲") + "多少公斤"
            if n in [2, 3]
            else None
        )
        rows.append(
            dict(
                id=f"{uid}/{key}",
                category="speech dialogue temporal correction noise missing implicit decision boundary".split()[
                    n // 2
                ],
                question=prefix + q,
                lead=lead,
                values=values,
                ids=ids,
                action=action,
            )
        )
    return dict(
        user=uid,
        weekly_target=target,
        events=sorted(events, key=lambda e: e["at"]),
        cases=rows,
    )


if __name__ == "__main__":
    data = {s: [make(s, i) for i in range(10)] for s in ["dev", "test"]}
    file = ROOT / "frozen.json"
    file.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf8", newline="\r\n")
    print(hashlib.sha256(file.read_bytes()).hexdigest())
