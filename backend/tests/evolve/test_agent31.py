import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from app.evolve import agent31, closeai

from .helpers import ROOT, capture, preview
from .test_v3 import configure, request, week

ENV = {
    "EVOLVE_LLM_BUDGET_CNY": "10",
    "EVOLVE_LLM_DAILY_BUDGET_CNY": "3",
    "EVOLVE_CLOSEAI_API_KEY": "test",
}
PRICE = {"input": 1, "output": 4, "cache": 0.1, "scale": 1}


def test_reserve(tmp_path):
    path = tmp_path / "ledger"
    ledger = closeai.Budget(path, ENV)

    def pay(i):
        return ledger.hold("mock", 100000, "probe", "x")

    with ThreadPoolExecutor(4) as pool:
        assert sum(bool(k) for k in pool.map(pay, range(9))) == 5
    ledger = closeai.Budget(path, ENV)
    assert not pay(1)
    assert ledger.hold("mock", 2500000, "integration", "x")
    assert not ledger.hold("mock", 1, "integration", "x")
    assert closeai.fee(PRICE, 100, 10, 50) == 95


@pytest.mark.parametrize(
    "failure", ["timeout", "network", "json", "scope", "quota", "valid"]
)
async def test_transport(failure, tmp_path, monkeypatch):
    ledger = closeai.Budget(tmp_path / "t", ENV)
    monkeypatch.setattr(closeai, "settings_for", lambda m: (ENV, PRICE, ledger))
    calls = []

    def fake(req):
        if failure == "timeout":
            raise httpx.ReadTimeout("test")
        if failure == "network":
            raise httpx.ConnectError("test")
        if failure == "quota":
            return httpx.Response(402)
        if "tools" in json.loads(req.content):
            msg = {
                "tool_calls": [
                    {
                        "type": "function",
                        "id": "f",
                        "function": {
                            "name": "read_self",
                            "arguments": json.dumps(
                                {
                                    "scope": "other" if failure == "scope" else "self",
                                    "focus": "schedule",
                                }
                            ),
                        },
                    }
                ]
            }
        else:
            msg = {
                "content": "bad"
                if failure == "json"
                else json.dumps(
                    {
                        "answer": "先休息吗？",
                        "events": [],
                        "choice": None,
                        "intent": "追问",
                        "offset": None,
                        "minutes": None,
                        "evidence": [],
                    }
                )
            }
        return httpx.Response(
            200,
            json={
                "usage": {"prompt_tokens": 50, "completion_tokens": 12},
                "choices": [{"message": msg}],
            },
        )

    async def read(focus):
        calls.append(focus)
        return {"options": {}}

    trace = []
    result = await agent31.run_turn(
        "coach",
        "今天不想练",
        read,
        trace,
        phase="probe",
        transport=httpx.MockTransport(fake),
    )
    assert bool(result) == (failure == "valid")
    assert len(calls) == int(failure in ("json", "valid"))
    assert len(trace) <= 2 and trace[0]["mode"] == "mock"
    assert not agent31.enabled("regular")


@pytest.mark.parametrize(
    "text,topics",
    [
        (
            "今天真的一点都不想动，最近实验太烦了。",
            {"workout_intention", "emotional_state"},
        ),
        ("今天没练胸，明天应该有时间。", {"workout_skip", "available_time"}),
        (
            "今天太开心了，卧推又比计划多做了5个。",
            {"emotional_state", "workout_performance"},
        ),
        ("最近学校实验有点忙。", {"schedule_constraint"}),
        ("明天晚上要开会，只能练半小时。", {"schedule_constraint", "available_time"}),
        ("后天也没时间了，周末比较空。", {"available_time"}),
        ("周六下午又有事，只有上午有时间。", {"schedule_constraint"}),
        (
            "今天本来不想练，结果练完特别舒服，卧推表现也很好。",
            {"workout_completion", "workout_intention", "recovery_feedback"},
        ),
        (
            "刚才说错了，明天的会取消了，我有时间正常练。",
            {"correction", "available_time"},
        ),
        ("今天心情很好，和朋友出去吃饭了。", {"emotional_state"}),
        ("我只是想跟你说一下，不用调整。", {"free_note"}),
    ],
)
async def test_spoken(client, account, text, topics):
    draft = await preview(client, text)
    assert draft["proposal_id"] and topics <= {e["topic"] for e in draft["events"]}, (
        draft
    )


