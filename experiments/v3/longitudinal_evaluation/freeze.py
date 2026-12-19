"""Synthetic chronological streams. No dependency on the serving parser."""

import hashlib
import json
import random
from pathlib import Path

SCENES = [
    ("今天不想练了", "今天没心思训练", "workout_intention", "ask"),
    (
        "今天没练，出去玩了，心情特别好",
        "今天没去健身，明天有时间",
        "workout_skip",
        "rest",
    ),
    ("明天只有{m}分钟", "明天开会，最多能练{m}分钟", "available_time", "short"),
    (
        "刚才说错了，我明天有时间，可以正常练",
        "更正一下，明天能照常训练",
        "correction",
        "keep",
    ),
    ("今天很累", "今天太累了", "subjective_fatigue", "short"),
    (
        "我今天虽然不太想练，但是练完以后感觉特别好",
        "今天练完了，感觉特别好",
        "workout_completion",
        "keep",
    ),
    ("今天特别开心", "今天心情不错", "emotional_state", "keep"),
    (
        "今天卧推最后一组比计划多做了5个",
        "今天卧推比上次多做了五个",
        "workout_performance",
        "ask",
    ),
    ("今天没睡好", "昨晚睡眠不足", "sleep", "short"),
    ("今天只有{m}分钟", "今天加班，只剩{m}分钟", "available_time", "short"),
    ("今天很累", "今天好累啊", "subjective_fatigue", "short"),
    ("今天好累啊", "今天疲惫", "subjective_fatigue", "short"),
]


def generate():
    for i in range(24):
        rng = random.Random(310 + i)
        order = list(range(12))
        rng.shuffle(order)
        order.remove(3)
        order.insert(order.index(2) + 1, 3)
        day = 0
        for n, j in enumerate(order):
            if j != 3:
                day += rng.randint(3, 5)
            a, b, k, act = SCENES[j]
            m = rng.choice([15, 20, 25, 30])
            yield dict(
                uid=i,
                split="dev" if i < 8 else "test",
                seq=n,
                day=day,
                text=(a if i < 8 else b).format(m=m),
                expected=k,
                action=act,
                cap=m if k == "available_time" else None,
                offset=int(j in (2, 3)),
                actual=rng.random() < 0.78,
                preference=["上午", "晚上"][i % 2],
            )


if __name__ == "__main__":
    raw = json.dumps(list(generate()), indent=1, ensure_ascii=False).encode()
    Path(__file__).with_name("frozen.json").write_bytes(raw)
    print(hashlib.sha256(raw).hexdigest())
