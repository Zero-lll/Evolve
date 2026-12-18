"""Synthetic accounts, local PostgreSQL only. No provider calls or real health data."""

import asyncio
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models.agent import AgentMemory, AgentProposal
from app.models.exercise import Exercise
from app.models.profile import UserProfile, WeightLog
from app.models.user import User
from app.models.workout import PlannedExercise, WorkoutPlan, WorkoutSession
from app.services.auth import create_access_token
from app.services.evolve_memory import now
from app.services.training_lifecycle import training_today

ROOT = "/api/v1/evolve"
SAMPLE = "今天卧推60公斤做了四组，每组八个，最后一组特别吃力，昨天也没睡好。"


async def seed(db):
    uid = str(uuid4())
    db.add(User(id=uid, email=uid + "@example.org", password_hash="disabled"))
    await db.flush()
    profile = UserProfile(
        user_id=uid,
        training_location="gym",
        experience_level="intermediate",
        injuries=[],
        chronic_conditions=[],
        onboarding_completed=True,
    )
    plan = WorkoutPlan(user_id=uid, name="模拟计划", days_per_week=1)
    db.add_all([profile, plan])
    await db.flush()
    for i, name in enumerate(["卧推", "深蹲"]):
        ex = await db.scalar(
            select(Exercise).where(
                Exercise.name_zh == name, Exercise.owner_id.is_(None)
            )
        )
        if not ex:
            ex = Exercise(
                name_zh=name, name_en=name, difficulty="初级", category="力量"
            )
            db.add(ex)
            await db.flush()
        elif not ex.is_active:
            # The shared test catalog may be left retired by an earlier scenario.
            ex.is_active = True
            await db.flush()
        if not i:
            db.add(
                PlannedExercise(
                    plan_id=plan.id, exercise_id=ex.id, sets=4, reps="8", day_of_week=1
                )
            )
    await db.commit()
    return uid, {"Authorization": "Bearer " + create_access_token(uid)}


@pytest.fixture
async def account(db_session, client, monkeypatch):
    monkeypatch.setattr(settings, "EVOLVE_PLAN_PROPOSALS", True)
    uid, headers = await seed(db_session)
    client.headers.update(headers)
    return uid


async def preview(client, text, **kw):
    r = await client.post(ROOT + "/preview", json={"text": text, **kw})
    assert r.status_code == 200, r.text
    return r.json()


async def decide(client, draft, action="confirm", **kw):
    return await client.post(
        ROOT + f"/preview/{draft['proposal_id']}/decision",
        json={"action": action, "expected_version": draft["version"]},
        **kw,
    )


async def capture(client, text, **kw):
    draft = await preview(client, text, **kw)
    assert draft["proposal_id"], draft
    r = await decide(client, draft)
    assert r.status_code == 200, r.text
    return r.json()["memory_ids"]


async def ask(client, question, propose=False, **kw):
    r = await client.post(
        ROOT + "/coach", json={"question": question, "propose": propose}, **kw
    )
    assert r.status_code == 200, r.text
    return r.json()


async def items(client, **kw):
    return (await client.get(ROOT + "/memories", **kw)).json()


