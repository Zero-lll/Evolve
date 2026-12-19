import json
from pathlib import Path

from app.evolve import personal_ai as ai
from app.evolve import rolling

from .helpers import ROOT, decide, preview, seed
from .test_autoplan import save
from .test_v3 import configure, request, week

PERMISSION = ROOT + "/ai-permission"


async def set_ai(client, allow, revision="none"):
    return await client.put(
        PERMISSION, json={"allow": allow, "revision": revision, "policy": ai.POLICY}
    )


async def test_explicit_revocable_account_access(
    client, account, db_session, monkeypatch
):
    monkeypatch.setattr(ai, "available", lambda: False)
    assert (await set_ai(client, True)).status_code == 409
    monkeypatch.setattr(ai, "available", lambda: True)
    assert not (await client.get(PERMISSION)).json()["allowed"]
    assert (await set_ai(client, True)).json()["allowed"]
    _, headers = await seed(db_session)
    assert not (await client.get(PERMISSION, headers=headers)).json()["allowed"]
    monkeypatch.setattr(ai, "available", lambda: False)
    assert not (await set_ai(client, False)).json()["allowed"]
    monkeypatch.setattr(ai, "available", lambda: True)
    assert (await set_ai(client, True)).status_code == 409
    assert await ai.current(db_session, account) is None


async def test_structured_only(client, account, db_session, monkeypatch):
    await configure(db_session, account, 2)
    monkeypatch.setattr(ai, "available", lambda: True)
    sent = []

    async def model(model, scope, messages, trace, **kwargs):
        sent.append(json.loads(messages[1]["content"]))
        trace.append({"served": ai.MODEL})
        return {"content": '{"choice":"C1"}'}

    monkeypatch.setattr(ai.closeai, "chat", model)
    assert (await set_ai(client, True)).status_code == 200
    r, url, body = await save(client, "后天最多能练17分钟")
    assert r["adjustment"]["source"] == "model" and r["adjustment"]["kind"] == "SHORTEN"
    assert sent[0]["C1"][1][0][:3] == [2, 17, 37]
    assert (
        "17分钟" not in str(sent)
        and account not in str(sent)
        and "卧推" not in str(sent)
    )
    assert (await client.post(url, json=body)).status_code == 200 and len(sent) == 1
    s = await week(client)
    restored = await client.post(ROOT + "/rolling", json=request(s, "undo", 2))
    assert restored.json()["week"][2]["minutes"] == 37


async def test_no_permission_no_send(client, account, db_session, monkeypatch):
    await configure(db_session, account)
    monkeypatch.setattr(ai, "available", lambda: True)

    async def deny(*a, **kw):
        raise AssertionError("unexpected provider call")

    monkeypatch.setattr(ai.closeai, "chat", deny)
    await save(client, "今天只有13分钟")
    assert (await client.post(ROOT + "/weekly/summary")).json()["mode"] == "local_rules"


async def test_revoke_before_write(client, account, db_session, monkeypatch):
    await configure(db_session, account)
    monkeypatch.setattr(ai, "available", lambda: True)
    token = (await set_ai(client, True)).json()["revision"]
    await save_without_auto(client, "今天只有17分钟")
    s = await week(client)
    await set_ai(client, False)
    import pytest
    from fastapi import HTTPException

    body = rolling.Change(
        **request(s, "candidate", candidate_id=s["candidates"][0]["id"])
    )
    with pytest.raises(HTTPException) as err:
        await rolling.apply(
            db_session, account, body, automatic="model", permission_revision=token
        )
    assert err.value.status_code == 409
    assert not (await week(client))["history"]


async def save_without_auto(client, text):
    d = await preview(client, text)
    assert (await decide(client, d)).status_code == 200
    return d


async def test_uncertain_status_private(client, account, db_session):
    d = await preview(client, "我喜欢清晨训练")
    path = ROOT + "/preview/" + d["proposal_id"] + "/status"
    assert (await client.get(path)).json()["status"] == "pending_confirmation"
    assert (await decide(client, d)).status_code == 200
    assert (await client.get(path)).json()["status"] == "applied"
    _, headers = await seed(db_session)
    assert (await client.get(path, headers=headers)).status_code == 404


