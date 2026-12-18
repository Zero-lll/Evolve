from app.models.agent import AgentMessage
from sqlalchemy import select

from .helpers import ROOT, ask, capture, items


async def test_reference_invalidation_is_scoped(client, account, db_session):
    async def private(q):
        response = await client.post(
            "/api/v1/agent/chat", json={"message": "/教练 " + q}
        )
        return response.json()["conversation_id"]

    (pref,) = await capture(client, "我喜欢晚上训练")
    a = await private("我的偏好是什么")
    await capture(client, "我的目标是力量")
    b = await private("我的目标是什么")

    async def answer(cid):
        return await db_session.scalar(
            select(AgentMessage.content).where(
                AgentMessage.conversation_id == cid, AgentMessage.role == "assistant"
            )
        )

    assert "晚上" in await answer(a)
    assert (
        await client.delete(ROOT + "/memories/" + pref + "?version=1")
    ).status_code == 204
    assert "晚上" not in await answer(a)
    assert "力量" in await answer(b)


async def test_movement_state_filter(client, account):
    await capture(client, "我今天卧推很累，深蹲很轻松")
    assert len(await items(client)) == 2
    assert "很累" not in str(await ask(client, "深蹲累吗"))
    assert "轻松" not in str(await ask(client, "卧推累吗"))
    assert "不加重" not in (await ask(client, "下一练深蹲怎么安排"))["reply"]


async def test_explicit_history_not_live(client, account):
    await capture(client, "十天前睡了四小时")
    assert "4小时" in (await ask(client, "10天前睡了多久"))["reply"]
    assert not (await ask(client, "最近睡得如何"))["evidence"]
    assert not (await ask(client, "下一练怎么安排"))["evidence"]


async def test_scope_and_combined(client, account):
    await capture(client, "我的目标是力量，我喜欢下午训练，体重65公斤")
    result = await ask(client, "目标和偏好")
    assert "力量" in result["reply"] and "下午" in result["reply"]
    other = await ask(client, "别人的体重是多少")
    assert (
        other["action"] == "refuse" and not other["journal"] and "65" not in str(other)
    )