async def test_atomic_multi_event_and_concurrent_retry(client, account, db_session):
    draft = await preview(client, SAMPLE, source="voice_edited")
    assert [x["topic"] for x in draft["events"]] == ["workout", "effort", "sleep"]
    assert draft["events"][-1]["date"] == str(training_today() - timedelta(days=1))
    assert not await items(client)
    count = (
        select(func.count())
        .select_from(WorkoutSession)
        .where(WorkoutSession.user_id == account)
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
    assert (
        await db_session.get(AgentProposal, draft["proposal_id"])
    ).payload_data == {}


async def test_ownership(client, account, db_session):
    _, other = await seed(db_session)
    draft = await preview(client, "我喜欢晚上训练")
    assert (await decide(client, draft, headers=other)).status_code == 404
    mid = (await decide(client, draft)).json()["memory_ids"][0]
    assert not await items(client, headers=other)
    assert not (await ask(client, "我的偏好", headers=other))["evidence"]
    assert (
        await client.delete(f"{ROOT}/memories/{mid}?version=1", headers=other)
    ).status_code == 404
    r = await client.post(
        ROOT + "/preview",
        json={"text": "喜欢中午训练", "replace_id": mid},
        headers=other,
    )
    assert r.status_code == 404
    assert (
        await client.post(
            ROOT + "/coach",
            json={"question": "偏好", "user_id": account},
            headers=other,
        )
    ).status_code == 422


async def test_replacement_deletion_and_hybrid(client, account, db_session):
    (old,) = await capture(client, "我喜欢早晨训练")
    (new,) = await capture(client, "我喜欢晚上训练")
    result = await ask(client, "我的偏好是什么")
    assert "晚上" in result["reply"] and "早晨" not in str(result)
    if settings.EVOLVE_MODELS:
        assert result["mode"] == "hybrid"
        assert (
            await db_session.scalar(
                select(AgentMemory.embedding).where(AgentMemory.id == new)
            )
        ) is not None
    (row,) = await items(client)
    assert row["version"] == 2 and row["replaces_id"] == old
    assert (await client.delete(f"{ROOT}/memories/{new}?version=1")).status_code == 409
    assert (await client.delete(f"{ROOT}/memories/{new}?version=2")).status_code == 204
    assert not (await ask(client, "喜欢几点运动"))["evidence"]
    for data, vector in await db_session.execute(
        select(AgentMemory.value_data, AgentMemory.embedding).where(
            AgentMemory.user_id == account
        )
    ):
        assert not data and vector is None


async def test_history_repair_keeps_other_exercise(client, account):
    bench, squat = await capture(client, "昨天卧推120斤4组每组8次，深蹲80kg3组每组5次")
    (repaired,) = await capture(client, "卧推65公斤4组每组8次", replace_id=bench)
    h = (await ask(client, "上次卧推"))["history"]
    assert (
        len(h) == 1
        and h[0]["max_weight_kg"] == 65
        and h[0]["date"] == str(training_today() - timedelta(days=1))
    )
    assert (
        await client.delete(f"{ROOT}/memories/{repaired}?version=2")
    ).status_code == 204
    assert (await items(client))[0]["memory_id"] == squat
    assert (await ask(client, "上次深蹲"))["history"][0]["volume_kg"] == 1200


async def test_state_and_preference_expiry(client, account, db_session):
    await capture(client, "今天不想练腿，我习惯先热身，我的目标是增肌，体重140斤")
    assert (
        await db_session.scalar(
            select(WeightLog.weight_kg).where(WeightLog.user_id == account)
        )
        == 70
    )
    assert not (await ask(client, "我喜欢练什么"))["evidence"]
    rows = await items(client)
    assert {r["kind"] for r in rows} == {"procedural", "semantic", "episodic"}
    state = next(x for x in rows if x["topic"] == "state")
    row = await db_session.get(AgentMemory, state["memory_id"])
    row.valid_until = now() - timedelta(seconds=1)
    await db_session.commit()
    assert len(await items(client)) == 3
    assert "练腿" not in str(await ask(client, "下一练怎么安排"))
    assert "增肌" in (await ask(client, "我之前的目标"))["reply"]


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
        assert (
            await client.delete(f"{ROOT}/memories/{ids[-1]}?version=1")
        ).status_code == 204
        assert not (await ask(client, "下一练怎么调整"))["reflection"]
    if action == "expire":
        memory = await db_session.get(AgentMemory, ids[-1])
        memory.valid_until = now() - timedelta(minutes=1)
        await db_session.commit()
    path = f"/api/v1/proposals/{prop['id']}/" + (
        "reject" if action == "reject" else "confirm"
    )
    response = await client.post(
        path, json={"expected_version": 1, "client_request_id": str(uuid4())}
    )
    if action in ("erase", "expire"):
        assert response.status_code == 409, response.text
    else:
        assert response.status_code == 200, response.text
        assert any(m["fields"].get("decision") == action for m in await items(client))
    assert await db_session.scalar(q) == (3 if action == "confirm" else 4)


async def test_asr(client, account):
    assert (
        await client.post(
            ROOT + "/transcribe", content=b"fake", headers={"content-type": "audio/wav"}
        )
    ).status_code == 422
    if settings.EVOLVE_MODELS:
        data = next(
            Path(settings.EVOLVE_MODELS).glob("sherpa*/test_wavs/0.wav")
        ).read_bytes()
        r = await client.post(
            ROOT + "/transcribe", content=data, headers={"content-type": "audio/wav"}
        )
        assert "介绍" in r.json()["text"]
        assert not await items(client)


async def test_private_runtime_across_conversations_and_forgetting(client, account):
    (mid,) = await capture(client, "我喜欢晚上训练")
    path = "/api/v1/agent/chat"
    response = await client.post(path, json={"message": "/教练 我的训练偏好是什么"})
    assert "晚上" in response.json()["reply"]
    assert (await client.delete(f"{ROOT}/memories/{mid}?version=1")).status_code == 204
    second = await client.post(path, json={"message": "/教练 我喜欢什么时候训练"})
    assert "晚上" not in second.json()["reply"]
    assert response.json()["conversation_id"] != second.json()["conversation_id"]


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


async def test_feedback_suppresses_repeated_reduction(client, account):
    await capture(client, SAMPLE)
    proposal = (await ask(client, "下一练卧推怎么调整", True))["proposal"]
    path = f"/api/v1/proposals/{proposal['id']}/confirm"
    r = await client.post(
        path, json={"expected_version": 1, "client_request_id": str(uuid4())}
    )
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


async def test_no_cross_user_vector_recall(client, account, db_session):
    await capture(client, "我的目标是增加力量")
    _, other = await seed(db_session)
    await capture(client, "我习惯先热身")
    draft = await client.post(
        ROOT + "/preview", headers=other, json={"text": "我的目标是减脂"}
    )
    assert (await decide(client, draft.json(), headers=other)).status_code == 200
    for q in ["我还记得什么", "我想变瘦", "我的目标", "下一练怎么安排"]:
        assert "减脂" not in str(await ask(client, q))
        assert "增加力量" not in str(await ask(client, q, headers=other))


async def test_non_owner_and_stale_question(client, account):
    assert not (await preview(client, "朋友今天卧推60公斤4组8次"))["proposal_id"]
    await capture(client, "我喜欢晚上训练")
    result = await ask(client, "我喜欢什么时间训练")
    assert "晚上" in result["reply"]
    assert not (await ask(client, "我住在哪座城市"))["evidence"]


async def test_verbatim_note_does_not_invent_training_or_preference(
    client, account, db_session
):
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


async def test_scoped_followup_and_forgetting(client, account, db_session):
    await capture(client, "三天前卧推50公斤3组6次")
    await capture(client, "昨天深蹲80公斤3组4次")
    (mid,) = await capture(client, "今天卧推55公斤3组6次")
    latest = (await ask(client, "上次卧推"))["history"][0]
    query = {
        "question": "再上一次呢",
        "reference_session_id": latest["session_id"],
        "reference_exercise_id": latest["exercise_id"],
    }
    response = await client.post(ROOT + "/coach", json=query)
    assert response.json()["history"][0]["max_weight_kg"] == 50
    _, other = await seed(db_session)
    assert (await client.post(ROOT + "/coach", json=query, headers=other)).json()[
        "action"
    ] == "clarify"
    assert (await client.delete(f"{ROOT}/memories/{mid}?version=1")).status_code == 204
    assert not (await client.post(ROOT + "/coach", json=query)).json()["history"]


async def test_existing_reploop_journals_dashboard_and_privacy(
    client, account, db_session
):
    from app.models.meal import MealItem, MealLog

    day = training_today() - timedelta(days=1)
    meal = MealLog(user_id=account, logged_at=day, meal_type="午餐")
    db_session.add_all([meal, WeightLog(user_id=account, weight_kg=65.5)])
    await db_session.flush()
    db_session.add(
        MealItem(meal_id=meal.id, food_name="青菜", amount_g=105, calories=20)
    )
    await db_session.commit()
    assert "青菜" in (await ask(client, "昨天午餐吃了什么"))["reply"]
    assert "青菜" not in (await ask(client, "今天午餐吃了什么"))["reply"]
    assert "65.5" in (await ask(client, "我的体重是多少"))["reply"]
    state = (await client.get(ROOT + "/dashboard")).json()
    assert state["plan"] == "模拟计划" and state["exercises"][0]["sets"] == 4
    assert (await client.get(ROOT + "/media/iris.jpg")).headers[
        "content-type"
    ] == "image/jpeg"
    assert (await client.get(ROOT + "/media/secret.txt")).status_code == 404
    _, other = await seed(db_session)
    for question in ["昨天午餐吃了什么", "我的体重是多少"]:
        assert not (await ask(client, question, headers=other))["journal"]


async def test_decision_survives_unrelated_notes(client, account):
    await capture(client, "我喜欢晚上训练，我喜欢在家里训练，我习惯先热身")
    await capture(client, SAMPLE)
    result = await ask(client, "下一练卧推怎么调整", True)
    assert all(x in result["reply"] for x in ["晚上", "家里", "热身"])
    path = f"/api/v1/proposals/{result['proposal']['id']}/confirm"
    assert (
        await client.post(
            path, json={"expected_version": 1, "client_request_id": str(uuid4())}
        )
    ).status_code == 200
    await capture(client, "下次带个水杯", as_note=True)
    assert not (await ask(client, "下一练卧推怎么调整", True))["proposal"]


async def test_agent_auto_private_and_conversation_scope(client, account):
    await capture(client, "我喜欢傍晚训练，昨天卧推50公斤3组5次，今天卧推60公斤4组5次")
    url = "/api/v1/agent/chat"
    first = await client.post(url, json={"message": "还记得我的训练偏好吗"})
    assert "傍晚" in first.json()["reply"]
    second = await client.post(url, json={"message": "/教练 上次卧推"})
    assert "60 kg" in second.json()["reply"]
    follow = {"message": "/教练 再上一次呢"}
    other = await client.post(url, json=follow)
    assert "50 kg" not in other.json()["reply"]
    follow["conversation_id"] = second.json()["conversation_id"]
    assert "50 kg" in (await client.post(url, json=follow)).json()["reply"]


async def test_completed_reploop_feedback_is_rechecked(client, account, db_session):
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
        await client.post(
            path, json={"expected_version": 1, "client_request_id": str(uuid4())}
        )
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


async def test_plan_read_and_ten_day_lookup(client, account):
    await capture(client, "十天前卧推55公斤3组8次")
    recorded = await ask(client, "十天前卧推做了几组")
    assert recorded["history"][0]["date"] == str(training_today() - timedelta(days=10))
    result = await ask(client, "查看我的总计划")
    assert "卧推 4 组" in result["reply"]
    assert "卧推 4 组" in (await ask(client, "下一练怎么安排"))["reply"]
    assert not (await ask(client, "今天练了什么"))["history"]


async def test_edit_next_week_preserves_original_relative_date(
    client, account, monkeypatch
):
    today = training_today()
    (mid,) = await capture(client, "昨天卧推60公斤4组8次")
    monkeypatch.setattr(
        "app.services.evolve_memory.training_today", lambda: today + timedelta(days=7)
    )
    draft = await preview(client, "昨天卧推62.5公斤3组8次", replace_id=mid)
    assert draft["events"][0]["date"] == str(today - timedelta(days=1))
    assert (await decide(client, draft)).status_code == 200
    assert (await ask(client, "昨天卧推做了几组"))["history"][0]["sets"] == 3
    (new,) = await items(client)
    changed = await preview(
        client, f"{today}卧推65公斤3组8次", replace_id=new["memory_id"]
    )
    assert changed["events"][0]["date"] == str(today)
