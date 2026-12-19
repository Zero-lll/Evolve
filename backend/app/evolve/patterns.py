"""Compute behavior from surviving owner records. Never persist inferred preferences."""

import hashlib
import json
from collections import Counter, defaultdict
from datetime import timedelta
from statistics import mean

from sqlalchemy import select

from app.evolve.completion import actual_sets, evaluate
from app.evolve.memory import now, owned, start_of
from app.models.agent import AgentMemory as Memory
from app.models.profile import WeightLog
from app.models.workout import (
    PlannedExercise,
    SessionExercise,
    WorkoutPlan,
    WorkoutSession,
)
from app.services.training_lifecycle import TRAINING_TIMEZONE, training_today
from app.services.workout_queries import sets_metrics


def frequency(today, dates, goal):
    """Closed local weeks. A second session on the same day never fills a second planned day."""
    end = today - timedelta(days=today.weekday())
    start = end - timedelta(weeks=4)
    counts = [0] * 4
    for day in set(dates):
        if start <= day < end:
            counts[(day - start).days // 7] += 1
    rate = (
        round(100 * sum(min(goal, n) for n in counts) / (4 * goal), 2) if goal else None
    )
    enough = sum(n > 0 for n in counts) >= 3 and sum(counts) >= 6
    avg = mean(counts)
    suggested = (
        max(1, round(avg))
        if enough and goal and avg <= goal - 1 and rate < 85
        else None
    )
    return {
        "start": str(start),
        "through": str(end - timedelta(days=1)),
        "weeks": counts,
        "average": avg,
        "target": goal,
        "completion_pct": rate,
        "sample": sum(counts),
        "confidence": "中" if enough else "不足",
        "suggested": suggested,
    }


def summary(report):
    rate = report["completion_pct"]
    label = f"过去四个完整周，实际训练天数分别是{'、'.join(map(str, report['weeks']))}，平均每周 {report['average']:g} 次。"
    if rate is not None:
        label += f"按当前每周 {report['target']} 练计算，完成率 {rate:g}%。"
    if report["suggested"]:
        label += f"可以先试试每周 {report['suggested']} 练。核对保留的训练日后再决定。"
    elif report["confidence"] == "不足":
        label += "记录还少，暂不推断长期习惯。"
    return label


async def review(db, uid, *, snapshot=None, weekday_sources=None):
    if snapshot is None:
        today = training_today()
        moment = now()
        plan = await db.scalar(
            select(WorkoutPlan).where(
                WorkoutPlan.user_id == uid,
                WorkoutPlan.is_active,
                WorkoutPlan.hidden_at.is_(None),
            )
        )
        memories = list(
            await db.scalars(
                select(Memory)
                .where(
                    *owned(uid),
                    Memory.confirmed_at <= moment,
                    Memory.occurred_at <= moment,
                )
                .order_by(Memory.occurred_at.desc(), Memory.confirmed_at.desc())
            )
        )
    else:
        # Rolling already loaded owner-scoped active memories through next week.
        today, moment, plan, rows = snapshot
        if (plan and plan.user_id != uid) or any(r.user_id != uid for r in rows):
            raise ValueError("Mismatched review owner")
        memories = sorted(
            (r for r in rows if r.occurred_at <= moment),
            key=lambda r: (r.occurred_at, r.confirmed_at),
            reverse=True,
        )
    end = today - timedelta(days=today.weekday())
    start = end - timedelta(days=28)
    schedule = defaultdict(set)
    base_targets = defaultdict(list)
    if plan:
        for ex in await db.scalars(
            select(PlannedExercise).where(PlannedExercise.plan_id == plan.id)
        ):
            schedule[ex.day_of_week].add(ex.exercise_id)
            base_targets[ex.day_of_week].append(
                {
                    "id": ex.exercise_id,
                    "sets": ex.sets,
                    "reps": ex.reps,
                    "weight": ex.recommended_weight_kg,
                }
            )
    history = list(
        await db.execute(
            select(WorkoutSession, SessionExercise)
            .join(SessionExercise)
            .where(
                WorkoutSession.user_id == uid,
                WorkoutSession.status == "completed",
                WorkoutSession.trained_at.between(start, today),
            )
            .order_by(
                WorkoutSession.trained_at,
                WorkoutSession.created_at,
                SessionExercise.order_index,
            )
        )
    )
    samples = defaultdict(list)
    best_so_far = {}
    sessions = {}
    fulfilled = set()
    timed = {}
    did = defaultdict(set)
    session_targets = defaultdict(list)
    records = defaultdict(dict)
    checked_sessions = set()
    session_plans = defaultdict(list)
    session_records = defaultdict(dict)
    potential = Counter()
    timeline = []
    proofs = set()
    for s, x in history:
        # Include skipped exercises in the session targets. A shortened day
        # should not be measured against unrelated items in the base plan.
        key = None
        if s.day_of_week and x.target_sets:
            target = {
                "id": x.exercise_id,
                "sets": x.target_sets,
                "reps": x.target_reps,
                "weight": x.target_weight_kg,
            }
            session_plans[s.id].append(target)
        measured = list(actual_sets(x.sets_data))
        session_records[s.id].setdefault(x.exercise_id, []).extend(measured)
        if plan and s.plan_id == plan.id and s.day_of_week and s.trained_at < end:
            key = (s.trained_at - timedelta(days=s.trained_at.weekday()), s.day_of_week)
            if x.target_sets:
                session_targets[key].append(target)
            records[key][s.id] = session_records[s.id]
        sets, reps, volume = sets_metrics(x.sets_data)
        if not sets:
            continue
        d = s.trained_at
        best = max(
            (a.get("weight_kg") or 0 for a in x.sets_data if a.get("reps", 0)),
            default=0,
        )
        tag = x.exercise_name or "训练"
        record = tag in best_so_far and best > best_so_far[tag]
        best_so_far[tag] = max(best, best_so_far.get(tag, 0))
        if d < end:
            samples[tag].append((d, best, volume))
        timeline.append(
            {
                "date": str(d),
                "text": f"{tag} · {sets} 组 {reps} 次"
                + (" · 近四周新高" if record else ""),
                "id": x.id,
                "kind": "training",
            }
        )
        sessions[s.id] = s
        proofs.add(s.id)
        # Manual entries do not tell us the actual time of exercise.
        if (
            s.plan_id
            and s.started_at
            and s.started_at.astimezone(TRAINING_TIMEZONE).date() == d
        ):
            h = s.started_at.astimezone(TRAINING_TIMEZONE).hour
            timed[s.id] = "上午" if h < 12 else ("下午" if h < 18 else "晚上")
        if d >= end:
            continue
        if key and (key in session_targets or s.day_of_week in schedule):
            did[key].add(x.exercise_id)
    for sid, targets in session_plans.items():
        if (
            evaluate({sid: targets}, {sid: {sid: session_records[sid]}})["status"]
            == "complete"
        ):
            checked_sessions.add(sid)
    for key, done in did.items():
        targets = session_targets.get(key) or base_targets[key[1]]
        planned = {x["id"] for x in targets}
        if evaluate({key: targets}, records)["status"] == "complete":
            fulfilled.add(key)
        potential.update(planned - done)
    report = frequency(
        today,
        [s.trained_at for s in sessions.values()],
        plan.days_per_week if plan else None,
    )
    report.update(
        training_days=sorted(schedule),
        plan_id=plan.id if plan else None,
        linked_days=len(did),
        fully_executed_days=len(fulfilled),
        missed=[{"exercise_id": k, "n": n} for k, n in potential.items() if n >= 3],
    )
    report["performance"] = [
        {
            "exercise": k,
            "samples": len(v),
            "peak_kg": max(x[1] for x in v),
            "first_kg": v[0][1],
            "latest_kg": v[-1][1],
        }
        for k, v in sorted(samples.items(), key=lambda kv: -len(kv[1]))
        if len(v) >= 2
    ][:6]
    insights = []
    if timed:
        label, n = Counter(timed.values()).most_common(1)[0]
        if n >= 4 and n / len(timed) >= 0.65:
            insights.append(
                f"{len(timed)} 次有真实开始时间的训练里，{n} 次在{label}。这也是你喜欢的时间吗？"
            )
    if report["performance"] and report["performance"][0]["samples"] >= 4:
        top = report["performance"][0]
        insights.append(
            f"{top['exercise']}记录了 {top['samples']} 次。是你喜欢的动作，还是计划安排得多？"
        )
    weights = list(
        await db.scalars(
            select(WeightLog)
            .where(
                WeightLog.user_id == uid,
                WeightLog.recorded_at >= start_of(str(start)),
                WeightLog.recorded_at < start_of(str(end)),
            )
            .order_by(WeightLog.recorded_at)
        )
    )
    proofs.update(w.id for w in weights)
    report["weight_delta"] = (
        round(weights[-1].weight_kg - weights[0].weight_kg, 2)
        if len(weights) >= 2
        else None
    )
    counts = Counter()
    sleep = {}
    decisions = []
    profile = []
    response = []
    for row in memories:
        item = row.value_data
        t = item["topic"]
        f = item["fields"]
        live = not row.valid_until or row.valid_until > moment
        if live and t in (
            "goal",
            "routine",
            "preference",
            "sleep",
            "effort",
            "energy",
            "state",
        ):
            profile.append(
                {
                    "id": row.id,
                    "topic": t,
                    "date": item["date"],
                    "text": item["evidence"],
                    "source": item.get("source") or "text",
                    "version": row.version,
                }
            )
        if t == "goal" or f.get("decision"):
            timeline.append(
                {
                    "id": row.id,
                    "date": item["date"],
                    "text": item["evidence"],
                    "kind": t,
                }
            )
        if row.occurred_at >= moment - timedelta(days=90) and f.get("decision"):
            counts[f["decision"]] += 1
            proofs.add(row.id)
            decisions.append(row)
            if f.get("weekly"):
                response.append(row)
        if t == "sleep" and row.occurred_at >= start_of(str(start - timedelta(days=1))):
            sleep[row.occurred_at.astimezone(TRAINING_TIMEZONE).date()] = f.get("state")
            proofs.add(row.id)
    for name, values in samples.items():
        groups = defaultdict(list)
        for d, w, _ in values:
            if w > 0:
                groups[sleep.get(d - timedelta(days=1))].append(w)
        if len(groups["poor"]) >= 3 and len(groups["good"]) >= 3:
            insights.append(
                f"{name}在自述没睡好和睡得好后的平均最高重量分别为 {mean(groups['poor']):g} 和 {mean(groups['good']):g} kg。只是同期记录，是否有关仍待验证。"
            )
    if response and response[0].confirmed_at > moment - timedelta(days=7):
        report["suggested"] = None
    if counts["reject"] >= 3 and counts["reject"] > counts["confirm"]:
        report["suggested"] = None
        insights.append("最近多次保留了原计划。接下来只在你主动要求时预览调整。")
    plans = {}
    for row in decisions:
        f = row.value_data["fields"]
        if f["decision"] == "confirm" and f.get("plan_id"):
            plans[f["plan_id"]] = row
    followups = []
    for s, x in history:
        row = plans.get(s.plan_id)
        if (
            row
            and s.day_of_week
            and s.completed_at
            and s.completed_at > row.confirmed_at
        ):
            f = row.value_data["fields"]
            if (f.get("weekly") and s.id in checked_sessions) or (
                x.exercise_id == f.get("exercise_id")
                and f.get("after_sets")
                and x.target_sets == f["after_sets"]
                and evaluate(
                    {
                        s.id: [
                            {
                                "id": x.exercise_id,
                                "sets": x.target_sets,
                                "reps": x.target_reps,
                                "weight": x.target_weight_kg,
                            }
                        ]
                    },
                    {s.id: {s.id: session_records[s.id]}},
                )["status"]
                == "complete"
            ):
                followups.append(row.id)
    report["decisions"] = {
        "accepted": counts["confirm"],
        "rejected": counts["reject"],
        "observed": len(set(followups)),
    }
    from app.evolve.learning import build

    observations = [
        (sessions[k].started_at.astimezone(TRAINING_TIMEZONE), k, v)
        for k, v in timed.items()
    ]
    # Only ask about repeatedly missed planned movements. A skip alone has no valence.
    from app.models.exercise import Exercise
    from app.services.custom_exercises import visible_exercise

    movement_names = {}
    if report["missed"]:
        names = await db.execute(
            select(Exercise.id, Exercise.name_zh).where(
                visible_exercise(uid),
                Exercise.id.in_([x["exercise_id"] for x in report["missed"]]),
            )
        )
        movement_names = {
            "swap_" + hashlib.sha256(eid.encode()).hexdigest()[:12]: name
            for eid, name in names
        }
    learning = await build(
        db,
        uid,
        moment,
        observations,
        decisions,
        followups,
        profile,
        movement_names,
        closed_sessions=[
            (s.id, s.trained_at) for s in sessions.values() if s.trained_at < end
        ],
        weekday_sources=weekday_sources,
    )
    # Compare equal, completed weeks around a confirmed weekly change. Count actual days, not clicks.
    outcomes = []
    for plan_id, decision in plans.items():
        if not decision.value_data["fields"].get("weekly"):
            continue
        day = decision.confirmed_at.astimezone(TRAINING_TIMEZONE).date()
        monday = day - timedelta(days=day.weekday())
        after = monday + timedelta(days=7)
        if monday - timedelta(days=7) < start or after + timedelta(days=7) > end:
            continue
        before_days = {
            s.trained_at
            for s in sessions.values()
            if monday - timedelta(days=7) <= s.trained_at < monday
        }
        after_days = {
            s.trained_at
            for s in sessions.values()
            if s.plan_id == plan_id
            and after <= s.trained_at < after + timedelta(days=7)
        }
        outcomes.append(
            {
                "id": decision.id,
                "before": len(before_days),
                "after": len(after_days),
                "week": str(after),
            }
        )
    report["outcomes"] = outcomes
    report["learning"] = learning
    if not learning["enabled"]:
        insights = []
    elif timed:
        insights = [x for x in insights if "真实开始时间" not in x]
    for item in learning["items"]:
        if (
            item["kind"] == "weekly"
            and item["status"] == "accept"
            and item["choice"] == "保留"
        ):
            report["suggested"] = None
    if learning.get("weekday_summary"):
        insights.append(learning["weekday_summary"])
    report["patterns"] = insights
    report["profile"] = profile[:32]
    report["timeline"] = sorted(timeline, key=lambda x: x["date"], reverse=True)[:60]
    report["source_ids"] = sorted(proofs)
    basis = [
        report[k]
        for k in (
            "start",
            "through",
            "weeks",
            "target",
            "plan_id",
            "suggested",
            "source_ids",
        )
    ]
    report["fingerprint"] = hashlib.sha256(json.dumps(basis).encode()).hexdigest()
    report["text"] = summary(report)
    return report
