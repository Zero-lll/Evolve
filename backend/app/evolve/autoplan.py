"""Execute one bounded weekly edit on a newly confirmed memory."""

from datetime import date

from app.evolve import rolling
from app.evolve.state import project


def eligible(s, ids):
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
        )
        for e in events
    ):
        return []
    days = {d["date"]: d for d in s["week"]}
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
    options = eligible(s, ids)
    if not options:
        return
    chosen = options[0]
    if selection:
        choice = ((info or {}).get("output") or {}).get("choice")
        chosen = next((c for c in options if c["id"] == choice), None)
        if not chosen:
            return
    source = "model" if selection else "local"
    body = rolling.Change(
        action="candidate",
        candidate_id=chosen["id"],
        day=chosen["day"],
        revision=s["revision"],
        request_id="auto_" + rolling.digest(pid),
    )
    await rolling.apply(db, uid, body, automatic=source)
    return {
        "day": chosen["day"],
        "source": source,
        "days": chosen["affected_dates"],
        "reason": chosen["reason"],
        "kind": chosen["action_type"],
    }
