import asyncio
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.evolve.memory import now
from app.models.agent import AgentProposal
from app.models.exercise import Exercise
from app.models.workout import WorkoutSession
from app.services.training_lifecycle import training_today

from .helpers import ROOT, SAMPLE, ask, capture, decide, items, preview


async def test_atomic_multi_event_and_concurrent_retry(client, account, db_session):
    draft = await preview(client, SAMPLE, source="voice_edited")
    assert [x["topic"] for x in draft["events"]] == ["workout", "effort", "sleep"]
    assert draft["events"][-1]["date"] == str(training_today() - timedelta(days=1))
    assert not await items(client)
    count = (
        select(func.count()).select_from(WorkoutSession).where(WorkoutSession.user_id == account)
    )
    assert await db_session.scalar(count) == 0
    first, second = await asyncio.gather(decide(client, draft), decide(client, draft))
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert await db_session.scalar(count) == 1
    assert not (await preview(client, SAMPLE))["proposal_id"]
    result = await ask(client, "上次卧推表现怎么样")
    assert result["history"][0]["volume_kg"] == 1920
    assert len(await items(client)) == 3
    assert (await db_session.get(AgentProposal, draft["proposal_id"])).payload_data == {}


async def test_cancel_edit_and_expiry(client, account, db_session):
    draft = await preview(client, "昨晚没睡好")
    edit = await preview(client, "昨晚睡得不错")
    assert (await decide(client, draft)).status_code == 409
    assert (await decide(client, edit, "reject")).json()["status"] == "rejected"
    assert (await decide(client, edit)).status_code == 409
    draft = await preview(client, "昨晚没睡好")
    row = await db_session.get(AgentProposal, draft["proposal_id"])
    row.created_at = now() - timedelta(hours=1)
    row.expires_at = now() - timedelta(minutes=1)
    await db_session.commit()
    assert (await decide(client, draft)).status_code == 409
    assert not await items(client)


@pytest.mark.parametrize(
    "text",
    [
        "卧推60公斤",
        "膝盖疼，卧推60公斤4组每组8次",
        "明天打算练腿",
        "我没做卧推60公斤4组8次",
        "卧推60做4组8次",
        "昨天体重七十",
    ],
)
async def test_ambiguity_and_safety(client, account, text):
    draft = await preview(client, text)
    assert draft["questions"] and not draft["proposal_id"]
    assert not await items(client)


async def test_asr(client, account):
    assert (
        await client.post(
            ROOT + "/transcribe", content=b"fake", headers={"content-type": "audio/wav"}
        )
    ).status_code == 422
    if settings.EVOLVE_MODELS:
        data = next(Path(settings.EVOLVE_MODELS).glob("sherpa*/test_wavs/0.wav")).read_bytes()
        r = await client.post(
            ROOT + "/transcribe", content=data, headers={"content-type": "audio/wav"}
        )
        assert "介绍" in r.json()["text"]
        assert not await items(client)


async def test_domain_negative_cases(client, account, monkeypatch):
    monkeypatch.setattr(settings, "EVOLVE_MODELS", "")
    await capture(client, "今天卧推六十二点五公斤做了四组每组八个，昨晚没睡好")
    assert (await ask(client, "上次卧推"))["history"][0]["max_weight_kg"] == 62.5
    assert not (await ask(client, "上次硬拉"))["history"]
    assert (await ask(client, "下一练深蹲怎么调整", True))["action"] == "clarify"
    assert (await ask(client, "我的睡眠"))["mode"] == "structured"
    for invalid in [
        "今天不吃力",
        "卧推60kg3.5组8次",
        "我想练卧推60公斤4组8次",
        "我不打算练腿",
    ]:
        assert not (await preview(client, invalid))["proposal_id"]


async def test_invalidation_and_transaction_rollback(client, account, db_session):
    draft = await preview(client, SAMPLE)
    ex = await db_session.get(Exercise, draft["events"][0]["fields"]["exercise_id"])
    ex.is_active = False
    await db_session.commit()
    try:
        assert (await decide(client, draft)).status_code == 422
        assert not await items(client)
        assert not await db_session.scalar(
            select(WorkoutSession.id).where(WorkoutSession.user_id == account)
        )
    finally:
        ex.is_active = True
        await db_session.commit()


async def test_transcript_and_exact_date(client, account, db_session):
    raw = "今天卧推六十公斤做了四组每组八个最后一组特别吃力昨天也没睡好"
    ids = await capture(client, raw, source="voice")
    assert len(ids) == 3
    day = training_today() - timedelta(days=8)
    await capture(client, f"{day}卧推55公斤4组每组8次")
    history = (await ask(client, "上次卧推表现"))["history"]
    assert history[1]["date"] == str(day)
    assert history[0]["volume_kg"] - history[1]["volume_kg"] == 160


async def test_verbatim_note_does_not_invent_training_or_preference(client, account, db_session):
    text = "今天做了几个俯卧撑，太累了，就不想接着做了。"
    draft = await preview(client, text, source="voice", as_note=True)
    assert not await items(client)
    assert (await decide(client, draft)).status_code == 200
    (item,) = await items(client)
    assert item["evidence"] == text and item["fields"] == {"verbatim": True}
    assert item["topic"] == "feedback" and item["ttl_days"] == 3
    assert not await db_session.scalar(
        select(WorkoutSession.id).where(WorkoutSession.user_id == account)
    )
    assert not (await ask(client, "我的偏好"))["evidence"]
    assert not (await preview(client, "今天胸痛", as_note=True))["proposal_id"]
    assert not (await preview(client, "不要记录", as_note=True))["proposal_id"]


async def test_spoken_time_scope_and_multi_exercise(client, account):
    draft = await preview(client, "今天我喜欢练腿")
    assert draft["events"][0]["topic"] == "state"
    assert draft["events"][0]["ttl_days"] == 1
    await capture(
        client,
        "上周三卧推六十公斤四组每组八个然后深蹲八十公斤三组每组五次",
        source="voice",
    )
    day = training_today() - timedelta(days=training_today().weekday() + 5)
    assert (await ask(client, "上周三深蹲做了多少组"))["history"][0]["date"] == str(day)
    assert not (await ask(client, "昨天深蹲做了多少组"))["history"]


async def test_edit_next_week_preserves_original_relative_date(client, account, monkeypatch):
    today = training_today()
    (mid,) = await capture(client, "昨天卧推60公斤4组8次")
    monkeypatch.setattr("app.evolve.memory.training_today", lambda: today + timedelta(days=7))
    draft = await preview(client, "昨天卧推62.5公斤3组8次", replace_id=mid)
    assert draft["events"][0]["date"] == str(today - timedelta(days=1))
    assert (await decide(client, draft)).status_code == 200
    assert (await ask(client, "昨天卧推做了几组"))["history"][0]["sets"] == 3
    (new,) = await items(client)
    changed = await preview(client, f"{today}卧推65公斤3组8次", replace_id=new["memory_id"])
    assert changed["events"][0]["date"] == str(today)
