import json
from datetime import timedelta

import pytest
from app.evolve import completion, execution, personal_ai
from app.models.workout import PlannedExercise, SessionExercise, WorkoutSession
from app.services.training_lifecycle import training_today

from .helpers import ROOT
from .test_autoplan import save
from .test_personal_p0 import set_ai
from .test_v3 import configure, request, week


def mock_model(monkeypatch, account, reply):
    calls = []

    async def chat(model, scope, messages, trace, **kw):
        assert scope == "plan" and kw["phase"] == "personal"
        assert "完整调期" in messages[0]["content"]
        raw = messages[1]["content"]
        assert account not in raw and "卧推" not in raw and "今天" not in raw
        menu = json.loads(raw)
        for code, (kind, days) in menu.items():
            assert kind in personal_ai.ACTIONS and code.startswith("C")
            assert all(
                len(row) == 4 and all(type(x) is int or x is None for x in row)
                for row in days
            )
        calls.append(menu)
        trace.append({"served": model})
        return {"content": json.dumps({"choice": reply})}

    monkeypatch.setattr(personal_ai, "available", lambda: True)
    monkeypatch.setattr(personal_ai.closeai, "chat", chat)
    return calls


async def add_days(db, row, days):
    for offset, n in days:
        db.add(
            PlannedExercise(
                plan_id=row.plan_id,
                exercise_id=row.exercise_id,
                day_of_week=(training_today() + timedelta(days=offset)).isoweekday(),
                sets=n,
                reps="8-10",
                rest_seconds=180,
                recommended_weight_kg=62.5,
            )
        )
    await db.commit()


@pytest.mark.parametrize(
    ("reply", "expect"),
    [("P", "SWAP"), ("T", None), ("K", None), ("Q", None), ("Z", None)],
)
async def test_personal_choice(client, db_session, account, monkeypatch, reply, expect):
    row = await configure(db_session, account)
    await add_days(db_session, row, [(2, 2)])
    calls = mock_model(monkeypatch, account, reply)
    assert (await set_ai(client, True)).status_code == 200
    result, _, _ = await save(client, "今天只有14分钟，尽量保留训练量")
    assert len(calls) == 1
    assert result.get("adjustment", {}).get("kind") == expect
    assert bool((await week(client))["history"]) == bool(expect)


async def test_personal_review_only(client, db_session, account, monkeypatch):
    row = await configure(db_session, account)
    await add_days(db_session, row, [(2, 5), (4, 2)])
    calls = mock_model(monkeypatch, account, "P")
    await set_ai(client, True)
    result, url, body = await save(client, "今天只有26分钟，后天最多14分钟")
    assert not result.get("adjustment")
    c = result["planning_review"]
    s = await week(client)
    assert c["candidate_id"] == s["candidates"][0]["id"] and not s["history"]
    assert (await client.post(url, json=body)).status_code == 200 and len(calls) == 1
    applied = await client.post(
        ROOT + "/rolling", json=request(s, "candidate", candidate_id=c["candidate_id"])
    )
    assert applied.status_code == 200 and not applied.json()["history"][0]["automatic"]


async def test_load_reps_revision_and_correction(
    client, account, db_session, monkeypatch
):
    row = await configure(db_session, account)
    row.reps = "8-10"
    row.recommended_weight_kg = 60
    await db_session.commit()
    mock_model(monkeypatch, account, "T")
    await set_ai(client, True)
    result, _, _ = await save(client, "今天只有14分钟，不能调期")
    assert result["adjustment"]["kind"] == "SHORTEN"
    session = WorkoutSession(
        user_id=account, trained_at=training_today(), status="completed"
    )
    db_session.add(session)
    await db_session.flush()
    log = SessionExercise(
        session_id=session.id, exercise_id=row.exercise_id, sets_data=[]
    )
    db_session.add(log)
    versions = set()
    for reps, kg, status, issue in [
        (7, 75, "partial", "reps"),
        (10, 55, "partial", "weight"),
        (9, None, "unknown", "missing_weight"),
        (8, 60, "complete", None),
    ]:
        log.sets_data = [{"reps": 9, "weight_kg": 60}, {"reps": reps, "weight_kg": kg}]
        await db_session.commit()
        s = await week(client)
        assert s["revision"] not in versions
        versions.add(s["revision"])
        h = s["history"][0]
        assert h["executed"] == (status == "complete")
        assert h["completion"]["status"] == status
        if issue:
            assert issue in h["completion"]["issues"]


def test_evidence_changes_preference():
    today = training_today()
    moves = []
    logs = {}
    items = [{"id": "x", "sets": 2, "weight": 45, "reps": "6~8"}]
    for n in (2, 1):
        a = str(today - timedelta(weeks=n))
        b = str(today - timedelta(weeks=n) + timedelta(days=2))
        moves.append(
            {
                "valid": True,
                "stale": False,
                "kind": "SWAP",
                "date": a,
                "before": {a: items},
                "after": {b: items},
            }
        )
        logs[b] = {"s": {"x": [(8, 45), (8, None)]}}
    assert not execution.route_scores(moves, logs, today)
    for last, score in [((9, 40), -2), ((5, 50), -2), ((6, 45), 2)]:
        for day in logs.values():
            day["s"]["x"][1] = last
        assert list(execution.route_scores(moves, logs, today).values()) == [score]
    moves[0]["valid"] = False
    assert not execution.route_scores(moves, logs, today)


def test_no_mixing_and_no_unverifiable_targets():
    actual = {"d": {"s": {"x": [(6, 30), (4, 50)]}}}
    for value, status in [("5", "partial"), ("30秒", "unknown"), ("8-3", "unknown")]:
        r = completion.evaluate(
            {"d": [{"id": "x", "reps": value, "sets": 1, "weight": 40}]}, actual
        )
        assert r["status"] == status
        if value == "5":
            assert r["issues"] == ["joint"]


@pytest.mark.parametrize(
    "reply",
    [
        '{"choice":"K","choice":"P"}',
        '{"choice":"P","date":2}',
        '["P"]',
        '{"choice":true}',
    ],
)
async def test_structured_reply_is_strict(monkeypatch, reply):
    async def current(*args):
        return "rev"

    async def chat(model, scope, messages, trace, **kw):
        trace.append({"served": model})
        return {"content": reply}

    monkeypatch.setattr(personal_ai, "current", current)
    monkeypatch.setattr(personal_ai.closeai, "chat", chat)
    data = {"C1": ["SWAP", [[0, 15, 37, 13], [2, None, 13, 37]]]}
    assert await personal_ai.pick(None, "id", "plan", data, data) == ("rev", None)


async def test_weekly_measurement_uses_original_session_goal(
    client, account, db_session
):
    row = await configure(db_session, account)
    for i, (reps, weight) in enumerate([(7, 70), (8, 55), (10, 60)], 1):
        s = WorkoutSession(
            user_id=account,
            plan_id=row.plan_id,
            day_of_week=row.day_of_week,
            trained_at=training_today() - timedelta(weeks=i),
            status="completed",
        )
        db_session.add(s)
        await db_session.flush()
        db_session.add(
            SessionExercise(
                session_id=s.id,
                exercise_id=row.exercise_id,
                target_sets=2,
                target_reps="8-12",
                target_weight_kg=60,
                sets_data=[
                    {"reps": 8, "weight_kg": 62.5},
                    {"reps": reps, "weight_kg": weight},
                ],
            )
        )
    await db_session.commit()
    report = (await client.get(ROOT + "/insights")).json()
    assert report["linked_days"] == 3 and report["fully_executed_days"] == 1
