from datetime import timedelta
from uuid import uuid4

from app.models.workout import PlannedExercise, WorkoutPlan
from app.services.training_lifecycle import training_today
from sqlalchemy import select

from .helpers import ROOT, ask, capture, preview, seed


async def configure(db, uid, offset=0):
    plan = await db.scalar(select(WorkoutPlan).where(WorkoutPlan.user_id == uid))
    row = await db.scalar(
        select(PlannedExercise).where(PlannedExercise.plan_id == plan.id)
    )
    row.day_of_week = (training_today() + timedelta(days=offset)).isoweekday()
    row.sets = 8
    row.rest_seconds = 180
    await db.commit()
    return row


async def week(c):
    r = await c.get(ROOT + "/rolling")
    assert r.status_code == 200, r.text
    return r.json()


def request(snap, op, i=0, **kwargs):
    return dict(
        action=op,
        revision=snap["revision"],
        day=snap["week"][i]["date"],
        request_id=uuid4().hex,
        **kwargs,
    )


async def test_intent_skip_move(client, account, db_session):
    row = await configure(db_session, account)
    await capture(client, "今天不想练了，好累啊。")
    snap = await week(client)
    assert (
        "workout_skip" not in snap["state"]
        and snap["week"][0]["proposal"]["action"] == "ask"
    )
    await capture(client, "今天没去健身，明天有时间。")
    s = await week(client)
    assert s["week"][0]["proposal"]["action"] == "rest"
    req = request(s, "move", target=s["week"][1]["date"])
    response = await client.post(ROOT + "/rolling", json=req)
    assert response.status_code == 200, response.text
    assert not response.json()["week"][0]["items"]
    assert response.json()["tomorrow"]["items"] and row.sets == 8
    assert (await client.post(ROOT + "/rolling", json=req)).status_code == 200
    assert (
        await client.post(ROOT + "/rolling", json=request(s, "rest"))
    ).status_code == 409
    assert (
        await client.post(ROOT + "/rolling", json=request(response.json(), "undo"))
    ).json()["week"][0]["items"]


async def test_limit_and_retract(client, account, db_session):
    await configure(db_session, account, 1)
    await capture(client, "最近实验太忙了，明天还要和导师开会，可能只能练半个小时。")
    snap = await week(client)
    assert snap["tomorrow"]["cap"] == 30 and snap["tomorrow"]["estimate"] <= 30
    r = await client.post(ROOT + "/rolling", json=request(snap, "accept", 1))
    assert r.status_code == 200 and r.json()["tomorrow"]["minutes"] <= 30
    restored = (
        await client.post(ROOT + "/rolling", json=request(r.json(), "undo", 1))
    ).json()
    assert restored["tomorrow"]["minutes"] == 37
    assert restored["tomorrow"]["estimate"] <= 30
    assert restored["tomorrow"]["proposal"]["action"] == "short"
    assert (
        await client.post(ROOT + "/rolling", json=request(restored, "accept", 1))
    ).status_code == 200
    await capture(client, "刚才说错了，我明天有时间，可以正常练。")
    s = await week(client)
    assert s["tomorrow"]["minutes"] <= 30 and s["tomorrow"]["restore"]
    s = (await client.post(ROOT + "/rolling", json=request(s, "undo", 1))).json()
    assert s["tomorrow"]["minutes"] == 37 and not s["tomorrow"]["override"]
    _, headers = await seed(db_session)
    assert (
        await client.post(
            ROOT + "/rolling", json=request(s, "lock", 1), headers=headers
        )
    ).status_code == 409
    assert (await client.post(ROOT + "/rolling", json=request(s, "lock", 1))).json()[
        "tomorrow"
    ]["locked"]
    assert (
        await client.post(
            ROOT + "/rolling", json=request(await week(client), "rest", 1)
        )
    ).status_code == 409


async def test_performance_and_correction(client, account):
    await capture(client, "今天特别开心，卧推60公斤本来打算做8个，最后做了13个。")
    snap = await week(client)
    assert snap["state"]["workout_performance"]["value"]["delta"] == 5
    assert "recovery_feedback" not in snap["state"]
    await capture(client, "刚才说错了，我不是做了13个，是11个。")
    assert (await week(client))["state"]["workout_performance"]["value"]["delta"] == 3
    await capture(client, "昨天卧推55公斤2组每组8次")
    d = await preview(client, "今天卧推比上次多做了五个。")
    assert len(d["events"][0]["fields"]["previous_sets"]) == 2
    await capture(client, "今天卧推60公斤1组每组13次")
    await capture(client, "刚才说错了，我不是做了13个，是11个。")
    assert (await ask(client, "最近我感觉卧推一直没什么进步，是不是计划有问题？"))[
        "history"
    ][0]["reps"] == 11


