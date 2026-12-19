import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.evolve.learning import estimate

start = datetime(2026, 1, 1, tzinfo=timezone.utc)


def stream(i):
    rng = random.Random(164 + i)
    rows = []
    for day in range(28):
        actual = (i % 2) ^ (i % 3 != 0 and day >= 16)
        target = ["上午", "晚上"][actual]
        reported = ["上午", "晚上"][actual ^ (rng.random() < 0.12)]
        rows.append((start + timedelta(days=day), str(day), reported, target))
    return rows


if __name__ == "__main__":
    data = {}
    for method in ["frequency", "window", "bayes", "decay"]:
        n = ok = answers = 0
        for i in range(60):
            events = stream(i)
            for j in range(4, len(events)):
                rows = [x[:3] for x in events[:j]]
                pred = estimate(rows, rows[-1][0], method)
                n += 1
                answers += int(bool(pred))
                ok += (pred or {}).get("choice") == events[j][-1]
        data[method] = dict(
            n=n,
            hits=ok,
            calls=answers,
            precision=ok / answers,
            recall=ok / n,
            f1=2 * ok / (n + answers),
        )
    print(data)
    (Path(__file__).parents[1] / "results/methods.json").write_text(
        json.dumps(data, indent=2)
    )
