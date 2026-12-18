from datetime import timedelta
from uuid import uuid4
import pytest
from sqlalchemy import select
from app.evolve.patterns import frequency
from app.models.workout import WorkoutPlan, PlannedExercise
from app.services.training_lifecycle import training_today
from .helpers import ROOT, capture, seed, ask


def schedule():
    today = training_today()
    start = today - timedelta(days=today.weekday() + 28)
    return [
        start + timedelta(days=w * 7 + d)
        for w, n in enumerate([3, 4, 3, 3])
        for d in range(n)
    ]


def test_four_closed_weeks():
    days = schedule()
    stats = frequency(training_today(), days + days + [training_today()], 5)
    assert (
        stats["average"] == 3.25
        and stats["completion_pct"] == 65
        and stats["suggested"] == 3
    )
    assert not frequency(training_today(), days[:3], 5)["suggested"]


@pytest.mark.parametrize("action", ["confirm", "reject", "erase"])
async def test_weekly_adjustment(client, account, db_session, action):
    plan = await db_session.scalar(
        select(WorkoutPlan).where(WorkoutPlan.user_id == account)
    )
    plan.days_per_week = 5
    item = await db_session.scalar(
        select(PlannedExercise).where(PlannedExercise.plan_id == plan.id)
    )
    for day in range(2, 6):
        db_session.add(
            PlannedExercise(
                plan_id=plan.id,
                day_of_week=day,
                exercise_id=item.exercise_id,
                sets=4,
                reps="8",
            )
        )
    await db_session.commit()
    ids = []
    for day in schedule():
        ids.extend(await capture(client, f"{day}卧推50公斤3组8次"))
    data = (await client.get(ROOT + "/insights")).json()
    assert data["weeks"] == [3, 4, 3, 3] and data["suggested"] == 3
    assert "65%" in (await ask(client, "四周训练完成率"))["reply"]
    _, other = await seed(db_session)
    req = dict(
        keep_days=[1, 3, 5], fingerprint=data["fingerprint"], request_id=str(uuid4())
    )
    assert (
        await client.post(ROOT + "/weekly", json=req, headers=other)
    ).status_code == 409
    response = await client.post(ROOT + "/weekly", json=req)
    assert response.status_code == 200, response.text
    p = response.json()
    assert (await client.post(ROOT + "/weekly", json=req)).json()["id"] == p["id"]
    assert (await client.get(ROOT + "/dashboard")).json()["days_per_week"] == 5
    if action == "erase":
        await client.delete(ROOT + "/memories/" + ids[0] + "?version=1")
    r = await client.post(
        "/api/v1/proposals/"
        + p["id"]
        + "/"
        + ("reject" if action == "reject" else "confirm"),
        json=dict(expected_version=1, client_request_id=str(uuid4())),
    )
    assert r.status_code == (409 if action == "erase" else 200), r.text
    assert (await client.get(ROOT + "/dashboard")).json()["days_per_week"] == (
        3 if action == "confirm" else 5
    )
