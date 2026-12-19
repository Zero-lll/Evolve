from app.evolve import agent31, rolling

from .helpers import ROOT, capture, preview
from .test_v3 import configure, request, week


async def save(client, text):
    d = await preview(client, text)
    assert d["proposal_id"], d
    url = ROOT + f"/preview/{d['proposal_id']}/decision"
    payload = {
        "action": "confirm",
        "expected_version": d["version"],
        "auto_adjust": True,
    }
    r = await client.post(url, json=payload)
    assert r.status_code == 200, r.text
    return r.json(), url, payload


async def test_autoplan_undo_retry(client, account, db_session):
    row = await configure(db_session, account, 1)
    result, url, payload = await save(client, "明天只有15分钟")
    assert result["adjustment"]["source"] == "local"
    s = await week(client)
    assert 0 < s["tomorrow"]["minutes"] <= 15 and row.sets == 8
    assert s["history"][0]["automatic"] == "local"
    assert result["memory_ids"][0] in s["history"][0]["evidence"]
    assert (
        await client.post(ROOT + "/rolling", json=request(s, "undo", 1))
    ).status_code == 200
    assert (await client.post(url, json=payload)).status_code == 200
    assert (await week(client))["tomorrow"]["minutes"] == 37


async def test_past_memory_move(client, account, db_session):
    await configure(db_session, account)
    await capture(client, "明天有时间")
    r, _, _ = await save(client, "今天没去健身")
    assert r["adjustment"]["kind"] == "POSTPONE"
    s = await week(client)
    assert not s["week"][0]["items"] and s["tomorrow"]["minutes"] == 37


async def test_later_availability(client, account, db_session):
    await configure(db_session, account)
    r, _, _ = await save(client, "今天没去健身")
    assert "adjustment" not in r
    r, _, _ = await save(client, "明天有时间")
    assert r["adjustment"]["kind"] == "POSTPONE"
    assert len((await week(client))["history"][0]["evidence"]) == 2


async def test_no_uncertain_edit(client, account, db_session):
    await configure(db_session, account)
    assert "adjustment" not in (await save(client, "今天不想练了，好累啊"))[0]
    s = await week(client)
    assert not s["history"]
    await client.post(ROOT + "/rolling", json=request(s, "lock"))
    assert "adjustment" not in (await save(client, "今天只有10分钟"))[0]
    assert not (await week(client))["history"]


async def test_model_edit(client, account, db_session, monkeypatch):
    await configure(db_session, account)

    async def choose(db, uid, pid):
        s = await rolling.schedule(db, uid)
        return s, {
            "output": {
                "choice": next(
                    c["id"] for c in s["candidates"] if c["action_type"] == "SHORTEN"
                )
            }
        }

    monkeypatch.setattr(agent31, "confirmed", choose)
    r, _, _ = await save(client, "今天只有15分钟")
    assert r["adjustment"]["source"] == "model"
    assert (await week(client))["week"][0]["minutes"] <= 15


async def test_invalid_choice(client, account, db_session, monkeypatch):
    await configure(db_session, account)

    async def choose(db, uid, pid):
        return await rolling.schedule(db, uid), {"output": {"choice": "made-up"}}

    monkeypatch.setattr(agent31, "confirmed", choose)
    assert "adjustment" not in (await save(client, "今天只有15分钟"))[0]
    assert not (await week(client))["history"]
