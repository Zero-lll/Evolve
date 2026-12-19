"""Owner-scoped experiments with temporary moves. No inferred cause from absences."""

import re
from collections import Counter, defaultdict
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import select

from app.evolve.events import Metric
from app.evolve.extraction import WHEN, _event, day_of, normalize
from app.evolve.memory import start_of
from app.evolve.state import project
from app.services.training_lifecycle import TRAINING_TIMEZONE

CAUSE = "加班|出差|开会|照顾孩子|带娃"
SKIP = "没练|没训练|没能训练|没有训练|没去训练|没去健身房|没练成|没能去健身房|没时间训练|没法训练|没去健身|没能练|没时间练|没空练"
PATTERN = re.compile(
    rf"(?:我)?(?P<when>{WHEN})?,?(?:我)?(?:因为|由于|要)?(?P<cause>{CAUSE})(?:了|太晚|到很晚)?,?(?:所以|导致|就|又)?(?:我)?(?:{SKIP})(?:了)?[。.!]?"
)


def reported_skip(text, today, default=None):
    match = PATTERN.fullmatch(normalize(text))
    if not match:
        return None
    try:
        day = day_of(match["when"], today) if match["when"] else default or today
    except ValueError:
        return None
    if day > today or day < today - timedelta(days=365):
        return None
    return _event(
        "workout_skip",
        day,
        text,
        {"value": "skipped", "reason": match["cause"]},
        ttl=1,
        key=f"v3:workout_skip:{day}",
    )


def weekday(day):
    return "周" + "一二三四五六日"[date.fromisoformat(day).weekday()]


def occurrences(events, counts, today, reset):
    groups = defaultdict(dict)
    trained = set(counts)
    for e in events:
        if e["event_type"] == "workout_completion":
            trained.add(str(e["effective_from"].astimezone(TRAINING_TIMEZONE).date()))
    for e in events:
        if e["event_type"] != "workout_skip" or (reset and e["effective_from"] < reset):
            continue
        day = e["effective_from"].astimezone(TRAINING_TIMEZONE).date()
        if str(day) in trained or not 1 <= (today - day).days <= 28:
            continue
        # Recheck the confirmed wording, including older records without a reason code.
        # Relative dates are anchored at capture, never at replay.
        match = PATTERN.fullmatch(normalize(e["original_text"]))
        if match:
            groups[(day.weekday(), match["cause"])][str(day)] = e["event_id"]
    return groups


def outcomes(history, counts, today, reset):
    scores = Counter()
    summary = None
    covered = set()
    for h in reversed(history):
        replaced = covered.intersection(h["days"])
        if h["valid"]:
            covered.update(h["days"])
        if (
            h["kind"] != "RHYTHM"
            or not h["valid"]
            or h["stale"]
            or replaced
            or (reset and h["at"] < reset)
            or h["date"] in counts
        ):
            continue
        target = next(k for k, v in h["after"].items() if v)
        if not 0 <= (today - date.fromisoformat(target)).days <= 28:
            continue
        key = (weekday(h["date"]), weekday(target))
        if h["executed"]:
            scores[key] += 1
            result = "已设定的训练目标都已完成，下次会优先考虑这一天。"
        elif target == str(today):
            continue
        elif (h.get("completion") or {}).get("status") == "unknown" and any(
            item["id"] in session
            for session in counts.get(target, {}).values()
            for item in h["after"][target]
        ):
            result = "实际记录不足以核实全部目标，暂不判断效果。"
        elif any(
            item["id"] in session
            for session in counts.get(target, {}).values()
            for item in h["after"][target]
        ):
            scores[key] -= 1
            result = (
                "有训练记录，尚未核实全部组数、次数和重量目标。下次会优先看看其他空档。"
            )
        else:
            result = "还没看到对应动作的记录，暂不判断效果。"
        if summary is None:
            summary = f"上次从{key[0]}调到{key[1]}（{target[5:]}），{result}"
    return scores, summary


async def learning_reset(db, uid, moment):
    return await db.scalar(
        select(Metric.at)
        .where(
            Metric.user_id == uid,
            Metric.cohort == "learning",
            Metric.action == "on",
            Metric.at <= moment,
        )
        .order_by(Metric.at.desc())
        .limit(1)
    )


