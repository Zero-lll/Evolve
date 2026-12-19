"""Per-account opt-in for a narrow structured model interface. No free text crosses it."""

import asyncio
import json
import os
import sqlite3
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.config import settings
from app.evolve import closeai, memory
from app.evolve.agent31 import MODEL
from app.evolve.daily import duration
from app.models.agent import AgentProposal
from app.services.training_lifecycle import lock_training_user

TYPE = "evolve_ai_permission"
POLICY = "structured-v1"
ACTIONS = {"SHORTEN", "REDUCE", "POSTPONE", "SWAP", "RESCHEDULE", "REORDER"}


class Permission(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    allow: bool
    policy: str
    revision: str = Field(max_length=40)


def available():
    if settings.EVOLVE_SYNTHETIC or os.getenv("EVOLVE_MODE") != "personal_llm":
        return False
    try:
        env = closeai.config()
        if any(
            env.get(k) != "1"
            for k in ("EVOLVE_LLM_ENABLED", "EVOLVE_LLM_REAL_DATA_ENABLED")
        ):
            return False
        _, price, budget = closeai.settings_for(MODEL)
        return bool(
            budget.daily
            and budget.total
            and (closeai.PRIVATE / ("closeai-probed-" + MODEL)).read_text("utf8")
            == closeai.gate_id(MODEL, price)
        )
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError, sqlite3.Error):
        return False


async def permission(db, uid):
    row = (
        await db.execute(
            select(AgentProposal.id, AgentProposal.payload_data)
            .where(AgentProposal.user_id == uid, AgentProposal.proposal_type == TYPE)
            .order_by(AgentProposal.created_at.desc(), AgentProposal.id.desc())
            .limit(1)
        )
    ).first()
    payload = row.payload_data if row else {}
    return {
        "policy": POLICY,
        "revision": row.id if row else "none",
        "allowed": payload.get("allow") is True and payload.get("policy") == POLICY,
        "available": available(),
    }


async def update(db, uid, body):
    await lock_training_user(db, uid)
    old = await permission(db, uid)
    if body.policy != POLICY or (body.allow and body.revision != old["revision"]):
        raise HTTPException(409, "授权状态已变化，请刷新后重试。")
    if body.allow and not old["available"]:
        raise HTTPException(409, "外部模型暂不可用，继续使用本地教练。")
    now = memory.now()
    rid = "permission:" + uuid4().hex
    db.add(
        AgentProposal(
            user_id=uid,
            proposal_type=TYPE,
            origin="manual_editor",
            decision_action="confirm",
            decision_client_request_id=rid,
            creation_client_request_id=rid,
            created_at=now,
            confirmed_at=now,
            applied_at=now,
            status="applied",
            payload_data={"allow": body.allow, "policy": POLICY},
            result_data={"saved": True},
        )
    )
    await db.commit()
    return await permission(db, uid)


async def current(db, uid):
    if not available():
        return None
    state = await permission(db, uid)
    return state["revision"] if state["allowed"] and state["available"] else None


def menu(snapshot, options):
    offsets = {d["date"]: i for i, d in enumerate(snapshot["week"])}
    result = {}
    for i, c in enumerate(options, 1):
        if c["action_type"] not in ACTIONS:
            continue
        days = []
        for k in c["affected_dates"]:
            offset = offsets[k]
            cap = snapshot["week"][offset]["cap"]
            days.append(
                [
                    offset,
                    None if cap is None else int(cap),
                    duration(c["original_plan"][k]),
                    duration(c["proposed_plan"][k]),
                ]
            )
        result[f"C{i}"] = [c["action_type"], days]
    return result


def feasible(data):
    """Validate the projected schedule at the model boundary."""
    return {
        code: (action, days)
        for code, (action, days) in data.items()
        if action in ACTIONS
        and days
        and all(
            0 <= offset < 7
            and before >= 0
            and after >= 0
            and (cap is None or after <= cap)
            for offset, cap, before, after in days
        )
    }


def allowed_choice(menu, code):
    valid = feasible(menu)
    if code not in valid:
        return False
    action, days = valid[code]
    affected = {d[0] for d in days}
    for other, rows in valid.values():
        if (
            other in {"SWAP", "RESCHEDULE"}
            and action in {"SHORTEN", "REDUCE"}
            and rows[0][0] == days[0][0]
        ):
            return False
        if other == action == "SHORTEN" and affected < {d[0] for d in rows}:
            return False
    return True


def planning_menu(snapshot, options):
    """The server owns feasibility, user restrictions and all actual exercises."""
    from app.evolve.ranking import compatible

    if not options or snapshot.get("blocked"):
        return {}
    first = options[0]
    data = feasible(menu(snapshot, options))
    valid = {}
    for code, row in data.items():
        c = options[int(code[1:]) - 1]
        if c["day"] != first["day"] or not compatible(snapshot, c):
            continue
        # Fatigue and explicit fixed-day preferences outrank generic preservation.
        if first["action_type"] in {"SHORTEN", "REDUCE"} and row[0] not in {
            "SHORTEN",
            "REDUCE",
        }:
            continue
        valid[code] = row
    return {code: row for code, row in valid.items() if allowed_choice(valid, code)}


