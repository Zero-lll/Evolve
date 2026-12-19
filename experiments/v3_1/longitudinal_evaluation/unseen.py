"""Distinct colloquial expressions, exact target day and value. No model calls."""

import json
from datetime import date, timedelta
from pathlib import Path

from app.evolve.fragments import TYPES, signals

ROOT = Path(__file__).parents[1]
queries = [
    ("明早我得赶高铁，能练十五分钟", "available_time", 1, 15),
    ("过两天得值夜班，那天顶多二十分钟", "available_time", 2, 20),
    ("明天会议临时挪走了，可以正常练了", "available_time", 1, None),
    ("明天下午的课没了，腾出来半个小时", "available_time", 1, 30),
    ("今天陪家里人去郊游，没去训练", "workout_skip", 0, None),
    ("下午那趟健身没去成", "workout_skip", 0, None),
    ("忙了一整天，真没心思训练", "workout_intention", 0, None),
    ("今天就想瘫着，健身什么的算了吧", "workout_intention", 0, None),
    ("今天本来没动力，结果练完感觉很好", "workout_completion", 0, None),
    ("跟搭子练完特别舒服", "recovery_feedback", 0, None),
    ("状态一般，就跟你念叨一下，不用调整", "free_note", 0, None),
    ("我这周刚考完试，心情不错", "emotional_state", 0, None),
    ("周三要接孩子，训练最多25分钟", "available_time", 2, 25),
    ("周日上午得出去，只有晚上有时间", "schedule_constraint", 6, "晚上"),
    ("明天实验排满了，没有空", "available_time", 1, 0),
    ("昨天没睡够，后天只有一刻钟练习", "available_time", 2, 15),
    ("明天得跑两个校区，完全没时间", "available_time", 1, 0),
    ("今天很累，不过明天照常训练", "available_time", 1, None),
    ("到今天晚上只剩35分钟了", "available_time", 0, 35),
    ("这几天连轴转，我累坏了", "subjective_fatigue", 0, None),
]
if __name__ == "__main__":
    baseline = json.loads(
        (ROOT.parent / "v3/model_selection/cases.json").read_text("utf8")
    )
    assert not {x["text"] for x in baseline} & {q[0] for q in queries}
    day = date(2026, 7, 6)
    rows = []
    for text, topic, offset, value in queries:
        got = signals(text, day)
        hit = any(
            TYPES.get(e["topic"], e["topic"]) == topic
            and e["date"] == str(day + timedelta(days=offset))
            and e["fields"].get("minutes", e["fields"].get("window")) == value
            for e in got
        )
        rows.append(dict(text=text, target=[topic, offset, value], events=got, hit=hit))
    print(sum(x["hit"] for x in rows), len(rows))
    (ROOT / "results/unseen.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=1), "utf8"
    )
