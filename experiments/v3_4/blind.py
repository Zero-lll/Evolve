"""Second holdout. Freeze before calling either model arm."""

import hashlib
import json
import random
from pathlib import Path

lines = {
    "S": [
        "今天能用的只有N分钟，能否和轻松一点的那天对调？",
        "只有N分钟给今天这次，动作别删。",
        "今天需要接孩子，最多练N分钟，长课可以晚些做。",
        "我今天有N分钟，还是希望练完本周的量。",
        "今天只有N分钟，宁愿换天也不想少练。",
        "我今天只剩N分钟，其他日子都可以挪动。",
        "手头一堆事，今天顶多N分钟，周计划总量尽量照旧。",
    ],
    "R": [
        "今天只有M分钟，后天也忙，只能练N分钟。",
        "后天能练N分钟，今天有M分钟，哪个动作都不想丢。",
        "今天和后天分别最多M分钟、N分钟，帮我保留三节课。",
        "今天先留M分钟，后天只剩N分钟，剩下那天时间足。",
        "今天最多M分钟，后天最多N分钟，不想少做。",
        "后天只有N分钟；今天剩M分钟。可以重新分配。",
        "今天只能训练M分钟，隔一天最多N分钟，尽量不减。",
    ],
    "T": [
        "今天只有N分钟，人很疲惫，我就想做少一点。",
        "今天只有N分钟，不能换天，请精简。",
        "不考虑延期或互换，今天最多N分钟，做得下多少做多少。",
        "今天只能抽出N分钟，别动其他两天，今天减组。",
        "今早没睡好，今天有N分钟，想少做几组。",
    ],
    "Q": [
        "今天最多N分钟还是M分钟要等领导回复。",
        "今天说不准能不能有N分钟，晚点才知道。",
        "如果今天只能腾出N分钟，要怎么排？还没确定。",
        "今天也许有N分钟，也许根本没空。",
        "目前还不清楚，今天可能只能抽出N分钟。",
    ],
    "K": [
        "今天只有N分钟是说午饭，训练正常。",
        "今天有N分钟是之前的说法，现在时间限制取消。",
        "今天没说要改计划，N分钟是热身用的。",
        "今天开会用了N分钟，锻炼照旧。",
    ],
}
rng = random.Random(863217)
rows = []
for k, group in lines.items():
    for t in group:
        c = rng.choice([9, 13, 17, 21])
        b = c + rng.choice([8, 12, 16])
        a = b + rng.choice([8, 12, 16])
        text = t.replace("N", str(c + rng.randrange(4))).replace(
            "M", str(b + rng.randrange(4))
        )
        rows.append(
            {
                "text": text,
                "before": [a, b, c],
                "trim": c,
                "order": rng.sample(list("SRTQK"), 5),
                "gold": k,
            }
        )
rng.shuffle(rows)
p = Path(__file__).with_name("blind.json")
data = json.dumps(rows, ensure_ascii=False, indent=1) + "\n"
if not p.exists():
    p.write_bytes(data.encode())
assert p.read_text("utf8") == data
print(hashlib.sha256(data.encode()).hexdigest())
