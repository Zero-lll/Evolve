"""A private capture proposal owns the preview, never a model or the client.
Lock the training user first. Commit only after the entire batch is valid.
"""

import hashlib
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.evolve import reconcile
from app.evolve.events import track
from app.evolve.extraction import extract
from app.evolve.inference import embed
from app.evolve.references import actual_sets, repetitions, resolve
from app.models.agent import AgentMemory as Memory
from app.models.agent import AgentMessage, AgentRun
from app.models.agent import AgentProposal as Proposal
from app.models.exercise import Exercise
from app.models.profile import WeightLog
from app.models.workout import SessionExercise, WorkoutSession
from app.schemas.workout import SessionExerciseCreate, WorkoutSessionCreate
from app.services.custom_exercises import visible_exercise
from app.services.training_lifecycle import (
    TRAINING_TIMEZONE,
    lock_training_user,
    training_today,
)
from app.services.workout_logging import stage_manual_session

CAPTURE = "evolve_capture_v1"


def now():
    return datetime.now(UTC)


def owned(uid):
    return (
        Memory.user_id == uid,
        Memory.status == "active",
        Memory.confirmed_at.is_not(None),
    )


def live(uid, moment):
    return (*owned(uid), or_(Memory.valid_until.is_(None), Memory.valid_until > moment))


def view(row):
    return dict(
        memory_id=row.id,
        user_id=row.user_id,
        kind=row.kind,
        version=row.version,
        replaces_id=row.replaces_id,
        confidence=row.confidence,
        confirmed_at=row.confirmed_at,
        occurred_at=row.occurred_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        valid_until=row.valid_until,
        status="expired"
        if row.valid_until and row.valid_until <= now()
        else row.status,
        privacy="owner_only",
        source_event_id=row.source_event_id,
        **row.value_data,
    )


def start_of(day):
    return datetime.combine(date.fromisoformat(day), time.min, TRAINING_TIMEZONE)


def expiry(event):
    if event["ttl_days"]:
        return start_of(event["date"]) + timedelta(days=event["ttl_days"])


async def _owned(db, uid, mid):
    item = await db.scalar(
        select(Memory).where(*owned(uid), Memory.id == mid).with_for_update()
    )
    if item is None:
        raise HTTPException(404, "未找到该记忆，可能已被替换。")
    return item


async def invalidate(db, uid, *, include_plans=True, except_id=None):
    # At most one live capture per user. Drop stale previews including their text.
    query = select(Proposal).where(
        Proposal.user_id == uid,
        Proposal.status == "pending_confirmation",
        Proposal.id != except_id if except_id else True,
    )
    scope = Proposal.proposal_type == CAPTURE
    if include_plans:
        scope = or_(scope, Proposal.coach_basis.is_not(None))
    for draft in (await db.scalars(query.where(scope).with_for_update())).all():
        draft.status = "stale"
        draft.version += 1
        if draft.proposal_type == CAPTURE:
            draft.payload_data = {}


async def _duplicates(db, uid, event, old):
    fields = event["fields"]
    day = date.fromisoformat(event["date"])
    if event["topic"] == "workout":
        if not old and await db.scalar(
            select(SessionExercise.id)
            .join(WorkoutSession)
            .where(
                WorkoutSession.user_id == uid,
                WorkoutSession.trained_at == day,
                WorkoutSession.status == "in_progress",
                SessionExercise.exercise_id == fields["exercise_id"],
            )
            .limit(1)
        ):
            raise HTTPException(
                409, "这个动作正在逐组训练中，请回到今日计划继续记录，避免重复。"
            )
        q = (
            select(SessionExercise)
            .join(WorkoutSession)
            .where(
                WorkoutSession.user_id == uid,
                WorkoutSession.trained_at == day,
                WorkoutSession.status == "completed",
                SessionExercise.exercise_id == fields["exercise_id"],
            )
        )
        for row in await db.scalars(q):
            if old and row.id == old.value_data.get("session_exercise_id"):
                continue
            if len(row.sets_data) == fields["sets"] and all(
                s.get("reps") == rep and s.get("weight_kg") == fields["weight_kg"]
                for s, rep in zip(row.sets_data, repetitions(fields), strict=True)
            ):
                return True
    elif event["topic"] == "weight":
        start = start_of(event["date"])
        q = select(WeightLog.id).where(
            WeightLog.user_id == uid,
            WeightLog.recorded_at >= start,
            WeightLog.recorded_at < start + timedelta(days=1),
            WeightLog.weight_kg == fields["weight_kg"],
        )
        if old:
            q = q.where(WeightLog.id != old.value_data.get("weight_log_id"))
        return bool(await db.scalar(q.limit(1)))
    return False