async def test_state_distinctions(client, account):
    await capture(client, "我的目标是增肌")
    await capture(client, "今天没练，出去玩了，心情特别好。")
    s = (await week(client))["state"]
    assert (
        "workout_skip" in s and "emotional_state" in s and "subjective_fatigue" not in s
    )
    await capture(client, "我今天虽然不太想练，但是练完以后感觉特别好。")
    s = (await week(client))["state"]
    assert (
        "workout_completion" in s
        and "goal_change" in s
        and s["workout_intention"]["value"]["phase"] == "before"
    )


async def test_private_report(client, account, db_session):
    await configure(db_session, account)
    assert not (await client.get(ROOT + "/trial")).json()["active"]
    snap = await week(client)
    res = await client.post(ROOT + "/rolling", json=request(snap, "trial"))
    assert res.status_code == 200
    await capture(client, "今天只有20分钟")
    for _ in range(2):
        assert (
            await client.post(ROOT + "/trial/seen", params={"day": snap["today"]})
        ).status_code == 200
    await client.post(ROOT + "/rolling", json=request(await week(client), "accept"))
    rep = await client.get(ROOT + "/trial")
    assert rep.json()["suggestions_seen"] == 1 and rep.json()["accept_rate"] == 1
    assert account not in rep.text and "分钟" not in rep.text
    _, headers = await seed(db_session)
    assert (await client.get(ROOT + "/trial", headers=headers)).json() == {
        "active": False
    }


async def test_provider_blocks_untrusted_tools_and_budget(tmp_path):
    import httpx
    import pytest
    from app.evolve.provider import Ledger, Provider

    ledger = Ledger(tmp_path / "costs.db")

    def response(req):
        return httpx.Response(
            200,
            json={
                "usage": {"prompt_tokens": 200, "completion_tokens": 30},
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "id": "x",
                                    "function": {"name": "write", "arguments": "{}"},
                                }
                            ]
                        }
                    }
                ],
            },
        )

    adapter = Provider(
        {"plan": "deepseek-flash"}, ledger, mock=httpx.MockTransport(response)
    )
    with pytest.raises(ValueError):
        await adapter.run("plan", {"source": "personal"})
    trace = await adapter.run(
        "plan", {"source": "v3_synthetic", "text": "测试", "id": "x"}, tools=True
    )
    assert trace["status"] == "fallback" and not trace["tools"]
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(tmp_path / "costs.db")) as c, c:
        c.execute("UPDATE costs SET reserved=9999999")
    assert not ledger.reserve("qwen-flash")


async def test_multiple_days_and_deleted_constraint(client, account, db_session):
    await configure(db_session, account)
    await capture(client, "昨天很累")
    assert (await week(client))["follow"]
    await capture(client, "今天很累")
    s = await week(client)
    assert "连续" in s["week"][0]["proposal"]["reason"]
    assert not s["follow"]
    await client.post(ROOT + "/rolling", json=request(s, "mute"))
    assert not (await week(client))["follow"]
    (mid,) = await capture(client, "今天只有20分钟")
    s = await week(client)
    await client.post(ROOT + "/rolling", json=request(s, "accept"))
    assert (await week(client))["week"][0]["minutes"] <= 20
    assert (
        await client.delete(ROOT + "/memories/" + mid, params={"version": 1})
    ).status_code == 204
    assert (await week(client))["week"][0]["minutes"] == 37


async def test_collision_rejected(client, account, db_session):
    item = await configure(db_session, account)
    db_session.add(
        PlannedExercise(
            plan_id=item.plan_id,
            exercise_id=item.exercise_id,
            day_of_week=(training_today() + timedelta(days=1)).isoweekday(),
            sets=4,
            reps="10",
        )
    )
    await db_session.commit()
    s = await week(client)
    assert (
        await client.post(
            ROOT + "/rolling", json=request(s, "move", target=s["tomorrow"]["date"])
        )
    ).status_code == 409
    assert not (await week(client))["history"]