def resolve_plan(snapshot, options, data, code):
    from app.evolve.plan_intent import resolve

    if code in ("K", "Q", None):
        return None
    allowed = {
        key: options[int(key[1:]) - 1] for key in data if allowed_choice(data, key)
    }
    if code in ("P", "T"):
        return resolve(code, snapshot, allowed)
    # Older transports may still return a concrete menu id. Apply the same veto.
    c = allowed.get(code)
    if not c or c["action_type"] == "REORDER":
        return c
    intent = "T" if c["action_type"] in {"SHORTEN", "REDUCE"} else "P"
    return c if resolve(intent, snapshot, allowed) is c else None


PLAN_POLICY = """你是候选分类器，只输出一个 JSON 对象，唯一键 choice，值为单个字母。不要解释。
每个候选由英文动作名和一个或多个日期行组成。日期行是[日期编号,上限,原时长,新时长]。只比较第四个数和第二个数。null 表示无限制。任意一行新时长超过上限就淘汰整个候选。原时长超限不影响选择。
对剩余动作名按以下顺序判断，与编号和排列顺序无关。
1. 出现 SWAP、POSTPONE 或 RESCHEDULE 任一个，选 P（完整调期）。
2. 只有 SHORTEN 或 REDUCE，必须选 T（精简），即使只有一个候选。不得虚构调期。
3. 全部被淘汰选 K，信息不全才选 Q。
示例：仅 REDUCE 或 SHORTEN 与 REDUCE 并存 → {"choice":"T"}。SWAP 超限而 SHORTEN 合规 → {"choice":"T"}。POSTPONE 合规 → {"choice":"P"}。"""


def build_messages(scope, data):
    from app.evolve.ranking import RULES

    rules = (
        RULES
        if scope == "plan"
        else "数据为最近四个完整周每周训练天数。选择复盘重点：TOTAL总量、RECENT最近一周、RANGE每周分布。不确定选KEEP。"
    )
    if scope == "plan" and any(
        v[0] in {"SWAP", "RESCHEDULE", "POSTPONE", "SHORTEN", "REDUCE"}
        for v in data.values()
    ):
        rules = PLAN_POLICY
    return [
        {
            "role": "system",
            "content": rules
            if scope == "plan"
            else rules + '只返回 JSON {"choice":"编号"}。',
        },
        {"role": "user", "content": json.dumps(data)},
    ]


def single_choice(pairs):
    if len(pairs) != 1 or pairs[0][0] != "choice" or type(pairs[0][1]) is not str:
        raise ValueError("Expected exactly one choice")
    return dict(pairs)


async def pick(db, uid, scope, data, choices):
    token = await current(db, uid)
    if not token:
        return None, None
    messages = build_messages(scope, data)
    trace = []
    try:
        msg = await asyncio.wait_for(
            closeai.chat(MODEL, scope, messages, trace, phase="personal", limit=32),
            timeout=12,
        )
        if not msg or trace[-1].get("served") != MODEL:
            return token, None
        result = json.loads(msg["content"], object_pairs_hook=single_choice)
        if type(result) is not dict:
            return token, None
        code = result["choice"]
        if code not in choices and not (
            scope == "plan" and code in {"P", "T", "K", "Q"}
        ):
            return token, None
        if token != await current(db, uid):
            return token, None
        return token, result["choice"]
    except (TimeoutError, KeyError, TypeError, ValueError, IndexError, AttributeError):
        return token, None


def render(weeks, choice):
    if choice == "TOTAL":
        return f"过去四个完整周共训练 {sum(weeks)} 天。"
    if choice == "RECENT":
        return f"最近一个完整周训练了 {weeks[-1]} 天。"
    return "过去四个完整周的训练天数依次是" + "、".join(map(str, weeks)) + "。"


async def review(db, uid):
    from app.evolve import rolling

    if not await current(db, uid):
        return
    snap = await rolling.schedule(db, uid)
    if snap["blocked"]:
        return
    weeks = [int(x) for x in snap["state"]["completion"]["value"]]
    if len(weeks) != 4 or not any(weeks):
        return
    token, choice = await pick(db, uid, "weekly", weeks, {"TOTAL", "RECENT", "RANGE"})
    if not choice:
        return
    fresh = await rolling.schedule(db, uid)
    if (
        fresh["revision"] != snap["revision"]
        or fresh["state"]["completion"]["value"] != weeks
        or token != await current(db, uid)
    ):
        return
    return {
        "mode": "personal_llm",
        "model": MODEL,
        "output": {
            "answer": render(weeks, choice),
            "intent": "复盘",
            "events": [],
            "choice": None,
        },
    }
