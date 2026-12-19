"""Bounded local search over one weekly snapshot. Never consume client-supplied exercises."""

from datetime import date, timedelta

from fastapi import HTTPException

from app.evolve.daily import duration, fit
from app.evolve.execution import route_key
from app.evolve.reorder import rotation
from app.services.training_lifecycle import TRAINING_TIMEZONE


def build(snapshot, validate, digest):
    days = {d["date"]: d for d in snapshot["week"]}
    today = snapshot["today"]
    limit = (
        date.fromisoformat(today) + timedelta(days=1)
    ).isoformat() + "T00:00:00+08:00"
    if snapshot["blocked"] or not snapshot["base"]:
        return []
    history = snapshot["history"]
    decisions = [
        h.get("kind")
        for h in history
        if snapshot.get("learning_enabled", True)
        and h["valid"]
        and h["executed"]
        and not h.get("automatic")
    ]
    events = snapshot["events"]
    results = []
    if any(
        e["event_type"] == "free_note"
        and e["structured_fields"].get("no_adjust")
        and e["effective_from"].astimezone(TRAINING_TIMEZONE).date().isoformat()
        == today
        for e in events
    ):
        return []
    from app.evolve.state import project

    current = {k: project(events, date.fromisoformat(k)) for k in days}
    free_days = set()
    uncertain = set()
    busy = set()
    tired = set()
    fixed = set()
    preserve = set()
    availability = {}
    for when, signals in current.items():
        constraint = signals.get("schedule_constraint", {}).get("value", {})
        time = signals.get("available_time")
        if time:
            availability[when] = time["correct"]
            if time["value"].get("fixed_day"):
                fixed.add(when)
            if time["value"].get("preserve"):
                preserve.add(when)
            if time["value"]["minutes"] != 0:
                free_days.add(when)
        if constraint.get("uncertain") or (time and time["value"].get("tentative")):
            uncertain.add(when)
        if constraint.get("value") == "free":
            free_days.add(when)
        if (constraint.get("value") == "busy" or constraint.get("window")) and (
            not time or time["updated"] < signals["schedule_constraint"]["updated"]
        ):
            busy.add(when)
            free_days.discard(when)
        if any(
            signals.get(t, {}).get("value", {}).get("state") == v
            for t, v in (("subjective_fatigue", "hard"), ("sleep", "poor"))
        ):
            tired.add(when)
    excluded = uncertain | busy
    conflicts = [
        z
        for z, b in days.items()
        if z not in excluded
        and b["cap"] is not None
        and duration(b["items"]) > b["cap"]
        and not b["locked"]
        and not b["done"]
        and not b["override"]
        and b["proposal"]["action"] in ("rest", "short")
    ]

    for k, d in days.items():
        if d["locked"] or d["done"]:
            continue
        p = d["proposal"]
        scoped = [
            e
            for e in events
            if e["effective_from"].astimezone(TRAINING_TIMEZONE).date().isoformat() == k
        ]

        def add(kind, changes, reason, proof=None, priority=0, *, k=k, p=p):
            if fixed.intersection(changes) and kind in (
                "SWAP",
                "RESCHEDULE",
                "POSTPONE",
            ):
                return
            if preserve.intersection(changes):
                remaining = list(changes.values())
                for t in preserve.intersection(changes):
                    if days[t]["items"] not in remaining:
                        return
                    remaining.remove(days[t]["items"])
            if uncertain.intersection(changes):
                return
            if any(
                t in excluded and items and items != days[t]["items"]
                for t, items in changes.items()
            ):
                return
            if any(days[t]["override"] for t in changes):
                return
            if any(
                after and days[t]["proposal"]["action"] == "rest"
                for t, after in changes.items()
            ):
                return
            if changes and all(days[t]["items"] == v for t, v in changes.items()):
                return
            try:
                validate(days, changes)
            except HTTPException:
                return
            keys = list(changes) or [k]
            original = {z: days[z]["items"] for z in keys}
            after = changes or original
            rank = priority + min(2, decisions.count(kind)) - len(keys)
            evidence = list(proof if proof is not None else p["evidence"])
            if kind in ("RESCHEDULE", "SWAP", "POSTPONE"):
                evidence.extend(availability[z] for z in keys if z in availability)
            result = {
                "day": k,
                "action_type": kind,
                "affected_dates": keys,
                "original_plan": original,
                "proposed_plan": after,
                "reason": reason,
                "evidence_ids": list(dict.fromkeys(evidence)),
                "constraints": {z: days[z]["cap"] for z in keys},
                "requires_confirmation": True,
                "expiration_time": limit,
                "id": digest([snapshot["revision"], k, kind, after])[:20],
                "score": rank,
            }
            if not any(r["id"] == result["id"] for r in results):
                results.append(result)

        if k in uncertain:
            add(
                "ASK",
                {},
                "这天时间还不确定，确认后再调整吗？",
                [
                    e["event_id"]
                    for e in scoped
                    if e["structured_fields"].get("uncertain")
                ],
                25,
            )
            continue
        if len(conflicts) > 1 and k == conflicts[0]:
            batch = conflicts
            proposed = {z: days[z]["proposal"]["items"] for z in batch}
            proof = list(
                dict.fromkeys(i for z in batch for i in days[z]["proposal"]["evidence"])
            )
            rotated = rotation(days, conflicts, excluded | tired | fixed, validate)
            if rotated:
                add(
                    "RESCHEDULE",
                    rotated,
                    "错开限时日，保留全部动作和组数。请核对各天安排。",
                    proof,
                    24,
                )
            add(
                "SHORTEN" if all(proposed.values()) else "RESCHEDULE",
                proposed,
                "按每天的时间分别安排，其他日期保持不变。",
                proof,
                18,
            )
        if d.get("restore"):
            add(
                "RESTORE", {}, "之前的依据已经更正。要恢复调整前的安排吗？", priority=20
            )
            continue
        if d["override"]:
            continue
        items = d["items"]
        cap = d["cap"]
        if any(
            e["event_type"] == "free_note" and e["structured_fields"].get("no_adjust")
            for e in scoped
        ):
            continue
        if p["action"] in ("rest", "short", "ask"):
            skip = p["action"] == "rest"
            if p["action"] == "ask":
                add("ASK", {}, p["reason"], priority=10)
                shorter = fit(items, max(5, duration(items) // 2))
                if shorter:
                    add(
                        "SHORTEN",
                        {k: shorter},
                        "只保留前半段，今天少做几组。",
                        priority=6,
                    )
            if p["action"] == "short":
                add(
                    "SHORTEN" if cap is not None else "REDUCE",
                    {k: p["items"]},
                    p["reason"],
                    priority=16 if k in tired else 10,
                )
            if skip or p["action"] == "ask" or cap is not None:
                add(
                    "REST",
                    {k: []},
                    p["reason"] if skip else "只休息这一次，其他日子照常。",
                    priority=5,
                )
                if (
                    len(conflicts) == 1
                    and k == conflicts[0]
                    and k not in tired | fixed
                    and not skip
                ):
                    rotated = rotation(
                        days, conflicts, excluded | tired | fixed, validate
                    )
                    if rotated and len(rotated) > 2:
                        add(
                            "RESCHEDULE",
                            rotated,
                            "直接互换无法满足限时，轮换后可保留所有训练。请核对。",
                            priority=21,
                        )
                for z, b in days.items():
                    if (
                        z in excluded
                        or z <= k
                        or b["done"]
                        or b["locked"]
                        or b["override"]
                    ):
                        continue
                    if not b["items"]:
                        add(
                            "POSTPONE",
                            {k: [], z: items},
                            f"把这次移到 {z[5:]}，保留其余训练。",
                            priority=(9 if skip else 5) + (4 if z in free_days else 0),
                        )
                    elif cap and duration(b["items"]) <= cap:
                        add(
                            "SWAP",
                            {k: b["items"], z: items},
                            f"和 {z[5:]} 互换，保留两次训练。",
                            priority=13,
                        )
                    elif skip and b["items"]:
                        for y, r in days.items():
                            if y > z and not r["items"]:
                                add(
                                    "RESCHEDULE",
                                    {k: [], z: items, y: b["items"]},
                                    f"本次放到 {z[5:]}，原训练顺延到 {y[5:]}。",
                                    priority=14 if z in free_days else 7,
                                )
        if (
            k in preserve
            and p["action"] in ("short", "rest")
            and not any(
                k in r["affected_dates"]
                and r["action_type"] in {"SWAP", "RESCHEDULE", "POSTPONE"}
                for r in results
            )
        ):
            add("ASK", {}, "保留全部内容需要另选时间，哪天方便？", priority=12)
        for e in scoped:
            f = e["structured_fields"]
            proof = [e["event_id"]]
            if e["event_type"] == "schedule_constraint" and f.get("window"):
                add(
                    "ASK",
                    {},
                    f"这天只有{f['window']}有空，要把训练放在这个时段吗？",
                    proof,
                    7,
                )
            if f.get("request") == "reorder" and len(items) > 1:
                add("REORDER", {k: items[::-1]}, "反转今天的动作顺序。", proof, 8)
            if f.get("request") == "substitute" and items:
                for z, b in days.items():
                    if (
                        z != k
                        and b["items"]
                        and b["items"][0]["id"] not in {x["id"] for x in items}
                    ):
                        add(
                            "SUBSTITUTE",
                            {k: [b["items"][0], *items[1:]]},
                            "首项改用计划内的" + b["items"][0]["name"] + "，其余不变。",
                            proof,
                            8,
                        )
            if f.get("question"):
                add("ASK", {}, f["question"], proof, 11)
        if k == today and snapshot["weekly"] and p["action"] == "keep":
            add(
                "REVIEW_LONG_TERM",
                {},
                "结合四周执行情况，去成长页比较训练频率。",
                snapshot["state"]["completion"]["evidence"],
                3,
            )
            if items and p["action"] == "keep":
                add(
                    "REDUCE",
                    {k: [{**x, "sets": max(1, x["sets"] - 1)} for x in items]},
                    "也可以只把今天的每个动作减少一组。",
                    priority=1,
                )
        for item in items:
            positive = [
                e
                for e in events
                if e["event_type"] == "workout_performance"
                and (
                    not e.get("effective_until")
                    or e["effective_until"]
                    .astimezone(TRAINING_TIMEZONE)
                    .date()
                    .isoformat()
                    > today
                )
                and e["structured_fields"].get("exercise_id") == item["id"]
                and e["structured_fields"].get("delta", 0) > 0
                and e["effective_from"].astimezone(TRAINING_TIMEZONE).date().isoformat()
                <= today
            ]
            if (
                len({e["effective_from"].date() for e in positive}) >= 2
                and p["action"] == "keep"
                and not any(r["action_type"] == "PROGRESS" for r in results)
            ):
                add(
                    "PROGRESS",
                    {},
                    "多次自述超额，先核对重量和组次，再考虑增加一次重复。不会自动加重。",
                    [e["event_id"] for e in positive],
                    4,
                )
    # Personal history breaks ties only within the same action and priority.
    routes = (
        snapshot.get("routes", {}) if snapshot.get("learning_enabled", True) else {}
    )

    def tie(c):
        if c["action_type"] not in ("SWAP", "POSTPONE"):
            return (0, 0)
        source = c["day"]
        target = next(z for z in c["affected_dates"] if z != source)
        key = route_key(c["action_type"], source, target, c["original_plan"][source])
        return (int(target in free_days), routes.get(key, 0))

    final = []
    for k in days:
        group = sorted([r for r in results if r["day"] == k], key=lambda r: -r["score"])
        picked = []
        for r in group:
            if r["action_type"] in ("SWAP", "POSTPONE") and not any(
                x["action_type"] == r["action_type"] for x in picked
            ):
                peers = [
                    x
                    for x in group
                    if x["action_type"] == r["action_type"] and x["score"] == r["score"]
                ]
                best = max(peers, key=tie)
                if best != r and tie(best)[0] == tie(r)[0]:
                    best["reason"] += (
                        " 近四周，同样调期后有多次完成目标组数的记录。"
                        if tie(best)[1] > 0
                        else " 近四周，另一个时段多次只记录到部分目标组数。"
                    )
                r = best
            if (
                r["action_type"] not in {x["action_type"] for x in picked}
                and len(picked) < 3
            ):
                picked.append(r)
        for r in picked:
            r["alternative_options"] = [x["id"] for x in picked if x != r]
        final.extend(picked)
    return final
