"""Rank server-generated alternatives, preserving original menu IDs."""

from app.evolve.daily import duration

RULES = (
    '只输出 JSON {"choice":"编号"}。菜单每行是[距今天数,分钟上限,原时长,新时长]，null 为不限。'
    "新时长超限必淘汰。先解决最多个超限日，再保留完整训练，再减少改动。"
    "例如互换保留两练优于砍组；两个限时日不可只解决一天。若无解选 KEEP。"
)


def priority(value):
    kind, days = value
    covered = sum(
        cap is not None and before > cap >= after for _, cap, before, after in days
    )
    lost = sum(before - after for _, _, before, after in days)
    return covered, -max(0, lost), kind in ("SWAP", "RESCHEDULE"), -len(days)


def rank(menu):
    return dict(sorted(menu.items(), key=lambda pair: priority(pair[1]), reverse=True))


def compatible(snapshot, candidate):
    """Every editable time conflict must be resolved in a single automatic operation."""
    after = candidate["proposed_plan"]
    return all(
        d["locked"]
        or d["done"]
        or d["cap"] is None
        or duration(after.get(d["date"], d["items"])) <= d["cap"]
        for d in snapshot["week"]
    )


def automatic(snapshot, options):
    if not options:
        return []
    rows = [x for x in options if compatible(snapshot, x)]

    def score(c):
        days = [
            [i, d["cap"], duration(d["items"]), duration(c["proposed_plan"][d["date"]])]
            for i, d in enumerate(snapshot["week"])
            if d["date"] in c["proposed_plan"]
        ]
        return priority((c["action_type"], days)), c.get("score", 0)

    return sorted(rows, key=score, reverse=True)