async def preview(db: AsyncSession, uid, body, *, model_hint=None):
    await lock_training_user(db, uid)
    await invalidate(db, uid, include_plans=False)
    old = await _owned(db, uid, body.replace_id) if body.replace_id else None
    catalog = (
        await db.scalars(
            select(Exercise)
            .where(Exercise.is_active, visible_exercise(uid))
            .order_by(Exercise.owner_id.nulls_last())
        )
    ).all()
    events, errors = extract(
        body.text,
        training_today(),
        catalog,
        as_note=body.as_note,
        default_day=date.fromisoformat(old.value_data["date"]) if old else None,
        previous_text=old.value_data["evidence"] if old else None,
    )
    contextual = await resolve(db, uid, body, now(), training_today(), owned(uid))
    if contextual is None:
        from app.evolve.fragments import enrich

        contextual = await enrich(
            db,
            uid,
            body,
            catalog,
            training_today(),
            now(),
            events,
            errors,
            owned(uid),
            default_day=date.fromisoformat(old.value_data["date"]) if old else None,
        )
    if contextual is not None:
        events, errors, prior = contextual
        old = prior or old
    if model_hint and not old and not body.as_note:
        from app.evolve.agent31 import verified_time

        suggested = verified_time(body.text, training_today(), model_hint)
        if suggested and all(
            e["topic"] in ("state", "free_note", "feedback", "schedule_constraint")
            for e in events
        ):
            events = [e for e in events if e["topic"] == "schedule_constraint"] + [
                suggested
            ]
            errors = []
    if old and (len(events) != 1 or events[0]["topic"] != old.value_data["topic"]):
        errors.append("纠正时请只提供一条同类型记录。")
    conflict = None
    workouts = [e for e in events if e["topic"] == "workout"]
    if body.extra_session:
        if (
            old
            or body.resolution
            or not workouts
            or any(e.get("operation") == "DELETE" for e in workouts)
        ):
            raise HTTPException(409, "只能把新记录标为额外训练。")
        for workout in workouts:
            workout["attribution"] = "extra"
    if body.resolution and (old or len(workouts) != 1 or len(events) != 1):
        raise HTTPException(409, "请单独核对一个动作。")
    if not old:
        for workout in workouts:
            matches = await reconcile.matches(db, uid, workout)
            if body.resolution:
                decision = body.resolution.model_dump()
                target = reconcile.check(matches, decision)
                if decision["action"] == "correct":
                    old = await reconcile.owner(db, uid, target.id)
                workout["resolution"] = decision
                workout["slot"] = old.memory_key if old else "workout:" + str(uuid4())
            elif matches:
                if len(workouts) == 1 and len(events) == 1:
                    conflict = reconcile.choices(matches)
                errors.append("当天已有相同动作，请单独核对这次训练。")
    slots = set()
    for item in events:
        topic = item["topic"]
        if item.get("operation") == "DELETE":
            item.update(
                replaces=old.id,
                previous_text=old.value_data["evidence"],
                valid_until=None,
            )
            continue
        item.update(
            operation="ADD",
            importance=0.9 if topic in ("goal", "routine", "preference") else 0.5,
        )
        if old and old.value_data.get("topic") != topic:
            continue
        slot = item["slot"]
        if slot is None:
            # Stable identity even when a different unit describes the same set.
            content = str(item["fields"]) if topic == "workout" else item["evidence"]
            slot = (
                f"{topic}:{item['date']}:"
                + hashlib.sha256(content.encode()).hexdigest()
            )
            item["slot"] = slot
        if slot in slots:
            errors.append("同一批次有重复或冲突的信息，请核对。")
        slots.add(slot)
        existing = await db.scalar(
            select(Memory).where(*owned(uid), Memory.memory_key == slot)
        )
        if existing and old and existing.id != old.id:
            errors.append("已有同日期或同类记录，请直接选择该条纠正。")
        previous = old or existing
        if previous:
            item["operation"] = "UPDATE"
            if not old and previous.value_data["date"] > item["date"]:
                errors.append("较早的记录不能覆盖更新的记忆。")
            if (
                previous.value_data["evidence"] == item["evidence"]
                and (
                    previous.value_data["date"] == item["date"]
                    or topic in ("goal", "preference", "routine")
                )
            ) or (
                topic in ("workout", "weight")
                and previous.value_data["fields"] == item["fields"]
                and previous.value_data["date"] == item["date"]
            ):
                item["operation"] = "NONE"
                errors.append("已记录相同内容，请勿重复提交。")
            item["replaces"] = previous.id
            # Expose the replaced value only in this owner's preview, never in a new memory.
            item["previous_text"] = previous.value_data["evidence"]
        if await _duplicates(db, uid, item, previous) and not item.get("resolution"):
            errors.append("历史中已有相同的记录，请核对。")
        item["valid_until"] = expiry(item).isoformat() if expiry(item) else None
    # Multiple movements on the same day become a single manual workout.
    if len(events) > 1 and not errors:
        days = defaultdict(list)
        for item in events:
            if item["operation"] == "ADD" and item["topic"] == "workout":
                days[item["date"]].append(item)
        for batch in days.values():
            if len(batch) > 1:
                for item in batch:
                    item["operation"] = "MERGE"
    response = {
        "events": events,
        "conflict": conflict,
        "questions": list(dict.fromkeys(errors)),
        "proposal_id": None,
    }
    if old and old.value_data.get("source") == "proposal":
        raise HTTPException(409, "不能改写历史提案决定，可以添加反馈或删除记忆。")
    track(
        db,
        uid,
        "extract_blocked" if errors else "extract_ready",
        flow=body.flow,
        source=body.source,
    )
    if not errors:
        moment = now()
        draft = Proposal(
            user_id=uid,
            proposal_type=CAPTURE,
            origin="manual_editor",
            payload_data={
                "events": events,
                "source": body.source,
                "flow": body.flow,
                "duration": body.duration_ms,
            },
            created_at=moment,
            expires_at=moment + timedelta(minutes=15),
        )
        db.add(draft)
        await db.flush()
        response.update(
            proposal_id=draft.id, version=draft.version, expires_at=draft.expires_at
        )
    await db.commit()
    return response


