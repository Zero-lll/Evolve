"""Audit action, values and answer separately. Never mutate baseline reports."""

import json
import re
import unicodedata
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).parents[1]


def norm(text):
    s = unicodedata.normalize("NFKC", text).lower()
    s = re.sub(
        r"(\d+)\s*年\s*(\d+)月(\d+)日",
        lambda m: date(*map(int, m.groups())).isoformat(),
        s,
    )
    s = re.sub(
        r"(\d+(?:\.\d+)?)\s*(公斤|千克|kg|克|g)(?![a-z])",
        lambda m: (
            format(
                (Decimal(m[1]) / (1000 if m[2] in ("克", "g") else 1)).normalize(), "f"
            )
            + "kg"
        ),
        s,
    )
    return re.sub(r"\s+", "", s)


def contains(text, target):
    text, target = norm(text), norm(target)
    if not target:
        return False
    pattern = re.escape(target)
    if target[0].isdigit():
        pattern = r"(?<![\d.-])" + pattern
    if target[-1].isdigit():
        pattern += r"(?![\d.])"
    return any(
        not re.search("不是|并非|没有|未达到", text[max(0, m.start() - 3) : m.start()])
        for m in re.finditer(pattern, text)
    )


def read(p):
    return json.loads((ROOT.parent / p).read_text("utf8"))


def run():
    assert (
        contains("65.0公斤", "65 kg")
        and contains("65000克", "65kg")
        and not contains("165公斤", "65kg")
        and not contains("不是65公斤", "65kg")
    )
    assert contains("2026年5月7日", "2026-05-07")
    cases = {
        q["id"]: q
        for u in read("v2_1/generalization/frozen.json")["test"]
        for q in u["cases"]
    }
    rows = []
    for x in read("v3/results/legacy21_test.json")["rows"]:
        q = cases[x["id"]]
        rows.append(
            dict(
                id=x["id"],
                action=x["action"] == q["action"],
                values=all(contains(x["answer"], v) for v in q["values"])
                if q["values"]
                else None,
                answer=bool(x["answer"].strip()),
                baseline=x["ok"],
            )
        )
    frozen = {
        (q["uid"], q["seq"]): q
        for q in read("v3/longitudinal_evaluation/frozen.json")
        if q["split"] == "test"
    }
    audit = []
    for x in read("v3/results/P5_test.json")["rows"]:
        q = frozen[x["uid"], x["seq"]]
        horizon = {q["offset"]}
        if "今天" in q["text"] and "明天" in q["text"]:
            horizon = {0, 1}
        audit.append(
            dict(
                uid=x["uid"],
                seq=x["seq"],
                coverage=sorted(horizon),
                unobserved=sorted(horizon - {x["offset"]}),
                target=q["offset"] == x["offset"],
                action=q["action"] == x["action"]
                or q["action"] == "rest"
                and x["action"] == "move",
                reason_has_limit=contains(x["why"], str(q["cap"]) + "分钟")
                if q["cap"]
                else None,
            )
        )
    print(
        len(rows),
        sum(x["action"] for x in rows),
        sum(bool(x["values"]) for x in rows),
        sum(x["values"] != None for x in rows),
        len(audit),
        sum(bool(x["unobserved"]) for x in audit),
    )
    (ROOT / "results/audit.json").write_text(
        json.dumps(dict(legacy=rows, v3=audit), indent=1), "utf8"
    )


if __name__ == "__main__":
    run()
