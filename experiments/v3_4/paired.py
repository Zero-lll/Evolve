"""Frozen, paired requests. No personal data. One attempt per cell."""

import asyncio
import json
import os
import sys
from pathlib import Path

from app.evolve import closeai, comparison
from app.evolve.agent31 import MODEL
from local import cases

root = Path(__file__).parent / "paired"
root.mkdir(exist_ok=True)
original = '每题独立。先满足明确上限，疲劳时优先精简，否则尽量保留所有组数并少改日期。只输出 JSON {"choice":"编号"}。'


def messages(q, arm):
    a, b, c = q["before"]
    plans = {
        "S": ("互换今天和四天后", [c, b, a]),
        "R": ("三天轮换", [b, c, a]),
        "T": ("今天减组", [c, b, c]),
        "Q": ("追问", None),
        "K": ("保持", None),
    }
    menu = {}
    for i, k in enumerate(q["order"]):
        desc, after = plans[k]
        menu[str(i + 1)] = [
            desc,
            comparison.effects(q["before"], after) if arm == "B" and after else after,
        ]
    return [
        {"role": "system", "content": original if arm == "A" else comparison.RULES},
        {
            "role": "user",
            "content": json.dumps(
                {
                    "反馈": q["text"],
                    "今天、后天、四天后原分钟": q["before"],
                    "选项": menu,
                },
                ensure_ascii=False,
            ),
        },
    ]


async def cell(i, q, arm):
    path = root / f"{i:02d}-{arm}.json"
    if path.exists() or "--live-synthetic" not in sys.argv:
        return
    with path.open("x", encoding="utf8") as f:
        f.write('{"status":"pending"}')
    trace = []
    msg = await closeai.chat(
        MODEL, "paired", messages(q, arm), trace, phase="v34_synthetic", limit=40
    )
    t = trace[-1]
    result = {k: v for k, v in t.items() if k != "id"}
    result.update(index=i, arm=arm, prediction=None)
    if msg and t.get("served") == MODEL:
        try:
            d = json.loads(msg["content"])
            if set(d) == {"choice"} and d["choice"] in {"1", "2", "3", "4", "5"}:
                result["prediction"] = q["order"][int(d["choice"]) - 1]
        except (ValueError, KeyError, TypeError):
            pass
    path.write_text(json.dumps(result, indent=2) + "\n", "utf8")
    print(i, arm, t["status"], flush=True)


async def main():
    for start in range(0, len(cases), 3):

        async def pair(i):
            for arm in "AB" if i % 2 else "BA":
                await cell(i, cases[i], arm)

        await asyncio.gather(
            *(pair(i) for i in range(start, min(start + 3, len(cases))))
        )
    for arm in "AB":
        rows = [
            json.loads(p.read_text("utf8")) for p in sorted(root.glob(f"*-{arm}.json"))
        ]
        print(
            arm,
            len(rows),
            sum(r.get("reserved", 0) for r in rows),
            [
                (r.get("index"), r.get("prediction"))
                for r in rows
                if r.get("prediction") != cases[r.get("index", 0)]["gold"]
            ],
        )


if __name__ == "__main__":
    if "--live-synthetic" in sys.argv:
        os.environ["EVOLVE_V34_SYNTHETIC_DAY"] = "2026-12-19"
    asyncio.run(main())