async def suggest(
    db,
    uid,
    snap,
    events,
    counts,
    history,
    log,
    validate,
    digest,
    moment,
    reset=None,
    *,
    trained_days=None,
):
    if not snap["learning_enabled"] or not snap["base"] or snap["blocked"]:
        return
    if (
        not any(h["kind"] == "RHYTHM" for h in history)
        and sum(e["event_type"] == "workout_skip" for e in events) < 3
    ):
        return
    today = date.fromisoformat(snap["today"])
    scores, summary = outcomes(history, counts, today, reset)
    snap["rhythm_result"] = summary
    if (
        snap["muted"]
        or any(
            p.payload_data["action"] == "dismiss"
            and p.payload_data["day"] == snap["today"]
            for p in log
        )
        or snap["active_session"]
        or snap["state"].get("free_note", {}).get("value", {}).get("no_adjust")
    ):
        return
    groups = occurrences(
        events, trained_days if trained_days is not None else counts, today, reset
    )
    days = {d["date"]: d for d in snap["week"]}
    recent = [
        p.payload_data
        for p in log
        if p.base_plan_fingerprint == snap["basis"]
        and p.created_at > moment - timedelta(days=7)
    ]
    undone = {p.get("undo") for p in recent}
    paused = {h["date"] for h in history if h["kind"] == "RHYTHM" and h["id"] in undone}
    paused.update(p["day"] for p in recent if p["action"] == "pass_rhythm")

    def available(d):
        return not (
            d["locked"]
            or d["done"]
            or d["override"]
            or d["proposal"]["action"] != "keep"
        )

    for (index, cause), proof in groups.items():
        if len(proof) < 3:
            continue
        source = snap["week"][(index - today.weekday()) % 7]
        k = source["date"]
        if not source["items"] or not available(source) or k in paused:
            continue
        state = project(events, date.fromisoformat(k))
        if (
            "available_time" in state
            or "workout_skip" in state
            or state.get("schedule_constraint", {}).get("value", {}).get("uncertain")
            or "free_note" in state
            or state.get("schedule_constraint", {}).get("value", {}).get("value")
            == "free"
        ):
            continue
        options = []
        for z, d in days.items():
            if z <= k or d["items"] or not available(d):
                continue
            signals = project(events, date.fromisoformat(z))
            constraint = signals.get("schedule_constraint", {}).get("value", {})
            if (
                constraint.get("uncertain")
                or constraint.get("value") == "busy"
                or any(
                    t in signals
                    for t in (
                        "workout_skip",
                        "workout_intention",
                        "free_note",
                        "subjective_fatigue",
                        "sleep",
                    )
                )
            ):
                continue
            if z == snap["week"][-1]["date"] and snap["week"][0]["base"]:
                continue
            try:
                validate(days, {k: [], z: source["items"]})
            except HTTPException:
                continue
            score = scores[(weekday(k), weekday(z))]
            free = constraint.get("value") == "free" or "available_time" in signals
            options.append((not free, -score, z))
        if not options:
            continue
        _, neg, z = min(options)
        reason = f"近四周有 {len(proof)} 个{weekday(k)}，你说因{cause}没练。"
        if neg < 0:
            reason += f"之前调到{weekday(z)}后完成过全部组数。"
        reason += f"这次要从 {k[5:]} 调到{weekday(z)} {z[5:]} 吗？"
        changes = {k: [], z: source["items"]}
        snap["candidates"].append(
            {
                "day": k,
                "action_type": "RHYTHM",
                "affected_dates": [k, z],
                "original_plan": {k: source["items"], z: []},
                "proposed_plan": changes,
                "reason": reason,
                "evidence_ids": list(proof.values()),
                "constraints": {t: days[t]["cap"] for t in changes},
                "requires_confirmation": True,
                "expiration_time": (
                    start_of(str(today + timedelta(days=1)))
                ).isoformat(),
                "id": digest(
                    [snap["revision"], "RHYTHM", changes, sorted(proof.values())]
                )[:20],
                "score": 0,
                "alternative_options": [],
                "observed_dates": sorted(proof),
            }
        )
        return
