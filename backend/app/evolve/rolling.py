"""Read-through projections, immutable date overrides and compare-and-swap commands."""

import hashlib
import json
import re
from datetime import date, timedelta
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.evolve import candidates, execution, memory, patterns, rhythm
from app.evolve.daily import duration, fit, recommend
from app.evolve.feedback import latest_feedback
from app.evolve.state import project, summarize
from app.models.agent import AgentMemory, AgentProposal
from app.models.exercise import Exercise
from app.models.workout import PlannedExercise, WorkoutPlan
from app.services.custom_exercises import visible_exercise
from app.services.plan_safety import evaluate_plan_safety
from app.services.training_lifecycle import lock_training_user, training_today

TYPE = "evolve_day_v3"


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal[
        "pass_rhythm",
        "resume_edits",
        "auto_on",
        "auto_off",
        "candidate",
        "accept",
        "keep",
        "rest",
        "move",
        "swap",
        "short",
        "reverse",
        "replace",
        "lock",
        "unlock",
        "undo",
        "mute",
        "resume",
        "dismiss",
        "bad_plan",
        "bad_memory",
        "start",
        "trial",
    ]
    candidate_id: str | None = Field(None, pattern="^[a-f0-9]{20}$")
    day: date
    target: date | None = None
    limit: int | None = Field(None, ge=5, le=180)
    revision: str = Field(pattern="^[a-f0-9]{64}$")
    request_id: str = Field(pattern="^[a-zA-Z0-9_-]{8,70}$")


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode()
    ).hexdigest()


async def records(db, uid):
    return list(
        await db.scalars(
            select(AgentProposal)
            .where(AgentProposal.user_id == uid, AgentProposal.proposal_type == TYPE)
            .order_by(AgentProposal.created_at, AgentProposal.version, AgentProposal.id)
        )
    )


def validate(days, changes, *, restore_base=False):
    for key, items in changes.items():
        row = days[key]
        if row["locked"] or row["done"]:
            raise HTTPException(409, "已锁定或已完成，不能覆盖。")
        # Undo restores the original pending proposal. Start still enforces the cap.
        if (
            row["cap"] is not None
            and duration(items) > row["cap"]
            and not (restore_base and items == row["base"])
        ):
            raise HTTPException(409, "超过可用时间，请先精简或纠正时间。")
        if items and not row["items"]:
            i = list(days).index(key)
            nearby = list(days)[max(0, i - 1) : i + 2]
            if any(k != key and changes.get(k, days[k]["items"]) for k in nearby):
                raise HTTPException(409, "请留出相邻休息日，或选择跳过。")
        if items:
            for offset in (-1, 1):
                neighbor = str(date.fromisoformat(key) + timedelta(days=offset))
                if neighbor not in days:
                    continue
                prior = {x["id"] for x in row["items"]} & {
                    x["id"] for x in days[neighbor]["items"]
                }
                overlap = {x["id"] for x in items} & {
                    x["id"] for x in changes.get(neighbor, days[neighbor]["items"])
                }
                if overlap - prior:
                    raise HTTPException(409, "相邻两天有重复动作，请另选日期。")


def check_in(events, today):
    at = memory.start_of(str(today))
    yesterday = at - timedelta(days=1)
    fatigue = performance = False
    for event in events:
        kind = event["event_type"]
        fields = event["structured_fields"]
        when = event["effective_from"]
        if (
            when < yesterday
            or when > at
            or (event["effective_until"] and event["effective_until"] <= at)
        ):
            continue
        if kind == "recovery_feedback" or fields.get("no_adjust"):
            return None
        if when == at:
            if kind in {
                "subjective_fatigue",
                "energy",
                "workout_intention",
                "workout_skip",
                "workout_performance",
                "emotional_state",
                "motivation",
            }:
                return None
        elif kind == "subjective_fatigue" and fields.get("state") == "hard":
            fatigue = True
        elif kind == "workout_performance" and fields.get("delta", 0) > 0:
            performance = True
    if fatigue:
        return "昨天你说有些累，今天感觉怎么样？"
    if performance:
        return "昨天多做了几次，今天感觉怎么样？"
    return None


