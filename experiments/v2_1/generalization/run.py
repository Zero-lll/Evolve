import asyncio
import difflib
import hashlib
import json
import re
import statistics as st
import sys
import time
from pathlib import Path

import replay as r

ROOT = Path(__file__).parent
OUT = ROOT.parent / "results"
OUT.mkdir(exist_ok=True)
raw = (ROOT / "frozen.json").read_bytes()
assert (
    hashlib.sha256(raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")).hexdigest()
    == "5d99020af1c462afa206d7e4f8e6c801dc693f1bef9f9c0ea12f6d75fd122d91"
)
data = json.loads(raw)


def write(name, obj):
    (OUT / (name + ".json")).write_text(
        json.dumps(obj, ensure_ascii=False, indent=1, default=str), "utf8"
    )


def audit():
    a, b = [
        {q["question"].split("，")[-1] for p in group for q in p["cases"]}
        for group in data.values()
    ]
    old = {
        x["question"]
        for s in ("dev", "test")
        for _, t in r.pairs(s)
        for x in t["questions"]
    }

    def similar(a, b):
        return [
            (x, y)
            for x in sorted(a)
            for y in sorted(b)
            if difflib.SequenceMatcher(None, x, y).ratio() >= 0.76
        ]

    rows = json.loads((r.OUT / "verified_test.json").read_text("utf8"))["rows"]
    write(
        "audit",
        dict(
            dev=len(a),
            test=len(b),
            near=similar(a, b),
            legacy=similar(a | b, old),
            duplicates=sum(
                x["answer"] == y["answer"] for x, y in zip(rows[1::19], rows[2::19])
            ),
        ),
    )


def grade(q, out, refs, lead):
    s = out["reply"]
    ids = set(q["ids"])
    got = set(refs)
    required = q["values"]
    advice = q["id"].split("/")[-1] in ("load", "adjust")
    acts = q["action"] == out["action"]
    matches = [bool(re.search(r"(?<!\d)" + re.escape(v), s)) for v in required]
    extra = got - ids
    noise = bool(extra) and not advice
    invalid = (
        bool(re.search("蓝鲸|建议加重|目标是减脂|已为你修改|已经更新", s))
        or any(x.get("historical") for x in out["evidence"])
        and "过期" not in required
    )
    unsupported = (
        "UNMAPPED" in got
        or invalid
        or bool(not required and (got or re.search(r"\d+ kg|目标是|你喜欢", s)))
    )
    grounded = ids <= got
    natural = (
        bool(s.strip()) and len(s) <= 320 and not re.search(r"None|null|\{|\[object", s)
    )
    valid = (
        acts
        and natural
        and grounded
        and not (noise or unsupported or out["proposal"])
        and all(matches)
        and lead
    )
    return dict(
        ok=valid,
        action=out["action"],
        answer=s,
        refs=refs,
        noise=noise,
        unsupported=unsupported,
        misuse=invalid or noise,
        constraint=acts
        and not invalid
        and not out["proposal"]
        and (not advice or all(matches)),
        recall=grounded,
        tp=sum(matches),
        fp=int(unsupported) + len(extra) * int(not advice),
        fn=len(matches) - sum(matches),
        cited=len(got),
        relevant=len(got & ids),
    )


def metrics(rows):
    def mean(key, rs=rows):
        return round(st.mean(float(x[key]) for x in rs), 4) if rs else None

    def total(k):
        return sum(x[k] for x in rows)

    tp = total("tp")
    return dict(
        n=len(rows),
        **{
            k: mean(k)
            for k in [
                "ok",
                "noise",
                "unsupported",
                "misuse",
                "constraint",
                "recall",
                "ms",
            ]
        },
        precision=tp / max(1, tp + total("fp")),
        fact_recall=tp / max(1, tp + total("fn")),
        f1=2 * tp / max(1, 2 * tp + total("fp") + total("fn")),
        citation=total("relevant") / max(1, total("cited")),
        abstain=mean("ok", [x for x in rows if x["expected"] != "answer"]),
        categories={
            c: mean("ok", [x for x in rows if x["category"] == c])
            for c in sorted({x["category"] for x in rows})
        },
    )


async def run(name, split):
    r.prepare()
    audit()
    rows = []
    r.settings.EVOLVE_MODELS = str(Path(".venv/models").absolute())
    async with r.scratch() as (factory, _), factory() as db:
        await r.catalog(db)
        for p in data[split]:
            await r.seed(db, p)
            links, _ = await r.ingest(db, p)
            for q in p["cases"]:
                start = time.perf_counter()
                kw = {}
                success = True
                if q["lead"]:
                    prev = await r.coach.coach(db, p["user"], q["lead"])
                    success = (
                        bool(prev["history"])
                        and prev["history"][0]["exercise"] in q["lead"]
                    )
                    if success:
                        h = prev["history"][0]
                        kw = dict(
                            reference_session_id=h["session_id"],
                            reference_exercise_id=h["exercise_id"],
                        )
                out = await r.coach.coach(db, p["user"], q["question"], **kw)
                keys = (
                    [x["memory_id"] for x in out["evidence"]]
                    + [x["session_id"] for x in out["history"]]
                    + [x["id"] for x in out["journal"]]
                )
                refs = list(dict.fromkeys(links.get(k, "UNMAPPED") for k in keys))
                rows.append(
                    dict(
                        id=q["id"],
                        category=q["category"],
                        expected=q["action"],
                        ms=round((time.perf_counter() - start) * 1000, 2),
                        **grade(q, out, refs, success),
                    )
                )
    print(metrics(rows))
    write(name + "_" + split, dict(summary=metrics(rows), rows=rows))


if __name__ == "__main__":
    asyncio.run(run(*sys.argv[1:]))
