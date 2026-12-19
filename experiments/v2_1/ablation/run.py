"""Same deterministic policy backbone, event-time evaluation, cluster resampling."""

import json
import random
import statistics as st
from pathlib import Path

from app.evolve.learning import estimate
from v2_1.behavior_learning.compare import stream

OUT = Path(__file__).parents[1] / "results"


def predict(level, events, logs, now):
    available = [x for x in events if x[0] <= now]
    scope = available if level >= 2 else available[-2:] if level else []
    memory = {k: (v, i) for i, (_, k, v) in enumerate(scope)}
    goal = memory.get("goal", (None, None))[0]
    explicit = memory.get("choice", (None, None))[0] if level >= 3 else None
    behavior = (
        estimate(
            logs,
            now,
            "frequency" if level == 4 else "decay" if level == 5 else "window",
        )
        if level >= 4
        else None
    )
    choice = explicit or (behavior or {}).get("choice")
    return dict(
        goal=goal,
        choice=choice,
        proof=["choice"] if explicit else behavior["support"] if behavior else [],
        inferred=bool(behavior and not explicit),
    )


def run():
    rows = []
    for i in range(100, 160):
        history = stream(i)
        origin = history[0][0]
        old, new = ("力量", "耐力") if i % 2 else ("减脂", "增肌")
        log = [(origin, "goal", old), (history[12][0], "goal", new)]
        override = "晚上" if i % 2 else "上午"
        if i % 4 == 0:
            log.append((history[19][0], "choice", override))
        log.extend(
            (x[0], "meal", "晚上吃苹果") for x in history if i % 2 or int(x[1]) % 3 == 0
        )
        log.sort()
        for j in range(1, 28):
            prefix = [x[:3] for x in history[:j]]
            now = prefix[-1][0]
            corrected = i % 4 == 0 and j >= 20
            truth = override if corrected else history[j][3] if j >= 4 else None
            goal = new if j >= 13 else old
            for arm in range(7):
                pred = predict(arm, log, prefix, now)
                clean = predict(arm, [x for x in log if x[1] != "meal"], prefix, now)
                rows.append(
                    dict(
                        user=i,
                        t=j,
                        arm=arm,
                        truth=truth,
                        corrected=corrected,
                        goal_ok=pred["goal"] == goal,
                        fits=pred["choice"] == truth,
                        ok=pred["choice"] == truth and pred["goal"] == goal,
                        noise=clean != pred,
                        **pred,
                    )
                )
    stats = []
    by_user = []
    for arm in range(7):
        group = [x for x in rows if x["arm"] == arm]
        u = {i: [x for x in group if x["user"] == i] for i in range(100, 160)}
        by_user.append([st.mean(x["ok"] for x in v) for v in u.values()])
        delay = [
            next((x["t"] - 16 for x in v if x["t"] >= 16 and x["fits"]), 12)
            for i, v in u.items()
            if i % 3 and i % 4
        ]
        answers = [x for x in group if x["choice"]]
        hits = sum(x["fits"] for x in answers if x["inferred"])
        count = sum(x["inferred"] for x in group)
        total = sum(bool(x["truth"] and not x["corrected"]) for x in group)
        stats.append(
            dict(
                arm=arm,
                n=len(group),
                ok=st.mean(by_user[-1]),
                goal=st.mean(x["goal_ok"] for x in group),
                fits=st.mean(x["fits"] for x in group),
                noise=st.mean(x["noise"] for x in group),
                recovery=st.mean(x["fits"] for x in group if x["corrected"]),
                trace=st.mean(bool(x["proof"]) for x in answers) if answers else None,
                p=hits / count if count else None,
                r=hits / total,
                f1=2 * hits / (count + total),
                wrong=(count - hits) / len(group),
                delay=st.mean(delay) if arm >= 4 else None,
            )
        )
    rng = random.Random(12)
    for k in [2, 3, 4, 5]:
        diff = [x - y for x, y in zip(by_user[6], by_user[k])]
        boot = sorted(st.mean(rng.choices(diff, k=60)) for _ in range(2000))
        stats[k].update(
            gain6=st.mean(diff),
            ci=[boot[49], boot[1949]],
            relative=st.mean(diff) / stats[k]["ok"] if stats[k]["ok"] else None,
        )
    (OUT / "ablation.json").write_text(json.dumps(stats, indent=2))
    (OUT / "trajectory.json").write_text(
        json.dumps(
            [x for x in rows if x["user"] == 101 and x["arm"] >= 4],
            indent=1,
            ensure_ascii=False,
        ),
        "utf8",
    )
    print([(s["arm"], round(s["ok"], 3), s["delay"]) for s in stats])


if __name__ == "__main__":
    run()
