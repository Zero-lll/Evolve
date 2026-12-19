import asyncio

from app.models.workout import SessionExercise, WorkoutSession
from app.services.training_lifecycle import training_today

from .helpers import ROOT, capture, decide, preview
from .test_execution import SESSIONS
from .test_v3 import configure

TEXT = "今天卧推60公斤3组8次"


async def solve(client, text, action):
    d = await preview(client, text, source="voice")
    assert not d["proposal_id"]
    c = d["conflict"]
    return await preview(
        client,
        text,
        resolution={
            "version": c["version"],
            "target": c["rows"][0]["id"],
            "action": action,
        },
    )


async def totals(client):
    r = (await client.get(SESSIONS + "/progress")).json()
    return r["total_sessions"], r["total_sets"]


async def test_distinct_and_retry(client, account):
    await capture(client, TEXT)
    d = await solve(client, TEXT, "separate")
    a, b = await asyncio.gather(decide(client, d), decide(client, d))
    assert a.status_code == b.status_code == 200
    assert a.json()["memory_ids"] == b.json()["memory_ids"]
    assert await totals(client) == (2, 6)


async def test_correct_append_remove(client, account):
    await capture(client, TEXT)
    d = await solve(client, TEXT.replace("60", "65"), "correct")
    assert (await decide(client, d)).status_code == 200
    assert await totals(client) == (1, 3)
    d = await solve(client, TEXT.replace("3组", "2组"), "append")
    r = await decide(client, d)
    assert r.status_code == 200
    assert await totals(client) == (1, 5)
    mid = r.json()["memory_ids"][0]
    assert (
        await client.delete(ROOT + "/memories/" + mid + "?version=1")
    ).status_code == 204
    assert await totals(client) == (1, 3)


async def test_independent_line_survives(client, account, db_session):
    row = await configure(db_session, account)
    s = WorkoutSession(
        user_id=account,
        plan_id=row.plan_id,
        status="completed",
        trained_at=training_today(),
    )
    db_session.add(s)
    await db_session.flush()
    db_session.add(
        SessionExercise(
            session_id=s.id,
            exercise_id=row.exercise_id,
            sets_data=[{"reps": 8, "weight_kg": 60}],
        )
    )
    await db_session.commit()
    d = await solve(client, TEXT.replace("60", "65"), "correct")
    r = await decide(client, d)
    assert r.status_code == 200
    mid = r.json()["memory_ids"][0]
    assert (
        await client.delete(ROOT + "/memories/" + mid + "?version=1")
    ).status_code == 204
    assert await totals(client) == (1, 3)


async def test_stale(client, account):
    await capture(client, TEXT)
    a = await solve(client, TEXT, "separate")
    b = await solve(client, TEXT, "separate")
    statuses = sorted(
        x.status_code
        for x in await asyncio.gather(decide(client, a), decide(client, b))
    )
    assert statuses == [200, 409]
    assert await totals(client) == (2, 6)


async def test_manual_key(client, account, db_session):
    row = await configure(db_session, account)
    body = {
        "trained_at": str(training_today()),
        "client_request_id": "same-request-123",
        "exercises": [
            {
                "exercise_id": row.exercise_id,
                "sets_data": [{"reps": 8, "weight_kg": 60}],
            }
        ],
    }
    a, b = await asyncio.gather(*(client.post(SESSIONS, json=body) for _ in range(2)))
    assert a.status_code == b.status_code == 201, (a.text, b.text)
    assert a.json()["id"] == b.json()["id"]
    assert await totals(client) == (1, 1)
    body["duration_min"] = 20
    assert (await client.post(SESSIONS, json=body)).status_code == 409
