"""A pure, date-local policy shared by production, replay and offline evaluation."""

from math import ceil


def duration(items):
    return (
        0
        if not items
        else 5 + sum(ceil(x["sets"] * (60 + (x.get("rest") or 0)) / 60) for x in items)
    )


def fit(items, limit):
    out = []
    for item in items:
        for n in range(item["sets"], 0, -1):
            candidate = [*out, {**item, "sets": n}]
            if duration(candidate) <= limit:
                out = candidate
                break
        else:
            break
    return out


def recommend(base, state, *, done=False, locked=False, version=2):
    result = {
        "action": "keep",
        "items": base,
        "reason": "",
        "evidence": [],
        "cap": None,
    }
    time = state.get("available_time")
    cap = time["value"]["minutes"] if time else None
    result["cap"] = cap
    if done or locked or not base:
        return result

    def suggest(key, kind, reason, items):
        return dict(
            result,
            action=kind,
            reason=reason,
            evidence=state[key]["evidence"],
            items=items,
        )

    if state.get("schedule_constraint", {}).get("value", {}).get("uncertain"):
        return suggest(
            "schedule_constraint",
            "ask",
            "这天的时间还没确定，要等你确认再调整吗？",
            base,
        )
    if "workout_skip" in state:
        return suggest(
            "workout_skip", "rest", "你说这次没练，保留休息，不叠加到明天。", []
        )
    if cap is not None and duration(base) > cap:
        trimmed = fit(base, cap)
        return suggest(
            "available_time",
            "short" if trimmed else "rest",
            f"这天只有 {cap} 分钟，按原顺序保留能完成的内容。"
            if trimmed
            else "可用时间不足，建议休息或另选一天。",
            trimmed,
        )
    intent = state.get("workout_intention", {}).get("value", {})
    if intent.get("value") == "low" and intent.get("phase") != "before":
        return suggest(
            "workout_intention", "ask", "今天想休息、精简，还是照常练？尚未取消。", base
        )
    for key in ("subjective_fatigue", "sleep"):
        item = state.get(key)
        if item and item["value"].get("state") in ("hard", "poor") and item["age"] <= 1:
            recovered = state.get("recovery_feedback")
            if recovered and recovered["updated"] > item["updated"]:
                continue
            return suggest(
                key,
                "short",
                "最近连续反馈吃力或睡眠不足，先确认今天感受。"
                if item["trend"] == "repeated"
                else "近期反馈吃力或睡眠不足，只精简这次。",
                [{**x, "sets": max(1, x["sets"] - 1)} for x in base],
            )
    for x in base:
        key = "movement:" + x["name"]
        if (
            state.get(key, {}).get("value", {}).get("state") == "hard"
            and state[key]["age"] <= 1
        ):
            return suggest(
                key,
                "short",
                x["name"] + "反馈吃力，仅调整该动作。",
                [{**y, "sets": max(1, y["sets"] - 1)} if y == x else y for y in base],
            )
    return result