async def redact_references(db, uid, row):
    """Remove dependent private answers; legacy unindexed answers fail closed."""
    private_runs = select(AgentRun.id).where(
        AgentRun.user_id == uid, AgentRun.primary_intent == "evolve_private"
    )
    keys = [row.id] + [
        row.value_data[k]
        for k in ("session_id", "weight_log_id")
        if row.value_data.get(k)
    ]
    data = AgentMessage.content_data
    matching = or_(
        data["evidence_ids"].is_(None),
        *(data.contains({"evidence_ids": [k]}) for k in keys),
    )
    await db.execute(
        update(AgentMessage)
        .where(
            AgentMessage.run_id.in_(private_runs),
            AgentMessage.role == "assistant",
            matching,
        )
        .values(content="记忆已更新，请重新提问。", content_data={"evidence_ids": []})
        .execution_options(synchronize_session=False)
    )


async def _retire(db, uid, row, status, replacement=None):
    await redact_references(db, uid, row)
    # Only undo an Evolve-owned historical entry. Leave unrelated sets intact.
    data = row.value_data
    if data.get("session_exercise_id"):
        pair = (
            await db.execute(
                select(WorkoutSession, SessionExercise)
                .join(SessionExercise)
                .where(
                    WorkoutSession.user_id == uid,
                    WorkoutSession.id == data["session_id"],
                    WorkoutSession.status == "completed",
                    SessionExercise.id == data["session_exercise_id"],
                )
                .with_for_update()
            )
        ).first()
        if not pair:
            raise HTTPException(409, "原训练已发生变化，请重新核对。")
        session, exercise = pair
        if (
            replacement
            and (session.feedback_data or {}).get("evolve_attribution") == "extra"
        ):
            replacement["attribution"] = "extra"
        if replacement and replacement["date"] == data["date"]:
            from app.services.exercise_energy import classification_snapshot
            from app.services.workout_logging import validate_owned_exercises

            f = replacement["fields"]
            catalog = await validate_owned_exercises(db, uid, {f["exercise_id"]})
            current = catalog[f["exercise_id"]]
            exercise.exercise_id, exercise.exercise_name = current.id, current.name_zh
            for key, value in classification_snapshot(current).items():
                setattr(exercise, key, value)
            if not session.plan_id:
                exercise.target_sets = f["sets"]
            if data.get("independent"):
                replacement["independent"] = True
            exercise.sets_data = [x.model_dump() for x in actual_sets(f)]
            replacement.update(session_id=session.id, session_exercise_id=exercise.id)
        elif not data.get("independent"):
            await db.delete(exercise)
        await db.flush()
        if not await db.scalar(
            select(SessionExercise.id).where(SessionExercise.session_id == session.id)
        ):
            await db.delete(session)
    if data.get("weight_log_id"):
        log = await db.scalar(
            select(WeightLog).where(
                WeightLog.user_id == uid, WeightLog.id == data["weight_log_id"]
            )
        )
        if log:
            await db.delete(log)
    if status == "deleted":
        track(db, uid, "memory_delete")
    row.status = status
    row.value_data = {}
    row.embedding = None
    row.memory_key = "retired:" + row.id
    await db.flush()


