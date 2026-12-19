import json
import sys
from datetime import date
from pathlib import Path

from app.evolve.fragments import signals

CASES = [
    ("今天不太想动弹", "workout_intention", 0, None),
    ("今天提不起劲去训练", "workout_intention", 0, None),
    ("今天没能去健身房", "workout_skip", 0, None),
    ("今天压根没去成健身房", "workout_skip", 0, None),
    ("今天虽然不太想练但练完很舒服", "workout_completion", 0, None),
    ("今天不想练了", "workout_intention", 0, None),
    ("明晚最多练二十分钟", "available_time", 1, 20),
    ("后天只能挤出一刻钟", "available_time", 2, 15),
    ("明天抽得出半小时", "available_time", 1, 30),
    ("明天没空，后天有空", "available_time", 2, None),
    ("明天只有25分钟", "available_time", 1, 25),
    ("昨晚睡了五小时，明天只能练30分钟", "available_time", 1, 30),
]
rows = []
for text, topic, offset, cap in CASES:
    day = date(2026, 7, 6)
    got = signals(text, day)
    hit = any(
        e["topic"] == topic
        and (date.fromisoformat(e["date"]) - day).days == offset
        and e["fields"].get("minutes") == cap
        for e in got
    )
    rows.append(dict(text=text, hit=hit, observed=got))
print(sum(x["hit"] for x in rows), [x["text"] for x in rows if not x["hit"]])
(
    Path(__file__).parents[1] / "results" / ("errors_" + sys.argv[1] + ".json")
).write_text(json.dumps(rows, ensure_ascii=False, indent=1), "utf8")
