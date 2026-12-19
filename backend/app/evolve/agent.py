"""Keep private coaching turns out of external chat history."""

import re

from sqlalchemy import select

from app.evolve.coach import coach
from app.models.agent import AgentMessage, AgentRun


def personal_query(text):
    """Recognise explicit private recall. Keep commands in the normal agent pipeline."""
    return (
        len(text) <= 400
        and not re.search("修改|生成|创建|删除|帮我记|帮我改|更新|替换|取消|忘掉", text)
        and bool(
            re.search(
                r"每周复盘|每周平均|过去四周|训练完成率|记得我|我的(?:训练)?(?:习惯|偏好|长期记忆)|我喜欢(?:几点|什么时候|什么时间)|我习惯怎么|按我的偏好|我之前的目标",
                text,
            )
        )
    )


async def private_turn(db, run, message):
    previous = await db.scalar(
        select(AgentMessage)
        .join(AgentRun, AgentRun.id == AgentMessage.run_id)
        .where(
            AgentRun.user_id == run.user_id,
            AgentRun.conversation_id == run.conversation_id,
            AgentMessage.conversation_id == run.conversation_id,
            AgentMessage.role == "assistant",
            AgentRun.status == "completed",
            AgentRun.id != run.id,
        )
        .order_by(AgentRun.completed_at.desc())
        .limit(1)
    )
    data = (previous.content_data or {}) if previous else {}
    ref = data.get("training_reference", {}) if data.get("evolve_private") else {}
    answer = await coach(
        db,
        run.user_id,
        message.removeprefix("/教练 ").strip()[:400],
        reference_session_id=ref.get("session_id"),
        reference_exercise_id=ref.get("exercise_id"),
    )
    keys = (
        [x["memory_id"] for x in answer["evidence"]]
        + [x["session_id"] for x in answer["history"]]
        + [x["id"] for x in answer["journal"]]
    )
    keys += answer.get("review", {}).get("source_ids", [])
    keys += answer.pop("weekday_sources", [])
    meta = {"evolve_private": True, "evidence_ids": list(dict.fromkeys(keys))}
    if answer["history"]:
        meta["training_reference"] = {
            k: answer["history"][0][k] for k in ("session_id", "exercise_id")
        }
    return answer, meta
