"""Authenticated Evolve endpoints. Audio is held only for the duration of a request."""

import asyncio
from collections import deque
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.deps import get_current_user
from app.models.user import User
from app.services import evolve_local
from app.services import evolve_memory as memory
from app.services.evolve_coach import coach
from app.services.plan_management_proposals import PlanProposalError


def private_response(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(prefix="/evolve", tags=["Evolve"], dependencies=[Depends(private_response)])
Account = Annotated[User, Depends(get_current_user)]
DB = Annotated[AsyncSession, Depends(get_db)]


class Capture(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=800)
    as_note: bool = False
    source: Literal["text", "voice", "voice_edited"] = "text"
    replace_id: str | None = Field(default=None, min_length=1, max_length=80)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["confirm", "reject"]
    expected_version: int = Field(ge=1)


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=400)
    propose: bool = False


@router.post("/preview")
async def preview(body: Capture, user: Account, db: DB):
    return await memory.preview(db, user.id, body)


@router.post("/preview/{pid}/decision")
async def decide(pid: str, body: Decision, user: Account, db: DB):
    return await memory.decide(db, user.id, pid, body)


@router.get("/memories")
async def memories(
    user: Account,
    db: DB,
    include_expired: bool = False,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    conditions = memory.owned(user.id) if include_expired else memory.live(user.id, memory.now())
    rows = await db.scalars(
        select(memory.Memory)
        .where(*conditions)
        .order_by(memory.Memory.occurred_at.desc(), memory.Memory.created_at.desc(), memory.Memory.id)
        .offset(offset)
        .limit(limit)
    )
    return [memory.view(row) for row in rows]


@router.delete("/memories/{mid}", status_code=204)
async def erase(mid: str, version: int, user: Account, db: DB):
    await memory.erase(db, user.id, mid, version)


@router.post("/coach")
async def ask(body: Question, user: Account, db: DB):
    try:
        return await coach(db, user.id, body.question, propose=body.propose)
    except PlanProposalError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


# Local single-process limits. Before multi-instance deployment use a shared limiter.
_recent = deque()
_transcribing = asyncio.Semaphore(1)


@router.post("/transcribe")
async def transcribe(request: Request, user: Account):
    if request.headers.get("content-type", "").split(";")[0] not in ("audio/wav", "audio/x-wav"):
        raise HTTPException(415, "仅接收 WAV 音频")
    moment = monotonic()
    while _recent and moment - _recent[0][0] >= 60:
        _recent.popleft()
    if len(_recent) >= 60 or sum(uid == user.id for _, uid in _recent) >= 6 or _transcribing.locked():
        raise HTTPException(429, "语音服务繁忙，请稍后再试或使用键盘输入。")
    _recent.append((moment, user.id))
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > evolve_local.MAX_AUDIO_BYTES:
            raise HTTPException(413, "录音不能超过 30 秒")
        data.extend(chunk)
    try:
        async with _transcribing:
            text = await asyncio.to_thread(evolve_local.transcribe, bytes(data))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(503, "本地语音模型不可用，请使用输入法。") from exc
    if not text:
        raise HTTPException(422, "未识别到清晰语音，请重新录制。")
    return {"text": text, "source": "voice"}
