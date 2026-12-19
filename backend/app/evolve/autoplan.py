"""Execute one bounded weekly edit on a newly confirmed memory."""

from datetime import date

from app.evolve import rolling
from app.evolve.state import project


def eligible(s, ids, *, include_review=False):
    if (
        s.get("auto_enabled") is False
        or s["blocked"]
        or not s["base"]
        or any(d["restore"] for d in s["week"])
    ):
        return []
    fresh = set(ids)
    events = s["events"]
    if any(
        e["event_id"] in fresh
        and (
            e["event_type"] in {"correction", "workout_intention"}
            or e["structured_fields"].get("no_adjust")
            or e["structured_fields"].get("uncertain")
            or e["structured_fields"].get("tentative")
        )
        for e in events
    ):
        return []
    days = {d["date"]: d for d in s["week"]}
    # Do not silently pick a lower-ranked reduction instead of a proposed rotation.
    for day in days:
        first = next((c for c in s["candidates"] if c["day"] == day), None)
        if (
            first
            and first["action_type"] == "RESCHEDULE"
            and len(first["affected_dates"]) >= 3
            and fresh.intersection(first["evidence_ids"])
        ):
            return [first] if include_review else []
    options = []
    for c in s["candidates"]:
        kind = c["action_type"]
        if kind not in {
            "SHORTEN",
            "REDUCE",
            "SWAP",
            "POSTPONE",
            "RESCHEDULE",
            "REORDER",
        }:
            continue
        # Cross-day rotations and chains always require a manual review.
        if kind == "RESCHEDULE" and len(c["affected_dates"]) >= 3:
            continue
        relevant = bool(fresh.intersection(c["evidence_ids"]))
        if any(
            days[k]["done"]
            or days[k]["locked"]
            or days[k]["override"]
            or days[k]["proposal"]["action"] == "ask"
            for k in c["affected_dates"]
        ):
            continue
        if any(
            x["action_type"] == "ASK" and x["day"] in c["affected_dates"]
            for x in s["candidates"]
        ):
            continue
        # A new time limit cannot silently approve an older pending reduction.
        if kind == "SHORTEN" and any(
            not fresh.intersection(days[k]["proposal"]["evidence"])
            for k in c["affected_dates"]
        ):
            continue
        before, after = c["original_plan"], c["proposed_plan"]
        if kind in {"POSTPONE", "RESCHEDULE"}:
            # Move only to a day explicitly remembered as available.
            if sum(map(bool, before.values())) != sum(map(bool, after.values())):
                continue
            dest = next(
                (k for k, v in after.items() if v and v == before[c["day"]]), None
            )
            if not dest or dest == c["day"]:
                continue
            state = project(events, date.fromisoformat(dest))
            free = state.get("available_time")
            if not free or free["value"]["minutes"] == 0:
                continue
            relevant = relevant or free["correct"] in fresh
        elif (
            kind == "REDUCE"
            and days[c["day"]]["proposal"]["action"] != "short"
            or kind == "SHORTEN"
            and not all(after.values())
        ):
            continue
        if relevant:
            options.append(c)
    return options


async def adjust(db, uid, pid, ids, selection):
    s, info = selection if selection else (await rolling.schedule(db, uid), None)
    from app.evolve import ranking

    options = [
        c for c in eligible(s, ids, include_review=True) if ranking.compatible(s, c)
    ]
    if not options:
        return
    paused = set(s.get("paused_actions", []))
    if options[0]["action_type"] in paused:
        return
    options = [c for c in options if c["action_type"] not in paused]
    chosen = options[0]
    review = (
        chosen["action_type"] == "RESCHEDULE" and len(chosen["affected_dates"]) >= 3
    )
    if review and selection:
        return
    if selection:
        choice = ((info or {}).get("output") or {}).get("choice")
        chosen = next((c for c in options if c["id"] == choice), None)
        if not chosen:
            return
    token = None
    if not selection:
        from app.evolve import personal_ai

        if personal_ai.available():
            data = personal_ai.planning_menu(s, options)
            if not data:
                return
            token, code = await personal_ai.pick(db, uid, "plan", data, data)
            if token:
                if code == "Q":
                    if (await rolling.schedule(db, uid))["revision"] != s[
                        "revision"
                    ] or token != await personal_ai.current(db, uid):
                        return
                    return {
                        "question": f"{chosen['day']} 的训练可以换到哪天？请说出具体日期和可练分钟数，也可以先保持原计划。"
                    }
                proposed = personal_ai.resolve_plan(s, options, data, code)
                if not proposed:
                    return
                if proposed != chosen and (
                    ranking.automatic(s, [chosen, proposed])[0] != proposed
                    or chosen["action_type"] in {"SWAP", "RESCHEDULE"}
                    or not set(chosen["affected_dates"])
                    <= set(proposed["affected_dates"])
                ):
                    return
                chosen = proposed
    if review:
        if (
            not token
            or (await rolling.schedule(db, uid))["revision"] != s["revision"]
            or token != await personal_ai.current(db, uid)
        ):
            return
        return {
            "review": True,
            "day": chosen["day"],
            "kind": chosen["action_type"],
            "source": "model",
            "candidate_id": chosen["id"],
        }
    source = "model" if selection or token else "local"
    body = rolling.Change(
        action="candidate",
        candidate_id=chosen["id"],
        day=chosen["day"],
        revision=s["revision"],
        request_id="auto_" + rolling.digest(pid),
    )
    await rolling.apply(db, uid, body, automatic=source, permission_revision=token)
    return {
        "day": chosen["day"],
        "source": source,
        "days": chosen["affected_dates"],
        "reason": chosen["reason"],
        "kind": chosen["action_type"],
    }