async def test_wrong_choice_no_write(client, account, db_session, monkeypatch):
    await configure(db_session, account)
    monkeypatch.setattr(ai, "available", lambda: True)
    await set_ai(client, True)

    async def invalid(model, scope, messages, trace, **kwargs):
        trace.append({"served": ai.MODEL})
        return {"content": '{"choice":"C1","minutes":999}'}

    monkeypatch.setattr(ai.closeai, "chat", invalid)
    result, _, _ = await save(client, "今天最多能练18分钟")
    assert result["memory_ids"] and not (await week(client))["history"]


def test_facts():
    assert ai.render([3, 0, 2, 4], "TOTAL") == "过去四个完整周共训练 9 天。"
    assert "4 天" in ai.render([3, 0, 2, 4], "RECENT")


def test_frozen_model_decisions():
    folder = Path(__file__).resolve().parents[3] / "experiments/p0"
    for name in ("two_limits", "swap", "cannot_fit", "zero_time", "uneven", "recent"):
        row = json.loads((folder / (name + ".json")).read_text("utf8"))
        if row["answer"]:
            assert ai.render(row["input"], row["choice"]) == row["answer"]
        else:
            assert ai.allowed_choice(row["input"], row["choice"]) == row["ok"]
            if row["expected"] == "KEEP":
                assert not ai.feasible(row["input"])
            else:
                assert ai.allowed_choice(row["input"], row["expected"])


async def test_revocation_in_flight(client, account, db_session, monkeypatch):
    await configure(db_session, account)
    monkeypatch.setattr(ai, "available", lambda: True)
    await set_ai(client, True)

    async def delayed(model, scope, messages, trace, **kwargs):
        trace.append({"served": ai.MODEL})
        assert not (await set_ai(client, False)).json()["allowed"]
        return {"content": '{"choice":"C1"}'}

    monkeypatch.setattr(ai.closeai, "chat", delayed)
    r, _, _ = await save(client, "今天只有19分钟")
    assert r["memory_ids"] and "adjustment" not in r
    assert not (await week(client))["history"]


async def test_timeout_preserves_memory(client, account, db_session, monkeypatch):
    await configure(db_session, account)
    monkeypatch.setattr(ai, "available", lambda: True)
    await set_ai(client, True)

    async def timeout(*args, **kwargs):
        raise TimeoutError

    monkeypatch.setattr(ai.closeai, "chat", timeout)
    r, _, _ = await save(client, "今天只有11分钟")
    assert r["memory_ids"] and "adjustment" not in r
    assert not (await week(client))["history"]


async def test_weekly_scope_is_exactly_four_counts(
    client, account, db_session, monkeypatch
):
    monkeypatch.setattr(ai, "available", lambda: True)
    await set_ai(client, True)

    async def snapshot(*args):
        return {
            "revision": "a",
            "blocked": False,
            "state": {"completion": {"value": [4, 1, 0, 2]}},
            "events": [{"original_text": "never send"}],
        }

    monkeypatch.setattr(rolling, "schedule", snapshot)

    async def select_total(model, scope, messages, trace, **kwargs):
        assert scope == "weekly" and json.loads(messages[1]["content"]) == [4, 1, 0, 2]
        trace.append({"served": ai.MODEL})
        return {"content": '{"choice":"TOTAL"}'}

    monkeypatch.setattr(ai.closeai, "chat", select_total)
    r = await client.post(ROOT + "/weekly/summary")
    assert r.json()["output"]["answer"] == "过去四个完整周共训练 7 天。"


def test_personal_gate(monkeypatch, tmp_path):
    from types import SimpleNamespace

    monkeypatch.setattr(ai.settings, "EVOLVE_SYNTHETIC", False)
    monkeypatch.setenv("EVOLVE_MODE", "personal_llm")
    env = {"EVOLVE_LLM_ENABLED": "1", "EVOLVE_LLM_REAL_DATA_ENABLED": "0"}
    monkeypatch.setattr(ai.closeai, "config", lambda: env)
    monkeypatch.setattr(ai.closeai, "PRIVATE", tmp_path)
    monkeypatch.setattr(
        ai.closeai,
        "settings_for",
        lambda model: (env, {}, SimpleNamespace(total=1, daily=1)),
    )
    assert not ai.available()
    env["EVOLVE_LLM_REAL_DATA_ENABLED"] = "1"
    assert not ai.available()
    (tmp_path / ("closeai-probed-" + ai.MODEL)).write_text(
        ai.closeai.gate_id(ai.MODEL, {}), "utf8"
    )
    assert ai.available()
    monkeypatch.setattr(ai.settings, "EVOLVE_SYNTHETIC", True)
    assert not ai.available()
