from datetime import timedelta

from app.evolve import agent31, fragments, selection
from app.models.workout import PlannedExercise
from app.services.training_lifecycle import training_today

from .helpers import ROOT, capture
from .test_v3 import configure, request, week


async def test_joint_change(client, account, db_session):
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
    await capture(client, "今天只有15分钟，后天也只有13分钟")
    s = await week(client)
    dates = [s["week"][i]["date"] for i in [0, 2]]
    c = next(
        c
        for c in s["candidates"]
        if c["action_type"] == "SHORTEN" and c["affected_dates"] == dates
    )
    assert len(c["evidence_ids"]) >= 2
    r = await client.post(
        ROOT + "/rolling", json=request(s, "candidate", candidate_id=c["id"])
    )
    assert r.status_code == 200, r.text
    after = r.json()
    assert (
        0 < after["week"][0]["minutes"] <= 15 and 0 < after["week"][2]["minutes"] <= 13
    )
    assert (
        await client.post(
            ROOT + "/rolling", json=request(s, "candidate", candidate_id=c["id"])
        )
    ).status_code == 409
    restored = (
        await client.post(ROOT + "/rolling", json=request(after, "undo"))
    ).json()
    assert all(restored["week"][i]["minutes"] == 37 for i in (0, 2))
    locked = (
        await client.post(ROOT + "/rolling", json=request(restored, "lock", 2))
    ).json()
    assert not any(dates[1] in c["affected_dates"] for c in locked["candidates"])


async def test_menu_boundary(monkeypatch):
    responses = iter(
        [
            '{"choice":"C9"}',
            '{"choice":"C1","sets":8}',
            '{"choice":"KEEP"}',
            '{"choice":"C2"}',
            '{"choice":"C1"}',
        ]
    )

    async def chat(model, task, messages, trace, **kwargs):
        trace.append({"status": "ok"})
        return {"content": next(responses)}

    monkeypatch.setattr(selection.closeai, "chat", chat)
    s = {"today": "2026-12-01", "candidates": []}

    async def call():
        return await selection.choose("mock", "今天只有15分钟", s, [], "test")

    assert await call() is None
    for action in ("SWAP", "SHORTEN"):
        s["candidates"].append(
            {
                "action_type": action,
                "day": s["today"],
                "reason": "待确认",
                "original_plan": {},
                "proposed_plan": {},
                "evidence_ids": [],
                "affected_dates": [s["today"]],
            }
        )
    for _ in range(4):
        assert await call() is None
    assert await call() == s["candidates"][0]


def test_bound_facts():
    facts = {
        "weeks": [1, 2, 0, 1],
        "performance": [{"exercise": "卧推", "first_kg": 48, "latest_kg": 59}],
    }
    answer, refs = agent31.record_summary("复盘", "", facts)
    assert "1、2、0、1" in answer and "首次记录 48 公斤，最近 59 公斤" in answer
    assert refs == ["weeks", "performance"]
    assert "卧推" not in agent31.record_summary("教练", "深蹲进步了吗", facts)[0]


def test_scope():
    day = training_today()
    for text in [
        "今天不止15分钟",
        "今天至少有30分钟",
        "今天已经练了30分钟",
        "不是我只有30分钟",
    ]:
        assert not any(
            e["topic"] == "available_time" for e in fragments.signals(text, day)
        )
    assert fragments.signals("明天不用改计划", day)[0]["fields"]["no_adjust"]
