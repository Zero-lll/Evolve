from datetime import timedelta

from sqlalchemy import select

from app.config import settings
from app.evolve.memory import now
from app.models.agent import AgentMemory
from app.models.profile import WeightLog
from app.services.training_lifecycle import training_today

from .helpers import ROOT, ask, capture, decide, items, preview, seed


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
            await db_session.scalar(select(AgentMemory.embedding).where(AgentMemory.id == new))
        ) is not None
    (row,) = await items(client)
    assert row["version"] == 2 and row["replaces_id"] == old
    assert (await client.delete(f"{ROOT}/memories/{new}?version=1")).status_code == 409
    assert (await client.delete(f"{ROOT}/memories/{new}?version=2")).status_code == 204
    assert not (await ask(client, "喜欢几点运动"))["evidence"]
    for data, vector in await db_session.execute(
        select(AgentMemory.value_data, AgentMemory.embedding).where(AgentMemory.user_id == account)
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
    assert (await client.delete(f"{ROOT}/memories/{repaired}?version=2")).status_code == 204
    assert (await items(client))[0]["memory_id"] == squat
    assert (await ask(client, "上次深蹲"))["history"][0]["volume_kg"] == 1200


async def test_state_and_preference_expiry(client, account, db_session):
    await capture(client, "今天不想练腿，我习惯先热身，我的目标是增肌，体重140斤")
    assert (
        await db_session.scalar(select(WeightLog.weight_kg).where(WeightLog.user_id == account))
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


async def test_no_cross_user_vector_recall(client, account, db_session):
    await capture(client, "我的目标是增加力量")
    _, other = await seed(db_session)
    await capture(client, "我习惯先热身")
    draft = await client.post(ROOT + "/preview", headers=other, json={"text": "我的目标是减脂"})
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