def preferred_time(events, today, learning):
    """Only surface a current, unambiguous time label on the plan."""
    at = memory.start_of(str(today))
    latest = max(
        (
            e
            for e in events
            if e["event_type"] == "preference"
            and e["effective_from"] <= at
            and (not e["effective_until"] or e["effective_until"] > at)
            and re.search("早上|上午|中午|下午|晚上|夜间|清晨|傍晚", e["original_text"])
        ),
        key=lambda e: (e["effective_from"], e["reported_at"]),
        default=None,
    )
    if latest:
        match = re.fullmatch(
            r"(?:我)?(?:现在)?(?:更)?(?:一般都|通常|喜欢|习惯|偏好|倾向|爱)?(?:都会|会|都)?(?:在)?(早上|上午|中午|下午|晚上|夜间|清晨|傍晚)(?:去|开始)?(?:训练|练|运动|健身|跑步)?[。！!]?",
            latest["original_text"],
        )
        return match[1] if match else None
    return next(
        (
            p["choice"]
            for p in learning["items"]
            if p["kind"] == "time" and p["status"] == "accept"
        ),
        None,
    )


async def schedule(db, uid):
    today = training_today()
    moment = memory.now()
    plan = await db.scalar(
        select(WorkoutPlan).where(
            WorkoutPlan.user_id == uid,
            WorkoutPlan.is_active,
            WorkoutPlan.hidden_at.is_(None),
        )
    )
    base = {i: [] for i in range(1, 8)}
    blocked = False
    if plan:
        blocked = (
            await evaluate_plan_safety(db, plan=plan)
        ).status != "compatible" or bool(
            (await latest_feedback(db, uid) or {}).get("pain")
        )
        for x, name in await db.execute(
            select(PlannedExercise, Exercise.name_zh)
            .join(Exercise)
            .where(PlannedExercise.plan_id == plan.id, visible_exercise(uid))
            .order_by(PlannedExercise.order_index, PlannedExercise.id)
        ):
            base[x.day_of_week].append(
                {
                    "id": x.exercise_id,
                    "name": name,
                    "sets": x.sets,
                    "reps": x.reps,
                    "weight": x.recommended_weight_kg,
                    "rest": x.rest_seconds,
                }
            )
    l1 = (
        {
            "id": plan.id,
            "name": plan.name,
            "weeks": plan.duration_weeks,
            "frequency": plan.days_per_week,
            "goal": plan.goal,
            "structure": base,
        }
        if plan
        else None
    )
    basis = digest(l1)
    rows = list(
        await db.scalars(
            select(AgentMemory)
            .where(
                *memory.owned(uid),
                AgentMemory.confirmed_at <= moment,
                AgentMemory.occurred_at
                < memory.start_of(str(today + timedelta(days=7))),
            )
            .order_by(AgentMemory.confirmed_at.desc(), AgentMemory.id)
        )
    )
    ids = {r.id for r in rows}
    trained_days = set()
    counts, running = await execution.observations(
        db, uid, today, plan_id=plan.id if plan else None, trained_days=trained_days
    )
    actual = {day: min(sessions) for day, sessions in counts.items()}
    running_day = str(running.trained_at) if running else None
    review = await patterns.review(db, uid, snapshot=(today, moment, plan, rows))
    events, state = summarize(rows, today, review, l1, actual)
    log = await records(db, uid)
    missing = {
        v for p in log for v in p.payload_data.get("evidence", []) if v not in ids
    }
    replaced = (
        set(
            await db.scalars(
                select(AgentMemory.id).where(
                    AgentMemory.user_id == uid,
                    AgentMemory.id.in_(missing),
                    AgentMemory.status == "superseded",
                )
            )
        )
        if missing
        else set()
    )
    revoked = {p.payload_data.get("undo") for p in log}
    locks = set()
    active = {}
    auto_enabled = None
    muted = False
    dismiss = set()
    history = []
    trial = False
    for p in log:
        v = p.payload_data
        k = v["day"]
        a = v["action"]
        if a == "trial":
            trial = True
        if a in ("auto_on", "auto_off"):
            auto_enabled = a == "auto_on"
        if a in ("mute", "resume"):
            muted = a == "mute"
        if a == "dismiss":
            dismiss.add(k)
        if p.base_plan_fingerprint != basis:
            continue
        if a == "lock":
            locks.add(k)
        if a == "unlock":
            locks.discard(k)
        changes = v.get("changes", {})
        stale = not set(v["evidence"]) <= ids
        valid = p.id not in revoked and set(v["evidence"]) <= (ids | replaced)
        if valid:
            for key, items in changes.items():
                active[key] = (items, p.id, v["reason"])
        if changes:
            completion = (
                execution.evaluate(changes, counts) if valid and not stale else None
            )
            history.append(
                {
                    "id": p.id,
                    "date": k,
                    "at": p.created_at,
                    "action": a,
                    "days": list(changes),
                    "before": v["before"],
                    "after": changes,
                    "reason": v["reason"],
                    "evidence": v["evidence"],
                    "valid": valid,
                    "stale": stale,
                    "kind": v.get("kind"),
                    "completion": completion,
                    "executed": bool(completion and completion["status"] == "complete"),
                    "confirmed": not v.get("automatic"),
                    "automatic": v.get("automatic"),
                }
            )
    days = {}
    preserve = set()
    for i in range(7):
        d = today + timedelta(days=i)
        key = str(d)
        original = base[d.isoweekday()]
        items, override, why = active.get(key, (original, None, ""))
        signals = project(events, d)
        if signals.get("available_time", {}).get("value", {}).get("preserve"):
            preserve.add(key)
        done = key in actual or "workout_completion" in signals
        choice = recommend(
            items,
            signals,
            done=done,
            locked=key in locks or blocked or key == running_day,
        )
        if signals.get("free_note", {}).get("value", {}).get("no_adjust"):
            choice.update(action="keep", items=items, reason="", evidence=[])
        if override and choice["action"] != "keep":
            applied = next(p.payload_data for p in log if p.id == override)
            if set(choice["evidence"]) <= set(applied["evidence"]) or (
                applied["action"] not in ("accept", "candidate")
                and choice["cap"] is None
            ):
                choice.update(action="keep", items=items, reason="", evidence=[])
        suggestion = choice["items"]
        days[key] = {
            "date": key,
            "base": original,
            "items": items,
            "minutes": duration(items),
            "theme": "、".join(x["name"] for x in items[:2]) or "休息",
            "original_minutes": duration(original),
            "override": override,
            "why": why,
            "done": done,
            "locked": key in locks or key == running_day,
            "running": key == running_day,
            "cap": choice["cap"],
            "proposal": choice,
            "estimate": duration(suggestion),
            "sources": [
                r.value_data["evidence"] for r in rows if r.id in choice["evidence"]
            ],
        }
    for h in history:
        h["undoable"] = h["valid"] and all(
            z in days
            and days[z]["override"] == h["id"]
            and not days[z]["done"]
            and not days[z]["locked"]
            for z in h["days"]
        )
    for d in days.values():
        d["restore"] = any(
            h["undoable"] and h["stale"] and h["id"] == d["override"] for h in history
        )
    current = days[str(today)]
    follow = None
    if not (
        muted
        or str(today) in dismiss
        or blocked
        or running
        or current["locked"]
        or current["done"]
    ):
        follow = check_in(events, today)
    pref = preferred_time(events, today, review["learning"])
    reset = (
        await rhythm.learning_reset(db, uid, moment)
        if review["learning"]["enabled"]
        else None
    )
    learnable = (
        [
            h
            for h in history
            if h["valid"]
            and not h["stale"]
            and (not reset or h["at"] >= reset)
            and all(active[z][1] == h["id"] for z in h["days"])
        ]
        if review["learning"]["enabled"]
        else []
    )
    version = digest(
        [
            uid,
            basis,
            today,
            blocked,
            sorted(ids),
            counts,
            sorted(trained_days),
            running.id if running else None,
            [x.id for x in log],
            pref,
            review["learning"]["enabled"],
            reset,
        ]
    )
    week = list(days.values())
    result = {
        "revision": version,
        "basis": basis,
        "today": str(today),
        "weekday": today.isoweekday(),
        "active_session": running.id if running else None,
        "paused_actions": execution.paused_actions(log, basis, moment),
        "learning_enabled": review["learning"]["enabled"],
        "week": week,
        "tomorrow": week[1],
        "next_training": next((v for v in week[1:] if v["items"]), None),
        "base": l1,
        "blocked": blocked,
        "state": state,
        "events": events[:80],
        "history": history[::-1][:40],
        "follow": follow,
        "auto_enabled": auto_enabled,
        "muted": muted,
        "trial": trial,
        "preferred": pref,
        "weekly": review["suggested"],
    }
    result["candidates"] = candidates.build(
        {
            **result,
            "events": events,
            "history": learnable[-40:],
            "routes": execution.route_scores(learnable, counts, today),
        },
        validate,
        digest,
    )
    # The quick accept button must not offer a reduction the user ruled out.
    for day in week:
        p = day["proposal"]
        if p["action"] in ("short", "rest") and day["date"] in preserve:
            p.update(
                action="ask",
                items=day["items"],
                reason="你希望保留全部内容，请核对调期方案或补充可用日期。",
            )
            day["estimate"] = day["minutes"]
    await rhythm.suggest(
        db,
        uid,
        result,
        events,
        counts,
        history,
        log,
        validate,
        digest,
        moment,
        reset,
        trained_days=trained_days,
    )
    return result


