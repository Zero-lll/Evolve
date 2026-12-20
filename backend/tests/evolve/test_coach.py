from datetime import timedelta

from app.models.profile import WeightLog
from app.services.training_lifecycle import training_today

from .helpers import ROOT, ask, capture, seed


async def test_private_runtime_across_conversations_and_forgetting(client, account):
    (mid,) = await capture(client, "我喜欢晚上训练")
    path = "/api/v1/agent/chat"
    response = await client.post(path, json={"message": "/教练 我的训练偏好是什么"})
    assert "晚上" in response.json()["reply"]
    assert (await client.delete(f"{ROOT}/memories/{mid}?version=1")).status_code == 204
    second = await client.post(path, json={"message": "/教练 我喜欢什么时候训练"})
    assert "晚上" not in second.json()["reply"]
    assert response.json()["conversation_id"] != second.json()["conversation_id"]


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


async def test_existing_training_journals_dashboard_and_privacy(client, account, db_session):
    from app.models.meal import MealItem, MealLog

    day = training_today() - timedelta(days=1)
    meal = MealLog(user_id=account, logged_at=day, meal_type="午餐")
    db_session.add_all([meal, WeightLog(user_id=account, weight_kg=65.5)])
    await db_session.flush()
    db_session.add(MealItem(meal_id=meal.id, food_name="青菜", amount_g=105, calories=20))
    await db_session.commit()
    assert "青菜" in (await ask(client, "昨天午餐吃了什么"))["reply"]
    assert "青菜" not in (await ask(client, "今天午餐吃了什么"))["reply"]
    assert "65.5" in (await ask(client, "我的体重是多少"))["reply"]
    state = (await client.get(ROOT + "/dashboard")).json()
    assert state["plan"] == "模拟计划" and state["exercises"][0]["sets"] == 4
    assert (await client.get(ROOT + "/media/iris.jpg")).headers["content-type"] == "image/jpeg"
    assert (await client.get(ROOT + "/media/secret.txt")).status_code == 404
    _, other = await seed(db_session)
    for question in ["昨天午餐吃了什么", "我的体重是多少"]:
        assert not (await ask(client, question, headers=other))["journal"]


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


async def test_plan_read_and_ten_day_lookup(client, account):
    await capture(client, "十天前卧推55公斤3组8次")
    recorded = await ask(client, "十天前卧推做了几组")
    assert recorded["history"][0]["date"] == str(training_today() - timedelta(days=10))
    result = await ask(client, "查看我的总计划")
    assert "卧推 4 组" in result["reply"]
    assert "卧推 4 组" in (await ask(client, "下一练怎么安排"))["reply"]
    assert not (await ask(client, "今天练了什么"))["history"]