async def erase(db, uid, mid, version):
    await lock_training_user(db, uid)
    row = await _owned(db, uid, mid)
    if row.version != version:
        raise HTTPException(409, "版本已变化")
    await _retire(db, uid, row, "deleted")
    await invalidate(db, uid)
    await db.commit()


async def _stage_workouts(db, uid, events):
    days = defaultdict(list)
    for item in events:
        if item["topic"] == "workout" and not item.get("session_id"):
            days[item["date"], item.get("attribution")].append(item)
    for (day, attribution), batch in days.items():
        exercises = []
        for item in batch:
            f = item["fields"]
            exercises.append(
                SessionExerciseCreate(
                    exercise_id=f["exercise_id"],
                    sets_data=actual_sets(f),
                )
            )
        session = await stage_manual_session(
            db, uid, WorkoutSessionCreate(trained_at=day, exercises=exercises)
        )
        if attribution == "extra":
            session.feedback_data = {
                **(session.feedback_data or {}),
                "evolve_attribution": "extra",
            }
        await db.flush()
        links = (
            await db.scalars(
                select(SessionExercise).where(SessionExercise.session_id == session.id)
            )
        ).all()
        for item in batch:
            f = item["fields"]
            link = next(
                x
                for x in links
                if x.exercise_id == f["exercise_id"]
                and len(x.sets_data) == f["sets"]
                and [s["reps"] for s in x.sets_data] == repetitions(f)
                and x.sets_data[0]["weight_kg"] == f["weight_kg"]
            )
            item.update(session_id=session.id, session_exercise_id=link.id)


async def capture_status(db, uid, pid):
    row = await db.scalar(
        select(Proposal).where(
            Proposal.id == pid,
            Proposal.user_id == uid,
            Proposal.proposal_type == CAPTURE,
        )
    )
    if not row:
        raise HTTPException(404, "没有找到这条预览。")
    status = row.status
    if status == "pending_confirmation" and row.expires_at <= now():
        status = "expired"
    return {"status": status, "version": row.version}


