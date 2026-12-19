from collections import Counter
from datetime import date, timedelta

import pytest
from app.evolve import agent31, execution, fragments, plan_intent, selection

from .helpers import ROOT, capture
from .test_v3 import configure, request, week


def test_tentative_and_pair():
    today = date(2026, 6, 1)
    for text in [
        "今天只有十分钟还是半小时，还要看通知",
        "也许能练完，今天可能只有20分钟",
    ]:
        events = fragments.signals(text, today)
        assert not {"workout_completion", "available_time"}.intersection(
            e["topic"] for e in events
        )
        assert any(e["fields"].get("uncertain") for e in events)
    assert [
        (e["date"], e["fields"]["minutes"])
        for e in fragments.signals("明天和大后天分别只有二十、十五分钟", today)
        if e["topic"] == "available_time"
    ] == [("2026-06-02", 20), ("2026-06-04", 15)]


def test_weekly_reversal_and_specificity():
    d = date(2027, 6, 1)
    history = []
    counts = {}
    items = [{"id": "x", "sets": 4, "weight": 30, "reps": "8"}]
    for n in (4, 3, 2, 1):
        a = str(d - timedelta(weeks=n))
        b = str(d - timedelta(weeks=n) + timedelta(days=2))
        history.append(
            {
                "date": a,
                "before": {a: items},
                "after": {b: items},
                "valid": True,
                "stale": False,
                "kind": "SWAP",
            }
        )
        counts[b] = {"s": Counter(x=4 if n >= 3 else 1)}
    key = execution.route_key("SWAP", a, b, items)
    assert execution.route_scores(history, counts, d)[key] == -2
    assert execution.route_key("SWAP", a, b, [{**items[0], "weight": 40}]) != key
    assert not execution.route_scores(history[:-1], counts, d)
    assert not execution.route_scores(history[:2], counts, d)
    assert not execution.route_scores([history[-1]] * 3, counts, d)


@pytest.mark.parametrize(
    "msg",
    [
        None,
        {"content": '{"choice":"T","extra":1}'},
        {"content": '{"choice":[]}'},
        {"content": "{}"},
    ],
)
def test_bad_intent(msg):
    assert plan_intent.parse(msg) is None


async def test_hard_preference(client, account, db_session):
    await configure(db_session, account)
    await capture(client, "今天只有13分钟，不要减组，也别换天")
    s = await week(client)
    assert s["week"][0]["proposal"]["action"] == "ask"
    assert all(c["action_type"] == "ASK" for c in s["candidates"])
    assert (
        await client.post(ROOT + "/rolling", json=request(s, "accept"))
    ).status_code == 409


async def test_model_cannot_choose_loss(monkeypatch):
    s = {"today": "2027-06-01", "week": [], "candidates": []}
    a, b = "2027-06-01", "2027-06-03"
    x, y = [{"id": "x", "sets": 8, "rest": 180}], [{"id": "y", "sets": 2, "rest": 180}]
    s["week"] = [
        {"date": k, "items": v, "done": False, "locked": False, "cap": cap}
        for k, v, cap in [(a, x, 14), (b, y, None)]
    ]
    for kind, after in [
        ("SWAP", {a: y, b: x}),
        ("SHORTEN", {a: [{**x[0], "sets": 2}]}),
    ]:
        s["candidates"].append(
            {
                "day": a,
                "action_type": kind,
                "proposed_plan": after,
                "original_plan": {k: v for k, v in ((a, x), (b, y)) if k in after},
            }
        )
    replies = iter("TQKP")

    async def chat(model, task, msg, trace, **kw):
        trace.append({"served": model})
        return {"content": '{"choice":"' + next(replies) + '"}'}

    monkeypatch.setattr(selection.closeai, "chat", chat)
    for _ in range(3):
        assert (
            await selection.choose(agent31.MODEL, "今天就14分钟", s, [], "integrated")
            is None
        )
    assert (
        await selection.choose(agent31.MODEL, "今天就14分钟", s, [], "integrated")
        == s["candidates"][0]
    )
