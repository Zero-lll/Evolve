"""Project committed events into date-scoped signals; never materialize a health score."""

from collections import defaultdict
from datetime import timedelta

from app.evolve.fragments import envelope
from app.evolve.memory import start_of


def project(events, day):
    at = start_of(str(day))
    groups = defaultdict(list)
    for e in events:
        if e["effective_from"] > at or (
            e["effective_until"] and e["effective_until"] <= at
        ):
            continue
        k = e["event_type"]
        fields = e["structured_fields"]
        if k == "subjective_fatigue" and fields.get("exercise"):
            k = "movement:" + fields["exercise"]
        if k == "preference":
            k += ":" + e["event_id"]
        groups[k].append(e)
    state = {}
    for k, items in groups.items():
        items.sort(key=lambda e: (e["effective_from"], e["reported_at"]), reverse=True)
        x = items[0]
        age = (at - x["effective_from"]).days
        f = x["structured_fields"]
        count = len(
            {
                e["effective_from"]
                for e in items
                if e["structured_fields"].get("state") == f.get("state")
            }
        )
        state[k] = {
            "value": f or x["original_text"],
            "updated": x["reported_at"],
            "until": x["effective_until"],
            "source": x["source"],
            "evidence": [e["event_id"] for e in items],
            "confidence": x["confidence"],
            "trend": "repeated" if count >= 2 else "single",
            "age": age,
            "correct": x["event_id"],
        }
    constraint = state.get("schedule_constraint")
    time = state.get("available_time")
    if (
        constraint
        and time
        and constraint["updated"] < time["updated"]
        and constraint["value"].get("uncertain")
    ):
        del state["schedule_constraint"]
    return state


def summarize(rows, day, report, plan, actual):
    events = [envelope(r) for r in rows]
    state = project(events, day)
    for key, value, ids in [
        ("behavior", report["learning"]["items"], report["source_ids"]),
        ("performance", report["performance"], report["source_ids"]),
        ("completion", report["weeks"], report["source_ids"]),
        ("plan", plan, [plan["id"]] if plan else []),
    ]:
        state[key] = {
            "value": value,
            "evidence": ids,
            "source": "records",
            "trend": "window",
            "updated": str(day),
            "until": str(day + timedelta(days=1)),
            "confidence": None,
            "correct": None,
        }
    return events, state