async def apply(db, uid, body, *, automatic=None, permission_revision=None):
    await lock_training_user(db, uid)
    if permission_revision:
        from app.evolve.personal_ai import current

        if permission_revision != await current(db, uid):
            raise HTTPException(409, "外部 AI 授权已变化。")
    req = "daily:" + body.request_id
    old = await db.scalar(
        select(AgentProposal).where(
            AgentProposal.user_id == uid,
            AgentProposal.creation_client_request_id == req,
        )
    )
    if old:
        if old.payload_fingerprint != digest(body.model_dump()):
            raise HTTPException(409, "请求编号已使用")
        return await schedule(db, uid)
    snap = await schedule(db, uid)
    days = {d["date"]: d for d in snap["week"]}
    k = str(body.day)
    if body.revision != snap["revision"] or k not in days:
        raise HTTPException(409, "计划依据已变化，请刷新。")
    d = days[k]
    a = body.action
    control = a in (
        "resume_edits",
        "auto_on",
        "auto_off",
        "lock",
        "unlock",
        "mute",
        "resume",
        "dismiss",
        "trial",
        "bad_plan",
        "bad_memory",
    )
    if d["running"] and a in ("lock", "unlock", "start"):
        raise HTTPException(409, "请先结束正在进行的训练。")
    if not control and (snap["blocked"] or not snap["base"]):
        raise HTTPException(409, "请先复核当前计划和训练限制。")
    if not control and (d["done"] or (d["locked"] and a != "start")):
        raise HTTPException(409, "已完成或已锁定")
    reason = {
        "short": "手动精简",
        "reverse": "调整顺序",
        "rest": "本次休息",
        "move": "延期",
        "swap": "调换日期",
        "replace": "换用计划内动作",
        "keep": "明确保留",
        "undo": "撤销本次调整",
    }.get(a, a)
    items = d["items"]
    changes = {}
    undo = None
    proof = []
    if a == "trial":
        from app.config import settings

        if settings.EVOLVE_SYNTHETIC or uid.startswith("evolve-smoke-"):
            raise HTTPException(403, "模拟账号不能加入个人试用")
    kind = None
    if a in ("candidate", "pass_rhythm"):
        chosen = next(
            (
                x
                for x in snap["candidates"]
                if x["day"] == k and x["id"] == body.candidate_id
            ),
            None,
        )
        if not chosen or chosen["original_plan"] == chosen["proposed_plan"]:
            raise HTTPException(409, "候选已失效或需要先补充信息。")
        changes = chosen["proposed_plan"]
        kind = chosen["action_type"]
        reason = "根据近期记录尝试调期" if kind == "RHYTHM" else chosen["reason"]
        proof = list(chosen["evidence_ids"])
        if automatic and kind == "RESCHEDULE" and len(changes) >= 3:
            raise HTTPException(409, "多日重排需要本人确认。")
        if automatic and kind == "RHYTHM":
            raise HTTPException(409, "规律调期需要本人确认。")
        if a == "pass_rhythm":
            if kind != "RHYTHM":
                raise HTTPException(409, "调期建议已变化。")
            changes = {}
        if automatic and kind in {"POSTPONE", "RESCHEDULE"}:
            for target, planned in changes.items():
                if planned:
                    free = project(snap["events"], date.fromisoformat(target)).get(
                        "available_time"
                    )
                    if free and free["correct"] not in proof:
                        proof.append(free["correct"])
    elif a == "accept":
        if d["proposal"]["action"] not in ("short", "rest"):
            raise HTTPException(409, "没有待确认的方案")
        changes[k] = d["proposal"]["items"]
        reason = d["proposal"]["reason"]
        proof = d["proposal"]["evidence"]
    elif a == "keep":
        changes[k] = items
        proof = d["proposal"]["evidence"]
    elif a == "rest":
        changes[k] = []
    elif a == "short":
        if not body.limit or body.limit >= d["minutes"]:
            raise HTTPException(422, "请填写更短的时长")
        changes[k] = fit(items, body.limit)
        if not changes[k]:
            raise HTTPException(422, "时间不足，请选择休息。")
    elif a == "reverse":
        changes[k] = items[::-1]
    elif a in ("move", "swap", "replace"):
        dest = str(body.target)
        if dest not in days or dest == k or not items:
            raise HTTPException(422, "请选择有效日期。")
        other = days[dest]["items"]
        if a == "move" and (other or dest < k):
            raise HTTPException(409, "只能延期至之后的空闲日。")
        if a in ("swap", "replace") and not other:
            raise HTTPException(409, "目标日没有训练。")
        if a == "replace":
            changes[k] = [other[0], *items[1:]]
            if len({x["id"] for x in changes[k]}) != len(items):
                raise HTTPException(409, "动作重复")
        else:
            changes = {k: other, dest: items}
    elif a == "undo":
        record = next(
            (x for x in snap["history"] if x["id"] == d["override"] and x["undoable"]),
            None,
        )
        if not record:
            raise HTTPException(409, "不能撤销已过期、覆盖或执行的安排。")
        undo = record["id"]
        validate(days, record["before"], restore_base=True)
    elif a == "start":
        if k != snap["today"] or not items or d["done"]:
            raise HTTPException(409, "当前没有可开始的训练")
        if d["cap"] is not None and d["minutes"] > d["cap"]:
            raise HTTPException(409, "请先确认时长调整。")
    if a != "keep":
        validate(days, changes)
    moment = memory.now()
    proposal = AgentProposal(
        user_id=uid,
        proposal_type=TYPE,
        origin="manual_editor",
        creation_client_request_id=req,
        decision_client_request_id=req,
        decision_action="confirm",
        created_at=moment,
        confirmed_at=moment,
        applied_at=moment,
        status="applied",
        base_plan_fingerprint=snap["basis"],
        payload_fingerprint=digest(body.model_dump()),
        payload_data={
            "action": a,
            "automatic": automatic,
            "day": k,
            "kind": kind,
            "changes": changes,
            "before": {x: days[x]["items"] for x in changes},
            "reason": reason,
            "evidence": proof,
            "undo": undo,
        },
        result_data={"accepted": True},
    )
    db.add(proposal)
    await db.commit()
    return await schedule(db, uid)
