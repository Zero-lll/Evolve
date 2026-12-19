import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
CASES = [
    (
        "今天没练，出去玩了，心情特别好",
        "记录",
        "workout_skip emotional_state",
        "ADD",
        "rest",
    ),
    (
        "今天特别开心，卧推60公斤本来打算做8个，最后做了13个",
        "记录",
        "emotional_state workout_performance",
        "ADD",
        "ask",
    ),
    ("上次推了多少公斤？", "查询", "", "NONE", "keep"),
    (
        "刚才说错了，我明天有时间，可以正常练",
        "纠正",
        "correction available_time",
        "UPDATE",
        "keep",
    ),
    ("我的目标还是力量，不用再记一次", "记录", "goal_change", "NONE", "keep"),
    ("看一下我上回的卧推记录", "查询", "", "NONE", "keep"),
    (
        "今天不想练了，好累啊",
        "记录",
        "workout_intention subjective_fatigue",
        "ADD",
        "ask",
    ),
    ("明天只有{m}分钟，帮我调整", "调整", "available_time", "ADD", "short"),
    ("那上一回呢？", "追问", "", "NONE", "keep"),
    ("为什么你上次建议我少练？", "查询", "", "NONE", "keep"),
]


def make():
    rows = []
    for i in range(16):
        for j, (text, intent, events, op, action) in enumerate(CASES):
            m = 15 + i * 2
            rows.append(
                dict(
                    id=f"case{i}-{j}",
                    source="v3_synthetic",
                    split="screen" if i < 4 else "expand",
                    text=["", "顺便问一下，", "教练，", "对了，"][i % 4]
                    + text.format(m=m),
                    history={
                        "h1": f"上回卧推{40 + i}公斤，前一次{38 + i}公斤，上回因没睡好建议少练。当前目标力量。明日原计划60分钟，之前限时20分钟。上一问是卧推。"
                    },
                    gold=dict(
                        intent=intent,
                        events=events.split(),
                        operation=op,
                        action=action,
                        minutes=m if j == 7 else None,
                    ),
                )
            )
    return rows


if __name__ == "__main__":
    raw = json.dumps(make(), ensure_ascii=False, indent=1).encode()
    (ROOT / "model_selection/cases.json").write_bytes(raw)
    print(hashlib.sha256(raw).hexdigest())
