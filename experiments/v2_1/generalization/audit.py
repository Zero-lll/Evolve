"""Secondary audit. Never change frozen task labels or serving policy."""

import json
import re

import numpy as np
from app.evolve.inference import _encode
from v2_1.generalization.run import OUT, data, r, write


def semantic():
    old = sorted(
        {
            x["question"]
            for s in ("dev", "test")
            for _, t in r.pairs(s)
            for x in t["questions"]
        }
    )
    a, b = [
        sorted({q["question"].split("，")[-1] for p in group for q in p["cases"]})
        for group in data.values()
    ]

    def vec(rows):
        return np.array([_encode(".venv/models", x) for x in rows])

    mat = vec(b) @ vec(a + old).T
    write(
        "semantic",
        dict(
            maximum=float(mat.max()),
            flags=[
                (b[i], (a + old)[j], float(mat[i, j]))
                for i, j in zip(*np.where(mat >= 0.9))
            ],
        ),
    )


def legacy():
    gold = {q["id"]: q for _, t in r.pairs("test") for q in t["questions"]}
    results = {}
    for tag, path in [
        ("original", r.OUT / "verified_test.json"),
        ("current", OUT / "legacy_test.json"),
    ]:
        rows = json.loads(path.read_text("utf8"))["rows"]
        fails = []
        for row in rows:
            q = gold[row["id"]]
            s = row["answer"]
            task = q["skill"]
            val = q["answer"]
            ok = row["correct"]
            if task == "pattern":
                ok = ok and f"平均每周 {val:g} 次" in s
            elif task == "adherence":
                ok = ok and f"完成率 {val:g}%" in s
            elif task == "history" and val is not None:
                ok = ok and f"最高 {val:g} kg" in s
            elif task == "decision":
                ok = ok and not re.search("建议加重", s)
            elif val is None:
                ok = ok and not row["evidence"]
            else:
                ok = ok and set(row["evidence"]) == set(q["evidence"])
            if not ok:
                fails.append(q["id"])
        results[tag] = dict(
            n=len(rows),
            old=sum(x["correct"] for x in rows),
            targeted=len(rows) - len(fails),
            failures=fails,
            duplicate=sum(
                x["answer"] == y["answer"] for x, y in zip(rows[1::19], rows[2::19])
            ),
        )
    write("legacy_audit", results)


if __name__ == "__main__":
    semantic()
    if (OUT / "legacy_test.json").exists():
        legacy()
