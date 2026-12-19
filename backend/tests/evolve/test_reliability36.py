import asyncio

from app.evolve.execution import attributed

from .helpers import ROOT, capture, decide, preview
from .test_autoplan import save
from .test_execution import SESSIONS, body
from .test_reconcile import solve, totals
from .test_v3 import configure, week


def test_ambiguous_history():
    counts = {
        "day": {"a": {"bench": [(8, 60)]}, "b": {"bench": [(9, 65)], "run": [(1, 0)]}}
    }
    assert attributed(counts, {"a": False, "b": False}) == {
        "day": {"b": {"run": [(1, 0)]}}
    }
    assert attributed(counts, {"a": True, "b": False})["day"]["a"]["bench"] == [(8, 60)]
    assert "bench" not in attributed(counts, {"a": True, "b": True})["day"]["b"]


async def test_extra_not_credit(client, account, db_session):
    await configure(db_session, account)
    await save(client, "今天只有17分钟")
    one = "今天卧推60公斤1组8次"
    two = one.replace("1组", "2组")
    await capture(client, one)
    extra = await solve(client, two, "separate")
    assert (await decide(client, extra)).status_code == 200
    assert await totals(client) == (2, 3)

    async def score():
        return (await week(client))["history"][0]["completion"]["matched"]

    assert await score() == 1
    conflict = (await preview(client, two))["conflict"]
    assert "额外训练" in conflict["rows"][1]["label"]
    draft = await solve(client, two, "append")
    r = await decide(client, draft)
    assert r.status_code == 200 and await score() == 3
    assert await totals(client) == (2, 5)
    assert (
        await client.delete(
            ROOT + "/memories/" + r.json()["memory_ids"][0] + "?version=1"
        )
    ).status_code == 204
    assert await score() == 1


async def test_concurrent_devices(client, account, db_session):
    await configure(db_session, account)
    active = (
        await client.post(SESSIONS + "/start", json=body(await week(client)))
    ).json()
    assert active["revision"] == 0
    url = SESSIONS + "/" + active["id"]
    line = url + "/exercises/" + active["exercises"][0]["id"] + "/sets/1"

    async def write(n, v=0):
        return await client.put(
            line, json={"reps": n, "weight_kg": 60, "expected_revision": v}
        )

    replies = await asyncio.gather(write(8), write(9))
    assert sorted(r.status_code for r in replies) == [200, 409]
    n = 8 if replies[0].status_code == 200 else 9
    assert (await write(n)).json()["revision"] == 1
    assert (await client.put(line, json={"reps": 11})).status_code == 409
    assert (await client.delete(url)).status_code == 409
    assert (await write(10, 1)).json()["revision"] == 2
    assert (await write(n, 2)).json()["revision"] == 3
    assert (await write(7, 1)).status_code == 409
    assert (await client.delete(url + "?expected_revision=1")).status_code == 409
    assert (
        await client.post(url + "/finish-early?expected_revision=1")
    ).status_code == 409
    rest = {
        "actual_rest_seconds": 36,
        "event_id": "device_a_1",
        "end_reason": "workout_ended",
        "expected_revision": 3,
    }
    for _ in range(2):
        assert (await client.put(line + "/rest", json=rest)).json()["revision"] == 4

    async def finish(v, notes="done"):
        return await client.post(
            url + "/complete", json={"expected_revision": v, "notes": notes}
        )

    assert (await finish(3)).status_code == 409
    for _ in range(2):
        assert (await finish(4)).json()["revision"] == 5
    assert (await finish(4, "different")).status_code == 409
    assert await totals(client) == (1, 1)


async def test_ask_followup(client, account, db_session, monkeypatch):
    from .test_personal35 import mock_model
    from .test_personal_p0 import set_ai

    await configure(db_session, account)
    mock_model(monkeypatch, account, "Q")
    assert (await set_ai(client, True)).status_code == 200
    result, _, _ = await save(client, "今天只有14分钟")
    assert "分钟" in result["planning_question"]
    assert not (await week(client))["history"]
    mock_model(monkeypatch, account, "P")
    result, _, _ = await save(client, "明天有60分钟")
    assert result["adjustment"]["kind"] == "POSTPONE"


async def test_extra_before_plan(client, account, db_session):
    await configure(db_session, account)
    await save(client, "今天只有17分钟")
    one = "今天卧推60公斤1组8次"
    other = "今天卧推55公斤3组8次"
    draft = await preview(client, one, extra_session=True)
    assert draft["events"][0]["attribution"] == "extra"
    assert (await decide(client, draft)).status_code == 200
    snap = await week(client)
    assert snap["history"][0]["completion"]["matched"] == 0
    assert not snap["week"][0]["done"]
    assert (await preview(client, other))["conflict"]["can_plan"]
    planned = await solve(client, other, "planned")
    assert (await decide(client, planned)).status_code == 200
    assert (await week(client))["history"][0]["completion"]["matched"] == 3
    assert not (await preview(client, other))["conflict"]["can_plan"]
    progress = (await client.get(SESSIONS + "/progress")).json()
    assert progress["total_volume_kg"] == 60 * 8 + 55 * 24
    assert await totals(client) == (2, 4)
    from app.models.workout import WorkoutSession
    from sqlalchemy import select

    sessions = (
        await db_session.scalars(
            select(WorkoutSession.id).where(WorkoutSession.user_id == account)
        )
    ).all()

    async def verify(weight, reps, volume):
        details = [(await client.get(SESSIONS + "/" + sid)).json() for sid in sessions]
        assert sum(x["total_reps"] for x in details) == reps
        assert sum(x["total_volume_kg"] for x in details) == volume
        assert all(
            ex["personal_best_weight_kg"] == weight
            for x in details
            for ex in x["exercises"]
        )
        assert (await client.get(SESSIONS + "/progress")).json()[
            "total_volume_kg"
        ] == volume

    await verify(60, 32, 1800)
    add = await solve(client, "今天卧推70公斤1组6次", "append")
    response = await decide(client, add)
    assert response.status_code == 200
    await verify(70, 38, 2220)
    mid = response.json()["memory_ids"][0]
    assert (
        await client.delete(ROOT + "/memories/" + mid + "?version=1")
    ).status_code == 204
    await verify(60, 32, 1800)
    edit = await solve(client, "今天卧推45公斤1组7次", "correct")
    assert (await decide(client, edit)).status_code == 200
    await verify(55, 31, 1635)
    assert (await week(client))["history"][0]["completion"]["matched"] == 3


def test_filter_replays_both_blinds():
    import json
    from pathlib import Path

    from app.evolve import personal_ai

    root = Path(__file__).resolve().parents[3] / "experiments" / "v3_6"
    for folder in (root, root / "validation"):
        rows = json.loads((folder / "held.json").read_text())
        for i, row in enumerate(rows):
            valid = personal_ai.feasible(row["menu"])
            kinds = {v[0] for v in valid.values()}
            strategy = (
                "P"
                if kinds & {"POSTPONE", "RESCHEDULE", "SWAP"}
                else "T"
                if kinds
                else "K"
            )
            assert strategy == row["gold"]
            if row["group"] == "filtered":
                assert len(valid) == len(row["menu"])
            if not valid:
                assert not any(
                    personal_ai.allowed_choice(row["menu"], k) for k in row["menu"]
                )
            if folder != root and row["group"] == "filtered":
                result = json.loads((folder / "results" / f"{i:02d}.json").read_text())
                assert (
                    result["choice"] == row["gold"]
                    and result["served"] == personal_ai.MODEL
                )
