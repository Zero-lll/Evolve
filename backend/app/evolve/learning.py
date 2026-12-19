"""Derive tentative preferences from owner-scoped, dated observations."""

import hashlib
import json
import re
from collections import Counter
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import delete, select

from app.evolve.events import Metric, track
from app.evolve.memory import now, start_of
from app.models.agent import AgentProposal
from app.services.training_lifecycle import lock_training_user


def estimate(samples, moment, method="window"):
    rows = sorted(
        (at, k, v) for at, k, v in samples if moment - timedelta(days=28) < at <= moment
    )
    if method == "window":
        rows = rows[-6:]
    weights = Counter()
    for at, _, choice in rows:
        weights[choice] += (
            2 ** (-((moment - at).total_seconds() / 86400) / 5)
            if method == "decay"
            else 1
        )
    if len(rows) < 4 or rows[-1][0] <= moment - timedelta(days=10):
        return None
    choice, w = weights.most_common(1)[0]
    mass = sum(weights.values())
    conf = (w + 1) / (mass + 2) if method == "bayes" else w / mass
    support = [key for _, key, v in rows if v == choice]
    against = [key for _, key, v in rows if v != choice]
    if (
        conf < 0.68
        or len(support) < 3
        or (method == "decay" and all(v != choice for _, _, v in rows[-2:]))
    ):
        return None
    return {
        "choice": choice,
        "confidence": round(conf, 3),
        "support": support,
        "against": against,
        "n": len(rows),
        "updated": rows[-1][0],
        "expires": min(
            rows[-1][0] + timedelta(days=10), rows[0][0] + timedelta(days=28)
        ),
    }


def inference(uid, kind, samples, moment):
    item = estimate(samples, moment)
    if not item:
        return None
    rows = sorted(x for x in samples if moment - timedelta(days=28) < x[0] <= moment)
    first = next(
        (
            at
            for i, (at, _, _) in enumerate(rows)
            if (estimate(rows[: i + 1], at) or {}).get("choice") == item["choice"]
        ),
        moment,
    )
    version = hashlib.sha256(
        json.dumps([uid, kind, rows, "window-v1"], default=str).encode()
    ).hexdigest()[:24]
    return dict(
        item,
        user_id=uid,
        kind=kind,
        first=first,
        status="pending",
        version=version,
        algorithm="window-v1",
    )


async def build(
    db,
    uid,
    moment,
    times,
    decisions,
    followups,
    profile,
    movements,
    *,
    closed_sessions=(),
    weekday_sources=None,
):
    events = list(
        await db.scalars(
            select(Metric)
            .where(
                Metric.user_id == uid, Metric.cohort == "learning", Metric.at <= moment
            )
            .order_by(Metric.at.desc(), Metric.id.desc())
        )
    )
    if any(x.action == "off" for x in events):
        return {"enabled": False, "items": []}
    since = next(
        (x.at for x in events if x.action == "on"), moment - timedelta(days=28)
    )
    daily = {}
    for row in sorted(times):
        if row[0] >= since:
            daily.setdefault(row[0].date(), row)
    groups = {"time": list(daily.values())}
    for row in decisions:
        f = row.value_data["fields"]
        if row.confirmed_at < since:
            continue
        category = "weekly" if f.get("weekly") else "sets"
        groups.setdefault(category, []).append(
            (row.confirmed_at, row.id, "采纳" if f["decision"] == "confirm" else "保留")
        )
    for x in events:
        if (
            x.action == "observe"
            and x.at >= since
            and (
                x.source in ("order", "duration", "swap", "morning", "evening")
                or x.source in movements
            )
        ):
            groups.setdefault(x.source, []).append((x.at, x.id, x.flow))
    items = []
    for kind, rows in groups.items():
        item = inference(uid, kind, rows, moment)
        if not item:
            continue
        item["movement"] = movements.get(kind)
        key = kind + "|" + item["choice"]
        control = next(
            (
                x
                for x in events
                if x.source == kind
                and x.action in ("accept", "reject", "correct")
                and x.at >= since
            ),
            None,
        )
        if control and control.flow.split(":")[0] == key:
            item["status"] = control.action
            if control.action == "accept" and not set(item["support"]).intersection(
                control.flow.split(":")[1:]
            ):
                item["status"] = "pending"
        if item["movement"] and any(
            x["topic"] in ("preference", "state") and item["movement"] in x["text"]
            for x in profile
        ):
            item["status"] = "explicit"
        if kind in ("time", "morning", "evening") and any(
            x["topic"] in ("preference", "routine")
            and re.search("早|晚|上午|下午|中午|夜间", x["text"])
            for x in profile
        ):
            item["status"] = "explicit"
        item["executed"] = len(set(item["support"]) & set(followups))
        items.append(item)
    result = {"enabled": True, "items": items}
    if movements:
        result["movements"] = movements
    reset = next((x.at for x in events if x.action == "on"), None)
    dates = {
        key: d
        for key, d in closed_sessions
        if reset is None or start_of(str(d)) >= reset
    }
    if weekday_sources is not None:
        weekday_sources.extend(dates)
    counts = Counter(d.weekday() for d in set(dates.values()))
    labels = [
        f"周{'一二三四五六日'[i]}（{counts[i]}/4 周）"
        for i in range(7)
        if counts[i] >= 3
    ]
    if labels:
        result["weekday_summary"] = "过去四个完整周，你常在这些日子训练。 " + "、".join(
            labels
        )
    return result


async def feedback(db, uid, body):
    from app.evolve.patterns import review

    await lock_training_user(db, uid)
    moment = now()
    action = body.action
    kind = body.kind
    flow = None
    if action in ("shown", "reviewed"):
        proposal = await db.scalar(
            select(AgentProposal).where(
                AgentProposal.id == body.version, AgentProposal.user_id == uid
            )
        )
        if not proposal or not proposal.coach_basis:
            return
        track(db, uid, "advice_" + action, flow=proposal.id)
        await db.commit()
        return
    owned = (Metric.user_id == uid, Metric.cohort == "learning")
    if action in ("off", "on"):
        if action == "on" and not await db.scalar(
            select(Metric.id).where(*owned, Metric.action == "off")
        ):
            return
        await db.execute(delete(Metric).where(*owned))
    else:
        state = (await review(db, uid))["learning"]
        if not state["enabled"]:
            raise HTTPException(409, "学习已关闭")
        if body.movement:
            if kind != "swap" or body.movement not in state.get("movements", {}):
                raise HTTPException(409, "动作依据已变化")
            kind = body.movement
        if action == "observe":
            if (
                body.kind not in ("order", "duration", "swap", "morning", "evening")
                or not body.choice
            ):
                raise HTTPException(422, "请选择反馈类型和结果")
            if await db.scalar(
                select(Metric.id).where(
                    *owned,
                    Metric.source == kind,
                    Metric.action == "observe",
                    Metric.at > moment - timedelta(hours=20),
                )
            ):
                raise HTTPException(409, "本次反馈已记录，稍后再补充")
            if body.choice in ("临时", "器械"):
                return
            flow = body.choice
        else:
            item = next(
                (
                    x
                    for x in state["items"]
                    if x["version"] == body.version and x["kind"] == kind
                ),
                None,
            )
            if not item or item["status"] == "explicit":
                raise HTTPException(409, "依据已变化，请刷新")
            flow = kind + "|" + item["choice"] + ":" + item["support"][-1]
    db.add(
        Metric(
            user_id=uid,
            cohort="learning",
            action=action,
            source=kind,
            flow=flow,
            at=moment,
        )
    )
    await db.commit()
