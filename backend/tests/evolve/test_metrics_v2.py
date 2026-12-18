from app.config import settings
from app.evolve.events import Metric
from sqlalchemy import select

from .helpers import ROOT, ask, decide, items, preview


async def test_metrics_content_and_replay(client, account, db_session, monkeypatch):
    monkeypatch.setattr(settings, "EVOLVE_ANALYTICS", True)
    monkeypatch.setattr(settings, "EVOLVE_SYNTHETIC", True)
    flow = "a" * 24
    assert (
        await client.post(
            ROOT + "/voice-start", json={"flow": flow, "text": "不要落库"}
        )
    ).status_code == 422
    assert (
        await client.post(ROOT + "/voice-start", json={"flow": flow})
    ).status_code == 204
    draft = await preview(
        client, "我喜欢早上训练", flow=flow, duration_ms=2450, source="voice_edited"
    )
    await decide(client, draft)
    await decide(client, draft)
    await items(client)
    rows = (
        await db_session.scalars(select(Metric).where(Metric.user_id == account))
    ).all()
    assert sorted(r.action for r in rows) == [
        "capture_confirm",
        "extract_ready",
        "memory_add",
        "memory_view",
        "voice_start",
    ]
    assert all(r.cohort == "synthetic" and "早上" not in str(vars(r)) for r in rows)
    assert next(r.duration_ms for r in rows if r.action == "capture_confirm") >= 2450


async def test_stale_parallel_drafts(client, account):
    a = await preview(client, "我的目标是耐力")
    b = await preview(client, "我的目标是增肌")
    assert (await decide(client, a)).status_code == 409
    assert (await decide(client, b)).status_code == 200
    assert len(await items(client)) == 1
    assert "耐力" not in str(await ask(client, "我的目标"))


async def test_batch_merges_only_same_day_exercises(client, account):
    draft = await preview(
        client, "今天卧推60公斤3组8次，深蹲70公斤2组6次，我喜欢早上训练"
    )
    assert [x["operation"] for x in draft["events"]] == ["MERGE", "MERGE", "ADD"]
    assert (await decide(client, draft)).status_code == 200
    workouts = [x for x in await items(client) if x["topic"] == "workout"]
    assert len(workouts) == 2 and len({x["session_id"] for x in workouts}) == 1
