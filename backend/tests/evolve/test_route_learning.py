from datetime import timedelta
from types import SimpleNamespace

import pytest
from app.evolve import agent31, fragments, memory, rolling
from app.models.workout import SessionExercise, WorkoutSession
from app.services.training_lifecycle import training_today

from .helpers import ROOT, capture
from .test_v3 import configure, week


def test_denied_and_unresolved_limits():
    hints = {"events": ["available_time"], "intent": "调整"}
    for text in [
        "我没说今天只能练十分钟",
        "我没有说今天只能练15分钟",
        "今天到底能不能抽出20分钟还两说",
    ]:
        assert not any(
            e["topic"] == "available_time"
            for e in fragments.signals(text, training_today())
        )
        assert not agent31.verified_time(text, training_today(), hints)


@pytest.mark.parametrize(
    ("sets", "offset", "expected"), [(8, 2, 2), (3, 1, 2), (0, 1, 1)]
)
async def test_remembered_moves(
    client, account, db_session, monkeypatch, sets, offset, expected
):
    row = await configure(db_session, account)
    await capture(client, "今天没去健身")
    s = await week(client)
    today = training_today()
    items = s["week"][0]["items"]
    old = rolling.records
    history = []

    async def records(db, uid):
        return history + await old(db, uid)

    monkeypatch.setattr(rolling, "records", records)

    async def add_week(n):
        source = today - timedelta(weeks=n)
        target = source + timedelta(days=offset)
        session = WorkoutSession(user_id=account, trained_at=target, status="completed")
        db_session.add(session)
        await db_session.flush()
        db_session.add(
            SessionExercise(
                session_id=session.id,
                exercise_id=row.exercise_id,
                sets_data=[{"reps": 8} for _ in range(sets)],
            )
        )
        await db_session.commit()
        history.append(
            SimpleNamespace(
                id=f"past{n}",
                created_at=memory.now() - timedelta(weeks=n),
                base_plan_fingerprint=s["basis"],
                payload_data={
                    "day": str(source),
                    "action": "candidate",
                    "kind": "POSTPONE",
                    "reason": "调期",
                    "evidence": [],
                    "before": {str(source): items, str(target): []},
                    "changes": {str(source): [], str(target): items},
                },
            )
        )

    async def chosen():
        data = await week(client)
        c = next(c for c in data["candidates"] if c["action_type"] == "POSTPONE")
        return c["affected_dates"][1], c["reason"]

    await add_week(2)
    assert (await chosen())[0] == s["week"][1]["date"]
    await add_week(1)
    target, reason = await chosen()
    assert target == s["week"][expected]["date"]
    assert ("近四周" in reason) == bool(sets)
    history[0].payload_data["automatic"] = "model"
    assert (await chosen())[0] == s["week"][1]["date"]
    history[0].payload_data.pop("automatic")
    (mid,) = await capture(client, "明天有时间")
    assert (await chosen())[0] == s["week"][1]["date"]
    assert (await client.delete(f"{ROOT}/memories/{mid}?version=1")).status_code == 204
    assert (await chosen())[0] == target
    for action in ("off", "on"):
        r = await client.post(ROOT + "/learning", json={"action": action})
        assert r.status_code == 200
        assert (await chosen())[0] == s["week"][1]["date"]
        assert "近四周" not in (await chosen())[1]
