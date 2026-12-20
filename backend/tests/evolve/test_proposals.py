from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.evolve.memory import now
from app.models.agent import AgentMemory
from app.models.workout import PlannedExercise, WorkoutPlan, WorkoutSession
from app.services.training_lifecycle import training_today

from .helpers import ROOT, SAMPLE, ask, capture, items


@pytest.mark.parametrize("action", ["confirm", "reject", "erase", "expire"])
async def test_coach_proposal(client, account, db_session, action):
    ids = await capture(client, SAMPLE)
    assert (await ask(client, "胸口痛，还能练吗", True))["action"] == "safe_stop"
    result = await ask(client, "下一练卧推怎么调整", True)
    assert result["reflection"]["status"] == "unverified"
    prop = result["proposal"]
    q = (
        select(PlannedExercise.sets)
        .join(WorkoutPlan)
        .where(WorkoutPlan.user_id == account, WorkoutPlan.is_active)
    )
    assert await db_session.scalar(q) == 4
    if action == "erase":
        assert (await client.delete(f"{ROOT}/memories/{ids[-1]}?version=1")).status_code == 204
        assert not (await ask(client, "下一练怎么调整"))["reflection"]
    if action == "expire":
        memory = await db_session.get(AgentMemory, ids[-1])
        memory.valid_until = now() - timedelta(minutes=1)
        await db_session.commit()
    path = f"/api/v1/proposals/{prop['id']}/" + ("reject" if action == "reject" else "confirm")
    response = await client.post(
        path, json={"expected_version": 1, "client_request_id": str(uuid4())}
    )
    if action in ("erase", "expire"):
        assert response.status_code == 409, response.text
    else:
        assert response.status_code == 200, response.text
        assert any(m["fields"].get("decision") == action for m in await items(client))
    assert await db_session.scalar(q) == (3 if action == "confirm" else 4)


async def test_feedback_suppresses_repeated_reduction(client, account):
    await capture(client, SAMPLE)
    proposal = (await ask(client, "下一练卧推怎么调整", True))["proposal"]
    path = f"/api/v1/proposals/{proposal['id']}/confirm"
    r = await client.post(path, json={"expected_version": 1, "client_request_id": str(uuid4())})
    assert r.status_code == 200
    assert not (await ask(client, "下一练卧推怎么调整", True))["proposal"]


async def test_scope_and_exact_date_correction(client, account):
    await capture(client, "昨天卧推60kg4组8次，深蹲80公斤3组5次")
    bench = next(m for m in await items(client) if m["fields"]["exercise"] == "卧推")
    await capture(client, "卧推62公斤4组8次", replace_id=bench["memory_id"])
    assert len({m["session_id"] for m in await items(client)}) == 1
    await capture(client, "今天不想练腿，昨晚没睡好")
    assert not (await ask(client, "下一练怎么安排", True))["proposal"]
    assert not (await ask(client, "不要调整", True))["proposal"]


async def test_lbs_and_recovery_order(client, account):
    await capture(client, "卧推100磅4组8次")
    assert (await ask(client, "上次卧推"))["history"][0]["max_weight_kg"] == 45.36
    await capture(client, "昨天没睡好，今天睡得很好")
    assert not (await ask(client, "下一练怎么安排", True))["proposal"]


async def test_decision_survives_unrelated_notes(client, account):
    await capture(client, "我喜欢晚上训练，我喜欢在家里训练，我习惯先热身")
    await capture(client, SAMPLE)
    result = await ask(client, "下一练卧推怎么调整", True)
    assert all(x in result["reply"] for x in ["晚上", "家里", "热身"])
    path = f"/api/v1/proposals/{result['proposal']['id']}/confirm"
    assert (
        await client.post(path, json={"expected_version": 1, "client_request_id": str(uuid4())})
    ).status_code == 200
    await capture(client, "下次带个水杯", as_note=True)
    assert not (await ask(client, "下一练卧推怎么调整", True))["proposal"]


async def test_completed_training_feedback_is_rechecked(client, account, db_session):
    session = WorkoutSession(
        user_id=account,
        trained_at=training_today(),
        status="completed",
        completed_at=now(),
        feedback_data={"difficulty_feedback": "too_hard", "pain_level": 0},
    )
    db_session.add(session)
    await db_session.commit()
    response = await ask(client, "下一练卧推怎么安排", True)
    assert response["proposal"] and response["journal"][0]["id"] == session.id
    assert not response["evidence"]
    pid = response["proposal"]["id"]
    assert (await client.get(ROOT + "/dashboard")).json()["pending"] == pid
    session.feedback_data = {"difficulty_feedback": "just_right", "pain_level": 0}
    await db_session.commit()
    after = await client.post(
        f"/api/v1/proposals/{pid}/confirm",
        json={"expected_version": 1, "client_request_id": str(uuid4())},
    )
    assert after.status_code == 409
    assert (await client.get(ROOT + "/dashboard")).json()["exercises"][0]["sets"] == 4
    session.feedback_data = {"pain_level": 2}
    await db_session.commit()
    assert (await ask(client, "下一练怎么安排", True))["action"] == "safe_stop"


async def test_execution_comparison_respects_correction_and_removal(client, account):
    await capture(client, "昨天没睡好")
    proposal = (await ask(client, "下一练卧推怎么调整", True))["proposal"]
    path = f"/api/v1/proposals/{proposal['id']}/confirm"
    assert (
        await client.post(path, json={"expected_version": 1, "client_request_id": str(uuid4())})
    ).status_code == 200
    ids = await capture(client, "今天卧推55公斤2组8次，最后一组很吃力")
    result = await ask(client, "下一练卧推怎么调整", True)
    assert not result["proposal"] and result["action"] == "clarify"
    assert result["journal"][-1]["sets"] == 2 and "计划为 3 组" in result["reply"]
    (new,) = await capture(client, "卧推55公斤3组8次", replace_id=ids[0])
    assert (await ask(client, "下一练卧推怎么调整"))["journal"][-1]["sets"] == 3
    assert (await client.delete(f"{ROOT}/memories/{new}?version=2")).status_code == 204
    after = await ask(client, "下一练卧推怎么调整", True)
    assert not after["journal"] and not after["proposal"]
