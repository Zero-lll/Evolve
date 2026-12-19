from datetime import timedelta

import pytest
from app.evolve import rhythm
from app.evolve.autoplan import eligible
from app.services.training_lifecycle import training_today

from .helpers import ROOT, capture
from .test_v3 import configure, request, week


def option(s):
    return next((x for x in s["candidates"] if x["action_type"] == "RHYTHM"), None)


async def prepare(client, account, db):
    await configure(db, account)
    for n in (7, 14):
        await capture(client, f"{n}天前因为加班没练")
    assert not option(await week(client))
    await capture(client, "21天前加班，没去健身房")
    s = await week(client)
    assert option(s), [(e["event_type"], e["original_text"]) for e in s["events"]]
    return s


async def decide(client, s, action):
    x = option(s)
    r = await client.post(
        ROOT + "/rolling", json=request(s, action, candidate_id=x["id"])
    )
    assert r.status_code == 200, r.text
    return r.json()


async def test_rhythm_move_undo(client, account, db_session):
    s = await prepare(client, account, db_session)
    x = option(s)
    assert len(x["observed_dates"]) == 3 and "加班" in x["reason"]
    assert not eligible(s, x["evidence_ids"])
    moved = await decide(client, s, "candidate")
    assert (
        not moved["week"][0]["items"]
        and moved["week"][1]["items"] == s["week"][0]["items"]
    )
    assert moved["base"] == s["base"]
    r = await client.post(ROOT + "/rolling", json=request(moved, "undo"))
    assert r.status_code == 200
    assert r.json()["week"][0]["items"] and not option(r.json())


async def test_pass_without_override(client, account, db_session):
    s = await prepare(client, account, db_session)
    after = await decide(client, s, "pass_rhythm")
    assert after["week"] == s["week"] and not option(after)


async def test_avoid_conflict_and_forget(client, account, db_session):
    s = await prepare(client, account, db_session)
    await capture(client, "明天要加班")
    changed = await week(client)
    assert option(changed)["affected_dates"][1] == changed["week"][2]["date"]
    mid = option(s)["evidence_ids"][0]
    assert (await client.delete(f"{ROOT}/memories/{mid}?version=1")).status_code == 204
    assert not option(await week(client))
    assert (
        await client.post(
            ROOT + "/rolling",
            json=request(s, "candidate", candidate_id=option(s)["id"]),
        )
    ).status_code == 409


async def test_learning_reset(client, account, db_session):
    await prepare(client, account, db_session)
    for action in ("off", "on"):
        await client.post(ROOT + "/learning", json={"action": action})
        assert not option(await week(client))


def test_reason_boundary():
    for text in (
        "没练",
        "不是因为加班没练",
        "同事加班没练",
        "明天加班没练",
        "今天加班没练腿",
        "昨天加班但练完了",
        "如果加班就没练",
        "下周五可能加班",
    ):
        assert rhythm.reported_skip(text, training_today()) is None
    assert (
        rhythm.reported_skip("昨天因为出差没练", training_today())["fields"]["reason"]
        == "出差"
    )


@pytest.mark.parametrize(
    ("sets", "expected", "feedback"),
    [(8, 2, "都已完成"), (2, 2, "尚未核实"), (0, 1, "暂不判断")],
)
async def test_next_week_ranking(
    client, account, db_session, monkeypatch, sets, expected, feedback
):
    from app.models.workout import SessionExercise, WorkoutSession

    await prepare(client, account, db_session)
    # Force a later initial slot for the completed case. Partial completion
    # must demote the earliest slot, while no evidence leaves it unchanged.
    offset = 2 if sets == 8 else 1
    if offset == 2:
        await capture(client, "明天要加班")
    moved = await decide(client, await week(client), "candidate")
    target = moved["week"][offset]
    assert target["items"]
    today = training_today()
    if sets:
        session = WorkoutSession(
            user_id=account,
            trained_at=today + timedelta(days=offset),
            status="completed",
        )
        db_session.add(session)
        await db_session.flush()
        db_session.add(
            SessionExercise(
                session_id=session.id,
                exercise_id=target["items"][0]["id"],
                sets_data=[{"reps": 8}] * sets,
            )
        )
        await db_session.commit()
    monkeypatch.setattr(
        "app.evolve.rolling.training_today", lambda: today + timedelta(days=7)
    )
    future = await week(client)
    assert feedback in future["rhythm_result"]
    assert option(future)["affected_dates"][1] == future["week"][expected]["date"]


async def test_contradiction(client, account, db_session):
    await prepare(client, account, db_session)
    await capture(client, "7天前卧推50公斤3组8次")
    assert not option(await week(client))


async def test_edit_reason(client, account, db_session):
    s = await prepare(client, account, db_session)
    mid = option(s)["evidence_ids"][0]
    await capture(client, "因为出差没练", replace_id=mid)
    assert not option(await week(client))


async def test_lock_dismiss_and_time_limit(client, account, db_session):
    s = await prepare(client, account, db_session)
    r = await client.post(ROOT + "/rolling", json=request(s, "lock", 1))
    assert r.status_code == 200
    assert option(r.json())["affected_dates"][1] == s["week"][2]["date"]
    await capture(client, "后天只有10分钟")
    revised = await week(client)
    assert option(revised)["affected_dates"][1] == s["week"][3]["date"]
    r = await client.post(ROOT + "/rolling", json=request(revised, "dismiss"))
    assert r.status_code == 200 and not option(r.json())


async def test_unrelated_causes_do_not_accumulate(client, account, db_session):
    await configure(db_session, account)
    for n, cause in [(7, "加班"), (14, "出差"), (21, "开会"), (28, "带娃")]:
        await capture(client, f"{n}天前因为{cause}没练")
    assert not option(await week(client))
