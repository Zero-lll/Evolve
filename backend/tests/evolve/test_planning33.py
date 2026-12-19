from datetime import date, timedelta

from app.evolve.fragments import signals
from app.models.workout import PlannedExercise
from app.services.training_lifecycle import training_today

from .helpers import ROOT, capture
from .test_autoplan import save
from .test_v3 import configure, request, week


def test_time_scope():
    start = date(2026, 6, 1)
    for text in [
        "可能明天只有十分钟",
        "如果今天只有35分钟",
        "明天只有10分钟，只有40分钟",
    ]:
        events = signals(text, start)
        assert not any(e["topic"] == "available_time" for e in events)
        assert any(e["fields"].get("uncertain") for e in events)
    events = signals("昨天花了50分钟，今天只有二十五分钟，后天有半小时", start)
    assert [
        (e["date"], e["fields"]["minutes"])
        for e in events
        if e["topic"] == "available_time"
    ] == [("2026-06-01", 25), ("2026-06-03", 30)]


async def test_resolve_pending(client, account, db_session):
    await configure(db_session, account)
    result, _, _ = await save(client, "今天可能只有17分钟")
    assert not result.get("adjustment")
    assert (await week(client))["candidates"][0]["action_type"] == "ASK"
    await capture(client, "今天确定只有17分钟")
    assert (await week(client))["candidates"][0]["action_type"] == "SHORTEN"


async def test_rotation_and_undo(client, account, db_session):
    row = await configure(db_session, account)
    for offset, sets in [(2, 5), (4, 2)]:
        db_session.add(
            PlannedExercise(
                plan_id=row.plan_id,
                exercise_id=row.exercise_id,
                day_of_week=(training_today() + timedelta(days=offset)).isoweekday(),
                sets=sets,
                reps="8",
                rest_seconds=180,
            )
        )
    await db_session.commit()
    result, _, _ = await save(client, "今天只有27分钟，后天只有15分钟")
    assert not result.get("adjustment")
    s = await week(client)
    c = s["candidates"][0]
    assert c["action_type"] == "RESCHEDULE" and len(c["affected_dates"]) == 3
    assert set(result["memory_ids"]) <= set(c["evidence_ids"])
    r = await client.post(
        ROOT + "/rolling", json=request(s, "candidate", candidate_id=c["id"])
    )
    assert r.status_code == 200, r.text
    assert [d["minutes"] for d in r.json()["week"][:5:2]] == [25, 13, 37]
    stale = await client.post(
        ROOT + "/rolling", json=request(s, "candidate", candidate_id=c["id"])
    )
    assert stale.status_code == 409
    undo = await client.post(ROOT + "/rolling", json=request(r.json(), "undo"))
    assert undo.status_code == 200, undo.text
    assert [d["minutes"] for d in undo.json()["week"][:5:2]] == [37, 25, 13]
