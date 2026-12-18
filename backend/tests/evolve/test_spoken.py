"""Chinese challenge variants outside the public examples."""

import pytest
from .helpers import ROOT, ask, capture, decide, items, preview, seed


async def test_variable_sets_then_spoken_correction_and_undo(client, account):
    await capture(client, "昨天卧推50公斤3组，前两组各7次，最后一组5次")
    row = (await ask(client, "上次卧推"))["history"][0]
    assert row["reps"] == 19 and row["volume_kg"] == 950
    d = await preview(client, "刚才说错了，不是50公斤，是52公斤")
    assert d["events"][0]["operation"] == "UPDATE"
    assert (await decide(client, d)).status_code == 200
    assert (await ask(client, "上次卧推"))["history"][0]["volume_kg"] == 988
    d = await preview(client, "刚才那条记录帮我撤销")
    assert d["events"][0]["operation"] == "DELETE" and len(await items(client)) == 1
    await decide(client, d, "reject")
    assert len(await items(client)) == 1
    draft = await preview(client, "撤销刚才那条记录")
    assert (await decide(client, draft)).json()["deleted_ids"]
    assert not await items(client) and not (await ask(client, "上次卧推"))["history"]


async def test_references_are_private_and_ambiguous_undo_blocks(
    client, account, db_session
):
    await capture(client, "昨天深蹲75公斤3组6次")
    d = await preview(client, "今天跟上次一样，不过少做了一组")
    assert d["events"][0]["fields"]["sets"] == 2
    assert (await decide(client, d)).status_code == 200
    assert (await ask(client, "上次深蹲"))["history"][0]["reps"] == 12
    await capture(client, "今天卧推很累，但是深蹲很轻松")
    assert not (await preview(client, "撤销刚才那条记录"))["proposal_id"]
    _, headers = await seed(db_session)
    assert not (
        await client.post(
            ROOT + "/preview",
            json={"text": "今天跟上次一样，少做一组"},
            headers=headers,
        )
    ).json()["proposal_id"]


@pytest.mark.parametrize(
    "text",
    [
        "他今天卧推60公斤4组8次",
        "我没有练卧推55公斤3组6次",
        "深蹲80公斤4组前三组8个最后一组0次",
        "我卧推75公斤四组，前两组八个，最后一组六次",
        "卧推60公斤3组6次，不要保存",
        "刚才说错了，不是60公斤，是65公斤",
        "今天跟上次一样，不过少做一组",
    ],
)
async def test_ambiguous_does_not_write(client, account, text):
    assert not (await preview(client, text))["proposal_id"]
    assert not await items(client)


async def test_goal_preference_and_short_states(client, account):
    await capture(client, "我的目标是增肌")
    await capture(client, "最近不想增肌了，准备开始减脂")
    await capture(client, "以前不喜欢跑步，现在可以接受了")
    await capture(client, "昨晚只睡了五小时，但今天精神还可以")
    data = {x["topic"]: x for x in await items(client)}
    assert data["goal"]["version"] == 2 and "增肌" not in data["goal"]["evidence"]
    assert data["sleep"]["fields"]["hours"] == 5 and data["energy"]["valid_until"]
    assert data["preference"]["fields"]["stance"] == "接受"
