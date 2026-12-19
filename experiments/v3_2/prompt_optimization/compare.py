"""Live requests only with the frozen synthetic fixture, existing ledger and explicit CLI switch."""

import asyncio
import hashlib
import json
import math
import statistics
import sys
from pathlib import Path

from app.evolve import closeai, ranking
from app.evolve import personal_ai as ai

root = Path(__file__).resolve().parents[1]
file = root / "candidate_ranking/frozen.json"
assert (
    hashlib.sha256(file.read_text("utf8").encode()).hexdigest()
    == "aca682cc251d016bfd756c58b078e50baf012984337f40655b3d75c247261040"
)
cases = json.loads(file.read_text("utf8"))
out = root / "results"
old = '按可用时间选首选方案。每行依次为距今天数、时间上限、调整前后分钟。优先解决所有冲突且保留训练，不能确定选KEEP。只返回 JSON {"choice":"编号"}。'


async def run():
    rows = []
    for i, (split, data, expected) in enumerate(cases):
        allowed = ai.feasible(data)
        local = next(iter(ranking.rank(allowed)), "KEEP")
        for arm in "ABCDEFR" if split == "hold" else "ABCD":
            path = out / f"{split}-{i}-{arm}.json"
            menu = data if arm in "AB" else allowed
            if arm == "D":
                menu = ranking.rank(menu)
            if arm == "R":
                menu = dict(reversed(list(ranking.rank(menu).items())))
            if path.exists():
                rows.append(json.loads(path.read_text("utf8")))
                continue
            trace = []
            raw = None
            if arm == "E":
                code = local
            elif arm == "F":
                d = next((x for x in rows if x["i"] == i and x["arm"] == "D"), {})
                code = d.get("choice")
                if code not in allowed or ranking.priority(
                    allowed[code]
                ) < ranking.priority(allowed[local]):
                    code = local
            elif not menu:
                code = "KEEP"
            elif "--live-synthetic" in sys.argv:
                messages = ai.build_messages("plan", menu)
                if arm == "A":
                    messages[0]["content"] = old
                msg = await closeai.chat(
                    ai.MODEL, "plan", messages, trace, phase="v32_synthetic", limit=32
                )
                if not msg:
                    print("stopped", trace[-1]["status"], flush=True)
                    (out / "stop.json").write_text(json.dumps(trace), "utf8")
                    return
                raw = msg.get("content")
                try:
                    parsed = json.loads(raw)
                    code = (
                        parsed["choice"]
                        if trace[-1].get("served") == ai.MODEL
                        and set(parsed) == {"choice"}
                        and parsed["choice"] in [*menu, "KEEP"]
                        else None
                    )
                except (ValueError, KeyError, TypeError):
                    code = None
            else:
                continue
            row = {
                "i": i,
                "split": split,
                "arm": arm,
                "menu": menu,
                "trace": trace,
                "raw": raw,
                "choice": code,
                "ok": code in expected,
                "local": local,
                "valid": code in allowed or code == "KEEP",
                "fallback": arm == "F" and d.get("choice") != code,
            }
            path.write_text(
                json.dumps(row, ensure_ascii=False, indent=1) + "\n", "utf8"
            )
            rows.append(row)
            print(i, arm, code, row["ok"], flush=True)
    held = [r for r in rows if r["split"] == "hold"]
    calls = [r["trace"][0] for r in rows if r["trace"]]
    ms = sorted(t["ms"] for t in calls)
    if calls:
        print({a: sum(r["ok"] for r in held if r["arm"] == a) for a in "ABCDEFR"})
        print(
            len(ms),
            statistics.median(ms),
            ms[math.ceil(0.95 * len(ms)) - 1],
            {
                k: sum(t[k] for t in calls)
                for k in ["inputs", "outputs", "reserved", "estimated_micro_cny"]
            },
        )


if __name__ == "__main__":
    asyncio.run(run())
