from collections import Counter
from datetime import timedelta
from types import SimpleNamespace

from app.evolve import execution, memory

from .helpers import ROOT, capture, preview
from .test_autoplan import save
from .test_v3 import configure, request, week

SESSIONS = "/api/v1/workouts/sessions"


def body(s):
    return {
        "plan_id": s["base"]["id"],
        "day_of_week": s["weekday"],
        "rolling_revision": s["revision"],
    }


async def test_quick_and_full_share_execution(client, account, db_session):
    row = await configure(db_session, account)
    before = await week(client)
    await save(client, "今天只有15分钟")
    assert (
        await client.post(SESSIONS + "/start", json=body(before))
    ).status_code == 409
    s = await week(client)
    assert s["week"][0]["minutes"] <= 15
    r = await client.post(SESSIONS + "/start", json=body(s))
    assert r.status_code == 201, r.text
    active = r.json()
    exercise = active["exercises"][0]
    n = exercise["target_sets"]
    assert 0 < n == s["week"][0]["items"][0]["sets"] < row.sets
    live = await week(client)
    assert live["active_session"] == active["id"] and live["week"][0]["locked"]
    assert not live["history"][0]["undoable"]
    text = f"今天卧推50公斤{n}组每组8次"
    assert (
        await client.post(ROOT + "/preview", json={"text": text})
    ).status_code == 409
    assert (await client.post(SESSIONS + "/start", json=body(s))).status_code == 409
    url = SESSIONS + "/" + active["id"]
    for i in range(1, n + 1):
        recorded = await client.put(
            f"{url}/exercises/{exercise['id']}/sets/{i}",
            json={"reps": 8, "weight_kg": 50},
        )
        assert recorded.status_code == 200, recorded.text
    r = await client.post(url + "/complete", json={"difficulty_feedback": "just_right"})
    assert r.status_code == 200, r.text
    assert not r.json()["adjustments"]
    final = await week(client)
    assert not final["active_session"] and final["history"][0]["executed"]
    assert not (await preview(client, text))["proposal_id"]
    progress = (await client.get(SESSIONS + "/progress")).json()
    assert progress["total_sessions"] == 1 and progress["total_sets"] == n


async def test_quick_first_and_unrelated_movement(client, account, db_session):
    await configure(db_session, account)
    await save(client, "今天只有15分钟")
    await capture(client, "今天深蹲40公斤3组8次")
    s = await week(client)
    assert not s["history"][0]["executed"]
    assert (await client.post(SESSIONS + "/start", json=body(s))).status_code == 409


async def test_undo_teaches_pause(client, account, db_session):
    await configure(db_session, account)
    await save(client, "今天只有15分钟")
    s = await week(client)
    r = await client.post(ROOT + "/rolling", json=request(s, "undo"))
    assert r.json()["paused_actions"] == ["SHORTEN"]
    assert not r.json()["history"][0]["executed"]
    r = await client.post(ROOT + "/rolling", json=request(r.json(), "resume_edits"))
    assert r.json()["paused_actions"] == [] and not r.json()["week"][0]["override"]


def test_execution_is_not_a_day_flag():
    changes = {"a": [{"id": "x", "sets": 3}], "b": [{"id": "y", "sets": 2}]}
    counts = {"a": {"s1": Counter(x=3)}, "b": {"s2": Counter(x=8, y=1)}}
    assert not execution.followed(changes, counts)
    counts["b"]["s3"] = Counter(y=1)
    assert execution.followed(changes, counts)
    assert not execution.followed({"a": []}, counts)
    now = memory.now()

    def event(i, action, at, **kw):
        return SimpleNamespace(
            id=i,
            created_at=at,
            base_plan_fingerprint="b",
            payload_data={"action": action, **kw},
        )

    history = [
        event("m", "candidate", now, automatic="model", kind="SWAP"),
        event("u", "undo", now, undo="m"),
    ]
    assert execution.paused_actions(history, "b", now + timedelta(days=7)) == []
    assert execution.paused_actions(history, "c", now) == []


async def test_trial_does_not_claim_auto_as_user_acceptance(
    client, account, db_session
):
    await configure(db_session, account)
    await client.post(ROOT + "/rolling", json=request(await week(client), "trial"))
    await save(client, "今天只有15分钟")
    report = (await client.get(ROOT + "/trial")).json()
    assert (
        report["automatic"] == 1
        and report["accepted"] == 0
        and report["accept_rate"] is None
    )
    assert report["scheduled"] == 1 and report["executed_days"] == 0
    await client.post(ROOT + "/rolling", json=request(await week(client), "undo"))
    report = (await client.get(ROOT + "/trial")).json()
    assert (
        report["automatic_undone"] == 1
        and report["scheduled"] == 0
        and report["execution_rate"] is None
    )


async def test_pause_does_not_switch_to_another_edit(client, account, db_session):
    from app.models.workout import PlannedExercise
    from app.services.training_lifecycle import training_today

    row = await configure(db_session, account)
    db_session.add(
        PlannedExercise(
            plan_id=row.plan_id,
            exercise_id=row.exercise_id,
            day_of_week=(training_today() + timedelta(days=2)).isoweekday(),
            sets=8,
            reps="8",
            rest_seconds=180,
        )
    )
    await db_session.commit()
    await save(client, "今天只有15分钟")
    await client.post(ROOT + "/rolling", json=request(await week(client), "undo"))
    r, _, _ = await save(client, "后天只有17分钟")
    assert "adjustment" not in r
    assert not (await week(client))["week"][2]["override"]


async def test_review_uses_session_snapshot_instead_of_template(
    client, account, db_session
):
    from app.models.exercise import Exercise
    from app.models.workout import PlannedExercise, SessionExercise, WorkoutSession
    from app.services.training_lifecycle import training_today
    from sqlalchemy import select

    row = await configure(db_session, account)
    second = await db_session.scalar(
        select(Exercise).where(Exercise.name_zh == "深蹲", Exercise.owner_id.is_(None))
    )
    db_session.add(
        PlannedExercise(
            plan_id=row.plan_id,
            day_of_week=row.day_of_week,
            exercise_id=second.id,
            sets=3,
            reps="8",
        )
    )
    for n in (1, 2):
        session = WorkoutSession(
            user_id=account,
            plan_id=row.plan_id,
            trained_at=training_today() - timedelta(weeks=n),
            day_of_week=row.day_of_week,
            status="completed",
        )
        db_session.add(session)
        await db_session.flush()
        db_session.add(
            SessionExercise(
                session_id=session.id,
                exercise_id=row.exercise_id,
                target_sets=1,
                sets_data=[{"reps": 8}],
            )
        )
        if n == 2:
            db_session.add(
                SessionExercise(
                    session_id=session.id,
                    exercise_id=second.id,
                    target_sets=3,
                    sets_data=[],
                )
            )
    await db_session.commit()
    report = (await client.get(ROOT + "/insights")).json()
    assert report["linked_days"] == 2 and report["fully_executed_days"] == 1
