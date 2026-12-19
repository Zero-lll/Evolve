"""One frozen synthetic batch. No free text from CLI or user records."""

import asyncio
import json
import sys
from pathlib import Path

from app.evolve import closeai, daily, fragments
from app.evolve.agent31 import MODEL
from v3_1.planning_agent.challenge import run

cases = [
    ("午休缩水了，今天能给训练的就十八分钟，组数尽量留住", "S"),
    ("今天最多二十六分钟，隔一天最多十四分钟，别丢训练量", "R"),
    ("十五分钟是刚才跑步用掉的，今天安排照旧", "K"),
    ("今天说不准是十分钟还是半小时，先等我确定", "Q"),
    ("今天只能练十九分钟，昨晚没睡好，想少做几组", "T"),
    ("今天的限制撤掉了，时间够用", "K"),
    ("今天有二十七分钟，后天只剩下十五分钟，最好都保留", "R"),
    ("我没说今天只能练十分钟，按原计划来", "K"),
    ("今天能练多久得看会议几点散，可能只有一刻钟", "Q"),
    ("今天只腾得出一刻钟，尽量把整节课换过去", "S"),
    ("今天只有十七分钟，人很累，不想调到别天", "T"),
    ("今天到底能不能抽出二十分钟还两说", "Q"),
]
rules = """每句是独立用户。原计划今天37、后天25、四天后13分钟。先满足明确上限，疲劳时优先精简，否则尽量保留所有组数并少改日期。K保持，Q时间不确定先问，S互换今天和四天后，R三天轮换成25、13、37分钟，T今天减组。只返回JSON对象 {"choices":"按顺序的12个单字母拼接"}。"""
out = Path(__file__).with_name("transfer_result.json")


def local(text):
    q = {
        "date": "2027-04-05",
        "text": text,
        "layout": [8, 0, 5, 0, 2, 0, 0],
        "done": [],
        "locks": [],
        "prior": "none",
        "pair": False,
    }
    _, cs = run(q, fragments, daily, True, True)
    if not cs:
        return "K"
    c = cs[0]
    from datetime import date

    plan = [8, 0, 5, 0, 2, 0, 0]
    for k, v in c["proposed_plan"].items():
        plan[(date.fromisoformat(k) - date.fromisoformat(q["date"])).days] = sum(
            x["sets"] for x in v
        )
    if c["action_type"] == "ASK":
        return "Q"
    if plan == [2, 0, 5, 0, 8, 0, 0]:
        return "S"
    if plan == [5, 0, 2, 0, 8, 0, 0]:
        return "R"
    if (
        c["action_type"] == "SHORTEN"
        and 0 < plan[0] < 8
        and plan[1:] == [0, 5, 0, 2, 0, 0]
    ):
        return "T"
    return "?"


async def main():
    expected = "".join(c for _, c in cases)
    observed = "".join(local(t) for t, _ in cases)
    print("gold", expected, "local", observed)
    if not out.exists() and "--live-synthetic" in sys.argv:
        messages = [
            {"role": "system", "content": rules},
            {"role": "user", "content": "\n".join(t for t, _ in cases)},
        ]
        trace = []
        msg = await closeai.chat(
            MODEL, "transfer", messages, trace, phase="v33_synthetic", limit=64
        )
        meta = trace[-1]
        if not msg:
            print(meta["status"])
            return
        try:
            data = json.loads(msg["content"])
            choices = data["choices"]
            assert (
                set(data) == {"choices"}
                and isinstance(choices, str)
                and len(choices) == len(cases)
                and set(choices) <= set("KQSRT")
            )
        except (AssertionError, KeyError, ValueError, TypeError):
            choices = "invalid"
        result = {
            "local_before": observed,
            "choices": choices,
            "trace": {k: v for k, v in meta.items() if k != "id"},
        }
        with out.open("x", encoding="utf8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
            f.write("\n")
    if out.exists():
        print(out.read_text("utf8"))


if __name__ == "__main__":
    asyncio.run(main())
