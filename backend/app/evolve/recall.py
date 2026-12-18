"""Rank confirmed memories from structured and optional vector searches."""

from sqlalchemy import func, select

from app.evolve.inference import embed
from app.evolve.memory import live, owned
from app.models.agent import AgentMemory as Memory


async def recall(db, uid, query, *, topics, moment, day=None):
    """Bound both branches before union. Scope, confirmation and TTL apply to each."""
    scope = live(uid, moment)
    if day:
        # A dated historical question can read a past state; advice never supplies day.
        scope = (*owned(uid), Memory.value_data["date"].astext == day.isoformat())
    scope = (*scope, Memory.occurred_at <= moment)
    topic = Memory.value_data["topic"].astext
    recent = (
        select(
            Memory.id,
            func.row_number()
            .over(
                partition_by=topic,
                order_by=(Memory.occurred_at.desc(), Memory.updated_at.desc()),
            )
            .label("n"),
        )
        .where(*scope, topic.in_(topics))
        .subquery()
    )
    exact = (
        select(Memory)
        .join(recent, recent.c.id == Memory.id)
        .where(*scope, recent.c.n <= 6)
    )
    rows = (await db.scalars(exact)).all()
    matches = {x.id: x for x in rows}
    scores = {}
    vector = await embed(query)
    if vector is not None:
        distance = Memory.embedding.cosine_distance(vector)
        rank = (
            select(Memory, distance)
            .where(*scope, Memory.embedding.is_not(None))
            .order_by(distance)
            .limit(8)
        )
        for row, delta in await db.execute(rank):
            if delta <= 0.5:
                scores[row.id] = round(1 - delta, 4)
                matches[row.id] = row

    def priority(row):
        age = max((moment - row.occurred_at).days, 0)
        topic = row.value_data["topic"]
        relevant = 2 if topic in topics else 0
        recovery = 2 if topic in ("sleep", "effort", "state") and topic in topics else 0
        return (
            relevant
            + recovery
            + scores.get(row.id, 0) * 0.5
            + 0.2 * float(row.value_data.get("importance", 0.45))
            + 0.25
            * len(set(query) & set(row.value_data.get("evidence", "")))
            / max(len(set(query)), 1)
            + row.confidence * 0.3
            + 0.6 / (1 + age / 5),
            row.created_at,
        )

    ordered = sorted(matches.values(), key=priority, reverse=True)
    return ordered, scores, "hybrid" if vector is not None else "structured"