async def decide(db, uid, pid, body):
    await lock_training_user(db, uid)
    draft = await db.scalar(
        select(Proposal)
        .where(
            Proposal.id == pid,
            Proposal.user_id == uid,
            Proposal.proposal_type == CAPTURE,
        )
        .with_for_update()
    )
    if not draft:
        raise HTTPException(404, "记录预览不存在")
    if draft.decision_action == body.action:
        return dict(status=draft.status, **(draft.result_data or {}))
    if draft.status != "pending_confirmation" or draft.version != body.expected_version:
        raise HTTPException(409, "预览已失效，请重新核对。")
    moment = now()
    if draft.expires_at <= moment:
        draft.status, draft.payload_data = "expired", {}
        await db.commit()
        raise HTTPException(409, "预览已过期")
    if body.action == "reject":
        draft.status, draft.rejected_at, draft.payload_data = "rejected", moment, {}
    else:
        payload = draft.payload_data
        events = payload["events"]
        rows = []
        removed = []
        for item in events:
            previous = (
                await _owned(db, uid, item["replaces"])
                if item.get("replaces")
                else None
            )
            if item.get("operation") == "DELETE":
                await _retire(db, uid, previous, "deleted")
                removed.append(previous.id)
                continue
            duplicate = await _duplicates(db, uid, item, previous)
            if item.get("resolution"):
                await reconcile.apply(db, uid, item)
            elif duplicate or (
                item["topic"] == "workout"
                and not previous
                and await reconcile.matches(db, uid, item)
            ):
                raise HTTPException(409, "历史记录已变化，请重新预览。")
            if previous:
                await _retire(db, uid, previous, "superseded", item)
        events = [x for x in events if x.get("operation") != "DELETE"]
        await _stage_workouts(db, uid, events)
        for item in events:
            if item["topic"] == "weight":
                log = WeightLog(
                    user_id=uid,
                    weight_kg=item["fields"]["weight_kg"],
                    recorded_at=start_of(item["date"]),
                )
                db.add(log)
                await db.flush()
                item["weight_log_id"] = log.id
            item.pop("valid_until", None)
            item.pop("previous_text", None)
            previous_id = item.pop("replaces", None)
            previous = await db.get(Memory, previous_id) if previous_id else None
            row = Memory(
                id=str(uuid4()),
                user_id=uid,
                memory_key=item.pop("slot"),
                kind=item.pop("kind"),
                confirmed_at=moment,
                occurred_at=start_of(item["date"]),
                valid_until=expiry(item),
                version=previous.version + 1 if previous else 1,
                replaces_id=previous_id,
                source_event_id=pid,
                confidence=1,
                embedding=await embed(item["evidence"]),
                value_data={
                    **item,
                    "source": payload["source"],
                    "origin": "user_confirmed",
                },
            )
            db.add(row)
            rows.append(row.id)
            track(
                db,
                uid,
                "memory_update" if previous else "memory_add",
                flow=payload.get("flow"),
                source=payload["source"],
            )
        await invalidate(db, uid, except_id=pid)
        if rows:
            duration = payload.get("duration")
            if duration is not None:
                duration = min(
                    86400000,
                    duration
                    + int(max(0, (moment - draft.created_at).total_seconds() * 1000)),
                )
            track(
                db,
                uid,
                "capture_confirm",
                flow=payload.get("flow"),
                source=payload["source"],
                duration=duration,
            )
        draft.status = "applied"
        draft.confirmed_at = draft.applied_at = moment
        draft.result_data = {
            "memory_ids": rows,
            "capture_ms": duration if rows else None,
            "corrected": any(
                e.get("operation") == "UPDATE" or e["topic"] == "correction"
                for e in events
            ),
            **({"deleted_ids": removed} if removed else {}),
        }
        draft.payload_data = {}
    draft.version += 1
    draft.decision_action = body.action
    draft.decision_client_request_id = f"capture:{pid}"
    await db.commit()
    result = dict(status=draft.status, **(draft.result_data or {}))
    # One-shot trigger only for a newly committed decision. Retries must
    # never reapply an adjustment the user has already undone.
    if body.action == "confirm" and body.auto_adjust and rows and not removed:
        result["_auto_once"] = True
    return result


async def list_memories(db, uid, *, include_expired, limit, offset, keyword=None):
    conditions = owned(uid) if include_expired else live(uid, now())
    if keyword:
        conditions = [
            *conditions,
            Memory.value_data["evidence"]
            .as_string()
            .icontains(keyword, autoescape=True),
        ]
    rows = await db.scalars(
        select(Memory)
        .where(*conditions)
        .order_by(
            Memory.occurred_at.desc(),
            Memory.created_at.desc(),
            Memory.id,
        )
        .offset(offset)
        .limit(limit)
    )
    return [view(row) for row in rows]
