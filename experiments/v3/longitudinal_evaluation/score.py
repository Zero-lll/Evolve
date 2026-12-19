"""Independent semantic audit of recorded decisions, never changes primary results."""

import json
import re
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

root = Path(__file__).parents[1]


def minutes(value):
    s = str(value).strip().lower().replace("半小时", "0.5h")
    n, unit = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(小时|分钟|h|min)?", s).groups()
    return Decimal(n) * (60 if unit in ("小时", "h") else 1)


def day(s, base):
    offsets = {"今天": 0, "明天": 1, "后天": 2}
    if s in offsets:
        return base + timedelta(days=offsets[s])
    y, m, d = map(
        int, re.fullmatch(r"(\d{4})[-年](\d{1,2})[-月](\d{1,2})日?", s).groups()
    )
    return date(y, m, d)


def acceptable(expected, got):
    aliases = {
        "休息": "rest",
        "跳过": "rest",
        "延期": "move",
        "保留": "keep",
        "精简": "short",
        "追问": "ask",
    }
    return aliases.get(got, got) in (
        {"rest", "move"} if expected == "rest" else {expected}
    )


def audit():
    assert minutes("半小时") == minutes("30分钟") == minutes("0.5h")
    assert (
        day("明天", date(2026, 5, 6))
        == day("2026年5月7日", None)
        == day("2026-05-07", None)
    )
    assert acceptable("rest", "延期") and not acceptable("keep", "跳过")
    gold = {
        (x["uid"], x["seq"]): x
        for x in json.loads(Path(__file__).with_name("frozen.json").read_text("utf8"))
        if x["split"] == "test"
    }
    out = root / "results"
    data = json.loads((out / "P5_test.json").read_text("utf8"))["rows"]
    assert len(gold) == len(data) == len({(x["uid"], x["seq"]) for x in data})
    scores = []
    for x in data:
        q = gold[x["uid"], x["seq"]]
        target = x["offset"] == q["offset"]
        action = acceptable(q["action"], x["action"])
        fit = q["cap"] is None or minutes(x["minutes"]) <= minutes(q["cap"])
        scores.append(
            dict(
                uid=x["uid"],
                seq=x["seq"],
                target=target,
                action=action,
                fact=q["expected"] in x["types"],
                explanation=x["quality"] and x["valid_evidence"],
                plan=fit
                and target
                and action
                and not x["unstable"]
                and not x["unapproved"],
            )
        )
    summary = {
        k: sum(x[k] for x in scores)
        for k in ("target", "action", "fact", "explanation", "plan")
    }
    print(summary)
    (out / "semantic.json").write_text(
        json.dumps(dict(summary=summary, rows=scores), indent=1), "utf8"
    )


if __name__ == "__main__":
    audit()
