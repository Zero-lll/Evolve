"""Resolve narrowly specified references only against confirmed, owner-scoped events."""

import re
from copy import deepcopy
from datetime import timedelta

from sqlalchemy import select

from app.evolve.extraction import MASS, kg, normalize
from app.models.agent import AgentMemory as Memory


def repetitions(fields):
    return fields.get("reps_by_set") or [fields["reps"]] * fields["sets"]


def actual_sets(fields):
    from app.schemas.workout import SetData

    return [SetData(weight_kg=fields["weight_kg"], reps=n) for n in repetitions(fields)]


async def resolve(db, uid, body, moment, today, scope):
    """Return (events, blockers, previous) or None for ordinary text."""
    if body.as_note or body.replace_id:
        return None
    s = normalize(body.text).rstrip("。!")
    correction = re.fullmatch(
        r"(?:刚才|刚刚|我)?(?:说错了?|记错了?)?[,]?不是(\d+(?:\.\d+)?(?:公斤|千克|kg|斤|磅)),?(?:应该)?是(\d+(?:\.\d+)?(?:公斤|千克|kg|斤|磅))",
        s,
        re.IGNORECASE,
    )
    repeat = re.fullmatch(
        r"(?:今天|这次)?(?:跟|和)?上次一样[,，]?(?:不过|但是|但)?少做了?1组", s
    )
    undo = re.fullmatch(
        r"(?:请|帮我|把|刚才|刚刚|那条|这条|上条|上1条|记录|我)*(?:撤销|撤回)(?:刚才|那条|这条|上条|上1条|记录)*",
        s,
    )
    if not (correction or repeat or undo):
        return None

    def block(message):
        return [], [message], None

    q = select(Memory).where(*scope)
    if repeat:
        q = q.where(Memory.value_data["topic"].astext == "workout")
    else:
        q = q.where(Memory.confirmed_at >= moment - timedelta(minutes=15))
    rows = list(
        await db.scalars(
            q.order_by(
                *([Memory.occurred_at.desc()] if repeat else []),
                Memory.confirmed_at.desc(),
                Memory.id,
            ).limit(16)
        )
    )
    if not rows:
        return block("找不到可以引用的记录，请在记忆列表选择原记录。")
    latest = rows[0]
    if latest.value_data.get("source") == "proposal":
        return block("计划决定请在计划中核对。")
    batch = [r for r in rows if r.source_event_id == latest.source_event_id]
    if repeat:
        batch = [
            r
            for r in rows
            if r.value_data.get("session_id") == latest.value_data.get("session_id")
        ]
    if correction:
        before, after = (kg(MASS.fullmatch(v)) for v in correction.groups())
        if not 0 < after <= 1000 or before == after:
            return block("请核对新的重量。")
        batch = [
            r
            for r in batch
            if r.value_data["topic"] in ("weight", "workout")
            and r.value_data["fields"]["weight_kg"] == before
        ]
    if (
        len(batch) != 1
        or len(rows) == 16
        and rows[-1].source_event_id == latest.source_event_id
    ):
        return block("有多个候选或原数值不符，请从记忆列表选择一条。")
    previous = batch[0]
    data = previous.value_data
    item = {
        k: deepcopy(data[k])
        for k in ("topic", "evidence", "date", "fields", "ttl_days")
    }
    item.update(kind=previous.kind, slot=previous.memory_key)
    if undo:
        item["operation"] = "DELETE"
        return [item], [], previous
    f = item["fields"]
    if correction:
        if item["topic"] == "weight" and not 20 <= after <= 500:
            return block("请核对体重范围。")
        f["weight_kg"] = after
    if item["topic"] == "workout":
        item["slot"] = None
        if repeat:
            if f["sets"] <= 1 or len(set(repetitions(f))) != 1:
                return block("请说明这次具体做了哪几组及每组次数。")
            f["sets"] -= 1
            f.pop("reps_by_set", None)
            item["date"] = str(today)
            item["derived_from"] = previous.id
        weight = f"{f['weight_kg']:g}公斤" if f["weight_kg"] is not None else "自重"
        item["evidence"] = f"{f['exercise']}{weight}{f['sets']}组每组{f['reps']}次"
        if f.get("reps_by_set"):
            item["evidence"] = (
                f"{f['exercise']}{weight}{f['sets']}组前{f['sets'] - 1}组{f['reps_by_set'][0]}次最后一组{f['reps_by_set'][-1]}次"
            )
    else:
        item["evidence"] = f"体重{after:g}公斤"
    return [item], [], None if repeat else previous
