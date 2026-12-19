from datetime import timedelta
from decimal import Decimal

from app.evolve.events import Metric
from app.evolve.learning import estimate, inference
from app.evolve.memory import now
from app.evolve.model_gate import TrialGate

from .helpers import ROOT, ask, seed


def test_no_future_or_sparse_and_drift():
    t = now()
    rows = [
        (t - timedelta(days=9 - i), str(i), "上午" if i < 4 else "晚上")
        for i in range(10)
    ]
    assert estimate(rows, t - timedelta(days=7)) is None
    assert estimate(rows, t - timedelta(days=6))["choice"] == "上午"
    item = inference("one", "time", rows, t)
    assert item["choice"] == "晚上" and item["n"] == 6
    assert not estimate(rows, t + timedelta(days=11))
    assert item["version"] != inference("two", "time", rows, t)["version"]


async def test_controls(client, account, db_session):
    _, other = await seed(db_session)
    for i in range(5):
        db_session.add(
            Metric(
                user_id=account,
                cohort="learning",
                source="duration",
                action="observe",
                flow="保留",
                at=now() - timedelta(days=i),
            )
        )
    await db_session.commit()

    async def state():
        return (await client.get(ROOT + "/insights")).json()["learning"]

    item = (await state())["items"][0]
    assert item["status"] == "pending" and item["n"] == 5
    data = {"action": "accept", "kind": "duration", "version": item["version"]}
    assert (
        await client.post(ROOT + "/learning", headers=other, json=data)
    ).status_code == 409
    assert (await client.post(ROOT + "/learning", json=data)).status_code == 200
    assert "不延长" in (await ask(client, "下一练怎么练"))["reply"]
    assert (
        await client.post(ROOT + "/learning", json=dict(data, action="correct"))
    ).status_code == 200
    assert "不延长" not in (await ask(client, "下一练怎么练"))["reply"]
    await client.post(ROOT + "/learning", json={"action": "off"})
    assert await state() == {"enabled": False, "items": []}
    assert (await client.post(ROOT + "/learning", json=data)).status_code == 409
    await client.post(ROOT + "/learning", json={"action": "on"})
    assert await state() == {"enabled": True, "items": []}


async def test_trial_cap():
    calls = []

    async def send(*args, **kwargs):
        calls.append(1)
        raise TimeoutError

    gate = TrialGate(provider="deepseek-flash")
    assert await gate.ask(send, "SYNTHETIC:x", "none") == "none" and not calls
    gate.budget = Decimal(".012")
    assert await gate.ask(send, "SYNTHETIC:x", "none") == "none" and len(calls) == 1
