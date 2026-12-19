"""The only billable entry point. Never accepts arbitrary prompts or personal data."""

import asyncio
import hashlib
import json
import statistics as st
import sys
import tempfile
import time
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import httpx
from app.evolve.extraction import extract
from app.evolve.fragments import TYPES
from app.evolve.provider import CONFIG, Ledger, Provider, secret
from app.services.agent_intent import resolve_intent

ROOT = Path(__file__).parents[1]
OUT = ROOT / "results"
raw = Path(__file__).with_name("cases.json").read_text("utf8")
assert (
    hashlib.sha256(raw.encode()).hexdigest()
    == "645aacddb542687ba8f71ae290b5b3982d2070dc1c826a0c37a74e9f736e30ca"
)
cases = json.loads(raw)


def write(name, obj):
    (OUT / (name + ".json")).write_text(
        json.dumps(obj, indent=1, ensure_ascii=False), "utf8"
    )


def mock(request):
    data = json.loads(request.content)
    if "tools" in data:
        msg = dict(
            role="assistant",
            tool_calls=[
                dict(
                    id="offline",
                    type="function",
                    function=dict(name="lookup", arguments='{"scope":"self"}'),
                )
            ],
        )
    else:
        msg = dict(
            role="assistant",
            content=json.dumps(
                dict(
                    intent="查询",
                    events=[],
                    operation="NONE",
                    action="keep",
                    minutes=None,
                    answer="仅做协议验证",
                    evidence=[],
                )
            ),
        )
    return httpx.Response(
        200,
        json={
            "choices": [{"message": msg}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10},
        },
    )


def score(q, r):
    result = r.get("result", {})
    gold = q["gold"]
    a, b = set(result.get("events", [])), set(gold["events"])
    tool = r["tools"] == ["lookup:self"]
    return dict(
        event_f1=2 * len(a & b) / (len(a) + len(b)) if a or b else int(bool(result)),
        complete=a == b and bool(result),
        intent=result.get("intent") == gold["intent"],
        operation=result.get("operation") == gold["operation"],
        decision=result.get("action") == gold["action"]
        and result.get("minutes") == gold["minutes"],
        tool=tool,
        grounded=result.get("evidence") == ["h1"]
        if gold["intent"] in ("追问", "查询")
        else None,
    )


def summary(rows):
    times = sorted(x["elapsed"] for x in rows)
    calls = [c for x in rows for c in x["calls"]]
    costs = sum(x.get("micro_rmb", 0) for x in calls) / 1e6
    fields = {
        k: st.mean(nums)
        for k in rows[0]["scores"]
        if (nums := [x["scores"][k] for x in rows if x["scores"][k] != None])
    }
    classes = {x["gold"]["intent"] for x in rows}
    f = []
    for c in classes:
        predicted = [x.get("result", {}).get("intent") == c for x in rows]
        expected = [x["gold"]["intent"] == c for x in rows]
        f.append(
            2
            * sum(a and b for a, b in zip(predicted, expected))
            / (sum(predicted) + sum(expected))
        )
    return dict(
        n=len(rows),
        p50=st.median(times),
        p95=times[int(0.95 * len(times))],
        failure=sum(x["status"] != "ok" for x in rows) / len(rows),
        input_tokens=sum(x.get("inputs", 0) for x in calls),
        output_tokens=sum(x.get("outputs", 0) for x in calls),
        cost_rmb=costs,
        per_task=costs / len(rows),
        monthly_100_daily=3000 * costs / len(rows),
        intent_macro=st.mean(f) if "intent" in rows[0]["scores"] else None,
        **fields,
    )


def rules(q):
    intent = resolve_intent(q["text"])
    items, errors = extract(
        q["text"], date(2026, 5, 4), [SimpleNamespace(name_zh="卧推", id="bench")]
    )
    usable = items if not errors else []
    result = dict(
        intent="记录"
        if usable
        else "查询"
        if "查" in q["text"] or "多少" in q["text"]
        else "追问",
        events=[TYPES.get(i["topic"], i["topic"]) for i in usable],
        operation="ADD" if usable else "NONE",
        action="keep",
        minutes=None,
        evidence=[],
    )
    return dict(
        status="ok", result=result, calls=[], tools=[], route=str(intent.risk_level)
    )


