"""Synthetic inputs only. Target letters refer to actions, not presentation order."""

import hashlib
import json
import random
from pathlib import Path

groups = {
    "S": [
        "今天插了场会，就剩下N分钟，哪天做哪套都行。",
        "训练时间压到N分钟了，今天先做短课，整周的量别掉。",
        "午休能分给训练的只有N分钟，原来的长课能挪就挪。",
        "不是让你删动作，今天只能匀出N分钟。",
        "今天能练的时间不超过N分钟，另外两天照常有空。",
        "今天赶车，最多N分钟，尽可能不砍组。",
    ],
    "R": [
        "今天只有M分钟，后天就N分钟，看看怎么倒一下。",
        "后天顶多N分钟，今天倒是有M分钟，这周的组数尽量留全。",
        "今天和后天分别只剩M、N分钟，能都练到吗？",
        "今天最多M分钟，隔一天时间更紧，最多N分钟。",
        "今天从一小时缩到M分钟，后天能拿出来的只有N分钟。",
        "后天只剩N分钟；今天只能挤出M分钟，四天后不限时。",
    ],
    "T": [
        "我太累了，今天只有N分钟，少做几组就好。",
        "今天只能练N分钟，别挪日子，可以减组。",
        "今天最多N分钟，后面两节不要动。",
        "今天有N分钟，昨晚几乎没睡，想减量。",
    ],
    "Q": [
        "今天能不能留出N分钟还得等通知。",
        "要是今天只剩N分钟怎么办？我现在还没定。",
        "今天也许只能练N分钟，也许能练完，等我消息。",
        "今天是N分钟还是M分钟，暂时说不好。",
    ],
    "K": [
        "我并没说今天只有N分钟，按原来练。",
        "今天只有N分钟是我昨天的估计，现在不限时。",
        "今天路上用了N分钟，训练不用调整。",
        "取消的是今天N分钟的会议，训练时间没变。",
    ],
}
rng = random.Random(832417)
cases = []
for kind, lines in groups.items():
    for text in lines:
        a, b, c = rng.choice([(37, 25, 13), (41, 29, 17), (45, 33, 21), (33, 21, 9)])
        n = c + rng.randint(0, 3)
        m = b + rng.randint(0, 3)
        cases.append(
            {
                "text": text.replace("N", str(n)).replace("M", str(m)),
                "before": [a, b, c],
                "trim": c,
                "order": rng.sample(list("SRTQK"), 5),
                "gold": kind,
            }
        )
rng.shuffle(cases)
data = json.dumps(cases, ensure_ascii=False, indent=1) + "\n"
p = Path(__file__).with_name("held.json")
if not p.exists():
    p.write_bytes(data.encode())
assert p.read_text("utf8") == data
print(hashlib.sha256(data.encode()).hexdigest())
