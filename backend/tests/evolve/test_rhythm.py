from datetime import timedelta

from app.models.workout import SessionExercise, WorkoutSession
from app.services.training_lifecycle import training_today

from .helpers import ROOT, ask, capture
from .test_v3 import configure, request, week


async def test_weekday_learning(client, account, db_session, monkeypatch):
    async def unexpected_call(*args, **kwargs):
        raise AssertionError("weekday answers must remain local")

    monkeypatch.setattr("app.evolve.agent31.infer", unexpected_call)
    row = await configure(db_session, account)
    question = "我一般周几训练？"

    async def record(n, sets=True):
        session = WorkoutSession(
            user_id=account,
            trained_at=training_today() - timedelta(weeks=n),
            status="completed",
        )
        db_session.add(session)
        await db_session.flush()
        db_session.add(
            SessionExercise(
                session_id=session.id,
                exercise_id=row.exercise_id,
                sets_data=[{"reps": 8}] if sets else [],
            )
        )
        await db_session.commit()

    for n in (0, 1, 1, 2):
        await record(n)
    await record(4, False)
    assert "还没有" in (await ask(client, question))["reply"]
    await record(3)
    reply = (await ask(client, question))["reply"]
    assert "周" + "一二三四五六日"[training_today().weekday()] + "（3/4 周）" in reply
    assert reply in (await client.get(ROOT + "/insights")).json()["patterns"]
    await client.post(ROOT + "/learning", json={"action": "off"})
    assert "已关闭" in (await ask(client, question))["reply"]
    await client.post(ROOT + "/learning", json={"action": "on"})
    assert "还没有" in (await ask(client, question))["reply"]


async def test_rest_day_is_not_a_training_day(client, account):
    assert (await ask(client, "我一般周几休息？"))["mode"] != "weekday_summary"


async def test_time_conflict(client, account):
    await capture(client, "我习惯晚上训练")
    assert (await week(client))["preferred"] == "晚上"
    await capture(client, "我不喜欢晚上训练")
    assert (await week(client))["preferred"] is None


async def test_check_in(client, account, db_session):
    await configure(db_session, account)
    await capture(client, "昨天很累")
    s = await week(client)
    assert s["follow"]
    for action, expected in [
        ("mute", False),
        ("resume", True),
        ("lock", False),
        ("unlock", True),
    ]:
        response = await client.post(ROOT + "/rolling", json=request(s, action))
        assert response.status_code == 200
        s = await week(client)
        assert bool(s["follow"]) == expected
    await capture(client, "今天恢复好了")
    assert not (await week(client))["follow"]


async def test_schedule_reads_memory_once(account, db_session):
    from app.evolve.rolling import schedule
    from app.models.agent import AgentMemory
    from sqlalchemy import event

    await configure(db_session, account)
    reads = []

    def observe(conn, clauseelement, *args):
        if getattr(clauseelement, "is_select", False) and any(
            t.name == AgentMemory.__tablename__
            for t in clauseelement.get_final_froms()
            if hasattr(t, "name")
        ):
            reads.append(clauseelement)

    conn = (await db_session.connection()).sync_connection
    event.listen(conn, "before_execute", observe)
    try:
        await schedule(db_session, account)
    finally:
        event.remove(conn, "before_execute", observe)
    assert len(reads) == 1