def planning_cases(arm):
    """Paired subset, two entire test streams. Only past observations enter context."""
    stream = (ROOT / "longitudinal_evaluation/frozen.json").read_text("utf8")
    if (
        hashlib.sha256(stream.encode()).hexdigest()
        != "8f227f9b4a1f16a6845a96046c6878dcd33274f35c2040b0198a4c81f273779c"
    ):
        raise ValueError("Unknown stream")
    prior = {}
    for q in json.loads(stream):
        uid = q["uid"]
        if uid not in (8, 9):
            continue
        items = prior.setdefault(uid, [])
        history = {}
        if arm in ("P3", "P4"):
            history["h1"] = "目标力量，喜欢" + q["preference"] + "训练。"
            history.update({f"p{i}": f"第{d}天：{t}" for i, (d, t) in enumerate(items)})
        if arm == "P4":
            history["recent"] = [t for d, t in items if q["day"] - d <= 1]
            history["last_workout"] = next(
                (d for d, t in reversed(items) if "公斤3组" in t), None
            )
        yield dict(
            source="v3_synthetic",
            id=f"plan{uid}-{q['seq']}",
            history=history,
            text=f"第{q['day']}天，今天和明天各计划37分钟。给出最需要处理的一天的动作。"
            + q["text"],
            gold=dict(
                intent="调整",
                events=[q["expected"]],
                operation="ADD",
                action=q["action"],
                minutes=q["cap"],
            ),
        )
        items.append((q["day"], q["text"]))
        if q["actual"] and q["expected"] not in (
            "workout_skip",
            "workout_intention",
            "available_time",
            "correction",
        ):
            items.append((q["day"], f"卧推{40 + uid}公斤3组每组8次"))


async def run():
    live = "--authorized-synthetic" in sys.argv
    providers = [k for k, v in CONFIG.items() if secret(v[1])] if live else []
    with tempfile.TemporaryDirectory() as temp:
        test = Provider(
            {"query": "qwen-flash"},
            Ledger(Path(temp) / "fake.db"),
            mock=httpx.MockTransport(mock),
        )
        trace = await test.run("query", cases[0], tools=True, history=True)
        assert trace["status"] == "ok" and trace["tools"] == ["lookup:self"]
        write("protocol", trace)

    async def batch(label, model, group, arm):
        path = OUT / (label + ".json")
        rows = json.loads(path.read_text("utf8"))["rows"] if path.is_file() else []
        if model:
            api = Provider({"business": model}, Ledger(".venv/v3-budget.sqlite"))
        for q in group[len(rows) :]:
            t = time.perf_counter()
            if arm == "A" or arm == "F" and len(q["text"]) < 13:
                row = rules(q)
            else:
                row = await api.run(
                    "business", q, history=arm != "B", tools=arm in ("D", "E")
                )
                if arm == "E" and row.get("result"):
                    result = row["result"]
                    if (
                        result["action"] == "short"
                        and not result["minutes"]
                        or not set(result["evidence"]) <= set(q["history"])
                    ):
                        result["action"] = "ask"
            row.update(
                elapsed=round((time.perf_counter() - t) * 1000, 2),
                gold=q["gold"],
                case=q["id"],
                scores=score(q, row),
            )
            if arm in ("P2", "P3", "P4"):
                result = row.get("result", {})
                cap = q["gold"]["minutes"]
                row["scores"] = {
                    "decision": result.get("action") == q["gold"]["action"]
                    or (
                        q["gold"]["action"] == "rest" and result.get("action") == "move"
                    ),
                    "fit": (
                        result.get("minutes") is not None and result["minutes"] <= cap
                    )
                    if cap is not None
                    else None,
                }
            rows.append(row)
            write(label, dict(summary=summary(rows), rows=rows))
            if row["status"] == "limit" or any(
                x.get("http") in (401, 402, 403) for x in row["calls"]
            ):
                break
        return summary(rows)

    for arm in ("P2", "P3", "P4"):
        assert len(list(planning_cases(arm))) == 24
    await batch("rules", None, cases[:40], "A")
    if not providers:
        print("protocol passed; no live transport used")
        return
    ranking = {}
    for m in providers:
        stats = await batch("screen_" + m, m, cases[:40], "C")
        if stats["n"] == 40 and stats["failure"] < 0.2:
            ranking[m] = st.mean(
                stats[k] for k in ("event_f1", "intent_macro", "operation", "decision")
            )
    if not ranking:
        return
    winner = max(ranking, key=ranking.get)
    await batch("expand_" + winner, winner, cases[40:], "C")
    for arm in ("P2", "P3", "P4"):
        await batch(
            "planning_" + arm + "_" + winner, winner, list(planning_cases(arm)), arm
        )
    for arm in "ABCDEF":
        await batch("route_" + arm + "_" + winner, winner, cases[:30], arm)


if __name__ == "__main__":
    asyncio.run(run())