async def test_candidate(client, account, db_session):
    await configure(db_session, account)
    await capture(client, "今天没练胸，明天应该有时间。")
    before = await week(client)
    cs = before["candidates"]
    move = next(x for x in cs if x["action_type"] == "POSTPONE")
    assert len(move["affected_dates"]) == 2
    bad = request(before, "candidate", candidate_id="a" * 20)
    assert (await client.post(ROOT + "/rolling", json=bad)).status_code == 409
    good = request(before, "candidate", candidate_id=move["id"])
    result = (await client.post(ROOT + "/rolling", json=good)).json()
    assert result["base"] == before["base"] and not result["week"][0]["items"]
    assert (await client.post(ROOT + "/rolling", json=good)).json()[
        "revision"
    ] == result["revision"]
    assert (
        await client.post(ROOT + "/rolling", json=request(before, "rest"))
    ).status_code == 409


def test_weekend_and_verified_hints():
    from datetime import date

    from app.evolve.fragments import signals

    base = date(2026, 5, 7)
    assert signals("周六下午又有事，只有上午有时间。", base)[0]["date"] == "2026-05-09"
    hints = {"intent": "调整", "offset": 1, "minutes": 25, "events": ["available_time"]}
    assert (
        agent31.verified_time("明天练25分钟就收工", base, hints)["date"] == "2026-05-08"
    )
    assert not agent31.verified_time("后天练25分钟就收工", base, hints)
    assert not agent31.verified_time("明天练35分钟就收工", base, hints)
    assert not agent31.verified_time("朋友明天练25分钟", base, hints)


async def test_price_and_probe_required(monkeypatch, tmp_path):
    monkeypatch.setattr(closeai, "PRIVATE", tmp_path)
    monkeypatch.setattr(
        closeai,
        "config",
        lambda: {
            **ENV,
            "EVOLVE_CLOSEAI_BASE_URL": closeai.BASE,
            "EVOLVE_LLM_PROVIDER": "closeai",
        },
    )

    async def forbidden(*args, **kwargs):
        raise AssertionError("Unexpected remote call")

    monkeypatch.setattr(httpx.AsyncClient, "post", forbidden)
    trace = []
    await closeai.chat(agent31.MODEL, "probe", [], trace, phase="probe")
    assert trace[-1]["status"] == "configuration"
    (tmp_path / "closeai-prices.json").write_text(
        json.dumps({agent31.MODEL: {**PRICE, "verified": closeai.date_key()}})
    )
    (tmp_path / "closeai-models.json").write_text(json.dumps([agent31.MODEL]))
    await closeai.chat(agent31.MODEL, "plan", [], trace, phase="integrated")
    assert trace[-1]["status"] == "probe_required" and not trace[-1]["id"]


@pytest.mark.parametrize(
    "answer,passed",
    [
        ("卧推最近记录是59公斤。", True),
        ("卧推最近记录是159公斤。", False),
        ("因为没睡好安排了休息。", False),
    ],
)
async def test_reading_guard(monkeypatch, answer, passed):
    async def fake(model, task, messages, trace, **kwargs):
        trace.append({"status": "ok", "outputs": 1})
        if kwargs.get("tools"):
            return {
                "tool_calls": [
                    {
                        "id": "t",
                        "function": {
                            "name": "read_self",
                            "arguments": json.dumps(
                                {"scope": "self", "focus": "weekly"}
                            ),
                        },
                    }
                ]
            }
        return {"content": json.dumps({"answer": answer, "evidence": ["performance"]})}

    monkeypatch.setattr(closeai, "chat", fake)

    async def read(focus):
        return {"options": {}, "performance": [{"latest_kg": 59.0}]}

    trace = []
    result = await agent31.run_turn(
        "复盘", "看看过去四周", read, trace, phase="integrated"
    )
    assert bool(result) == passed
