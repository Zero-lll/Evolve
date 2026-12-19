"""Compare server-owned session rows at preview and again under the user lock."""

import hashlib
import json
from datetime import date

from fastapi import HTTPException
from sqlalchemy import select

from app.evolve.references import actual_sets
from app.models.agent import AgentMemory
from app.models.workout import SessionExercise as Line
from app.models.workout import WorkoutSession as Session


async def matches(db, uid, event):
    f = event["fields"]
    rows = list(
        await db.execute(
            select(Line, Session.feedback_data, Session.plan_id)
            .join(Session)
            .where(
                Session.user_id == uid,
                Session.trained_at == date.fromisoformat(event["date"]),
                Session.status == "completed",
                Line.exercise_id == f["exercise_id"],
            )
            .order_by(Session.created_at, Line.id)
        )
    )
    result = []
    for line, feedback, plan in rows:
        if any(s.get("reps") for s in line.sets_data):
            line.attribution = (
                "额外训练"
                if (feedback or {}).get("evolve_attribution") == "extra"
                else ("计划训练" if plan else "手动记录")
            )
            result.append(line)
    return result


def version(rows):
    return hashlib.sha256(
        json.dumps(
            [(r.session_id, r.id, r.attribution, r.sets_data) for r in rows],
            sort_keys=True,
        ).encode()
    ).hexdigest()


def choices(rows):
    out = []
    for i, row in enumerate(rows, 1):
        sets = [s for s in row.sets_data if s.get("reps")]
        label = f"{i} · {row.attribution} · {row.exercise_name or '同动作'} {len(sets)} 组 · 首组 {sets[0].get('weight_kg') or 0}kg × {sets[0]['reps']}"
        out.append({"id": row.id, "label": label})
    return {
        "version": version(rows),
        "rows": out,
        "can_plan": all(r.attribution == "额外训练" for r in rows),
    }


async def owner(db, uid, target):
    return await db.scalar(
        select(AgentMemory).where(
            AgentMemory.user_id == uid,
            AgentMemory.status == "active",
            AgentMemory.value_data["session_exercise_id"].astext == target,
        )
    )


def check(rows, resolution):
    if resolution["version"] != version(rows) or not rows:
        raise HTTPException(409, "训练已变化，请重新核对。")
    if resolution["action"] == "planned":
        if any(r.attribution != "额外训练" for r in rows):
            raise HTTPException(409, "已有可归属的记录，请选择追加或更正。")
        return None
    if resolution["action"] == "separate":
        return None
    row = next((x for x in rows if x.id == resolution["target"]), None)
    if not row:
        raise HTTPException(409, "请选择自己的训练记录。")
    return row


async def apply(db, uid, event):
    decision = event.pop("resolution")
    row = check(await matches(db, uid, event), decision)
    if row is None:
        if decision["action"] == "separate":
            event["attribution"] = "extra"
        return
    data = [s.model_dump() for s in actual_sets(event["fields"])]
    if decision["action"] == "append":
        # A distinct line inside the same session gives added sets separate ownership.
        row = Line(
            session_id=row.session_id,
            exercise_id=row.exercise_id,
            exercise_name=row.exercise_name,
            energy_category=row.energy_category,
            energy_category_source=row.energy_category_source,
            energy_rule_version=row.energy_rule_version,
            order_index=row.order_index + 1,
            sets_data=data,
        )
        db.add(row)
        await db.flush()
    elif event.get("replaces"):
        return
    else:
        if await owner(db, uid, row.id):
            raise HTTPException(409, "关联记忆已变化，请重新核对。")
        row.sets_data = data
        event["independent"] = True
    event.update(session_id=row.session_id, session_exercise_id=row.id)


async def log_once(db, uid, body, stage):
    from uuid import NAMESPACE_URL, uuid5

    from app.services.training_lifecycle import lock_training_user

    await lock_training_user(db, uid)
    digest = hashlib.sha256(body.model_dump_json().encode()).hexdigest()
    key = str(uuid5(NAMESPACE_URL, f"evolve/manual/{uid}/{body.client_request_id}"))
    if body.client_request_id:
        prior = await db.get(Session, key)
        if prior:
            if prior.user_id != uid or prior.feedback_data.get("manual_hash") != digest:
                raise HTTPException(409, "请求编号已使用，请核对原记录。")
            return prior
    if body.exercises and not body.separate_session:
        hits = await db.scalar(
            select(Line.id)
            .join(Session)
            .where(
                Session.user_id == uid,
                Session.trained_at == body.trained_at,
                Session.status.in_(["completed", "in_progress"]),
                Line.exercise_id.in_([x.exercise_id for x in body.exercises]),
            )
            .limit(1)
        )
        if hits:
            raise HTTPException(
                409, "当天已有相同动作，请在记一笔核对，或确认这是另一次训练。"
            )
    if body.separate_session and not body.client_request_id:
        raise HTTPException(422, "另一次训练需要稳定请求编号。")
    session = await stage(
        db, uid, body, session_key=key if body.client_request_id else None
    )
    if body.client_request_id:
        session.feedback_data = {
            "manual_hash": digest,
            **({"evolve_attribution": "extra"} if body.separate_session else {}),
        }
    return session
