from .helpers import ROOT, capture, seed
from .test_autoplan import save
from .test_v3 import configure, request, week


async def test_automatic_preference(client, account, db_session):
    await configure(db_session, account)
    s = await week(client)
    assert s["auto_enabled"] is None

    async def change(s, op):
        r = await client.post(ROOT + "/rolling", json=request(s, op))
        assert r.status_code == 200, r.text
        return r.json()

    off = await change(s, "auto_off")
    assert off["auto_enabled"] is False
    assert "adjustment" not in (await save(client, "今天只有10分钟"))[0]
    s = await week(client)
    assert not s["history"] and s["week"][0]["minutes"] == 37
    assert (await change(s, "auto_on"))["auto_enabled"] is True
    assert not (await week(client))["history"]


async def test_search_is_private_and_literal(client, account, db_session):
    await capture(client, "我喜欢晚上训练")
    await capture(client, "今天只有10分钟")
    _, headers = await seed(db_session)

    async def search(q, **kw):
        r = await client.post(ROOT + "/memories/search", json={"keyword": q}, **kw)
        assert r.status_code == 200, r.text
        return r.json()

    assert len(await search("晚上")) == 1
    assert not await search("%")
    assert not await search("晚上", headers=headers)
    assert (
        await client.post(ROOT + "/memories/search", json={"keyword": "  "})
    ).status_code == 422


def test_unconfirmed_day_is_not_bundled():
    from app.evolve.autoplan import eligible

    def day(key):
        return {
            "date": key,
            "done": False,
            "locked": False,
            "override": None,
            "restore": False,
            "proposal": {"action": "short", "evidence": [key]},
        }

    batch = {
        "action_type": "SHORTEN",
        "day": "a",
        "affected_dates": ["a", "b"],
        "evidence_ids": ["a", "b"],
        "original_plan": {"a": [2], "b": [2]},
        "proposed_plan": {"a": [1], "b": [1]},
    }
    s = {
        "blocked": False,
        "base": True,
        "week": [day("a"), day("b")],
        "events": [],
        "candidates": [batch],
    }
    assert eligible(s, ["b"]) == []
    assert eligible(s, ["a", "b"]) == [batch]
