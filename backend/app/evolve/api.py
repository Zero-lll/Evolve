"""Authenticated Evolve endpoints. Audio is held only for the duration of a request."""

import asyncio
from collections import deque
from pathlib import Path
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.deps import get_current_user
from app.evolve import agent31, inference, memory, personal_ai, rolling
from app.evolve.coach import coach
from app.evolve.dashboard import read_dashboard
from app.evolve.events import track
from app.evolve.schemas import (
    Capture,
    Decision,
    LearningFeedback,
    MemorySearch,
    Question,
    StartVoice,
    WeeklyRequest,
)
from app.models.user import User
from app.services.plan_management_proposals import PlanProposalError


def private_response(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(
    prefix="/evolve", tags=["Evolve"], dependencies=[Depends(private_response)]
)
Account = Annotated[User, Depends(get_current_user)]
DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("/ai-permission")
async def ai_permission(user: Account, db: DB):
    return await personal_ai.permission(db, user.id)


@router.put("/ai-permission")
async def set_permission(body: personal_ai.Permission, user: Account, db: DB):
    return await personal_ai.update(db, user.id, body)


@router.get("/preview/{pid}/status")
async def capture_status(pid: str, user: Account, db: DB):
    return await memory.capture_status(db, user.id, pid)


@router.post("/preview")
async def preview(body: Capture, user: Account, db: DB):
    return await agent31.preview(db, user.id, body)


@router.post("/preview/{pid}/decision")
async def decide(pid: str, body: Decision, user: Account, db: DB):
    result = await memory.decide(db, user.id, pid, body)
    if body.action == "confirm":
        auto = result.pop("_auto_once", False)
        selection = await agent31.confirmed(db, user.id, pid)
        if auto:
            from app.evolve.autoplan import adjust

            try:
                change = await adjust(db, user.id, pid, result["memory_ids"], selection)
                if change and change.get("question"):
                    result["planning_question"] = change["question"]
                elif change:
                    result[
                        "planning_review" if change.get("review") else "adjustment"
                    ] = change
            except HTTPException as exc:
                if exc.status_code != 409:
                    raise
                # A concurrent update wins. The memory was already saved.
                result["adjustment_skipped"] = "state_changed"
    else:
        agent31.prompts.pop((user.id, pid), None)
    return result


@router.get("/memories")
async def memories(
    user: Account,
    db: DB,
    include_expired: bool = False,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    data = await memory.list_memories(
        db, user.id, include_expired=include_expired, limit=limit, offset=offset
    )

    if offset == 0:
        track(db, user.id, "memory_view")
        await db.commit()
    return data


@router.post("/memories/search")
async def search_memories(body: MemorySearch, user: Account, db: DB):
    # Keep private search terms out of URLs and access logs.
    return await memory.list_memories(
        db,
        user.id,
        keyword=body.keyword,
        include_expired=body.include_expired,
        limit=50,
        offset=body.offset,
    )


@router.post("/voice-start", status_code=204)
async def voice_start(body: StartVoice, user: Account, db: DB):
    track(db, user.id, "voice_start", flow=body.flow, source="voice")
    await db.commit()


@router.delete("/memories/{mid}", status_code=204)
async def erase(mid: str, version: int, user: Account, db: DB):
    await memory.erase(db, user.id, mid, version)


@router.post("/coach")
async def ask(body: Question, user: Account, db: DB):
    try:
        result = await coach(
            db,
            user.id,
            body.question,
            propose=body.propose,
            reference_session_id=body.reference_session_id,
            reference_exercise_id=body.reference_exercise_id,
        )
        if (
            not body.propose
            and result.get("mode") != "weekday_summary"
            and result["action"] not in ("safe_stop", "refuse")
            and not result.get("proposal")
        ):
            info = await agent31.infer(db, user.id, "教练", body.question)
            if info:
                result["assistant"] = info
                if info["output"]:
                    result["reply"] = info["output"]["answer"]
        result.pop("weekday_sources", None)
        return result
    except PlanProposalError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


# Local single-process limits. Before multi-instance deployment use a shared limiter.
_recent = deque()
_transcribing = asyncio.Semaphore(1)


@router.post("/transcribe")
async def transcribe(request: Request, user: Account):
    if request.headers.get("content-type", "").split(";")[0] not in (
        "audio/wav",
        "audio/x-wav",
    ):
        raise HTTPException(415, "仅接收 WAV 音频")
    moment = monotonic()
    while _recent and moment - _recent[0][0] >= 60:
        _recent.popleft()
    if (
        len(_recent) >= 60
        or sum(uid == user.id for _, uid in _recent) >= 6
        or _transcribing.locked()
    ):
        raise HTTPException(429, "语音服务繁忙，请稍后再试或使用键盘输入。")
    _recent.append((moment, user.id))
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > inference.MAX_AUDIO_BYTES:
            raise HTTPException(413, "录音不能超过 30 秒")
        data.extend(chunk)
    try:
        async with _transcribing:
            text = await asyncio.to_thread(inference.transcribe, bytes(data))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(503, "本地语音模型不可用，请使用输入法。") from exc
    if not text:
        raise HTTPException(422, "未识别到清晰语音，请重新录制。")
    return {"text": text, "source": "voice"}


@router.get("/insights")
async def insights(user: Account, db: DB, about: bool = False):
    from app.evolve.patterns import review

    data = await review(db, user.id)
    track(db, user.id, "profile_view" if about else "report_view")
    await db.commit()
    return data


@router.post("/learning")
async def learn(body: LearningFeedback, user: Account, db: DB):
    from app.evolve.learning import feedback

    await feedback(db, user.id, body)
    return {"ok": True}


@router.post("/weekly")
async def weekly(body: WeeklyRequest, user: Account, db: DB):
    from app.evolve.proposals import weekly_candidate

    try:
        return await weekly_candidate(db, user.id, body)
    except PlanProposalError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc


@router.get("/rolling")
async def week(user: Account, db: DB):
    return agent31.attach(user.id, await rolling.schedule(db, user.id))


@router.post("/weekly/summary")
async def summarize_week(user: Account, db: DB):
    return (
        await personal_ai.review(db, user.id)
        or await agent31.infer(
            db, user.id, "复盘", "结合过去四周实际训练记录，给出一句周复盘。"
        )
        or {"mode": "local_rules"}
    )


@router.post("/rolling")
async def change_day(body: rolling.Change, user: Account, db: DB):
    result = await rolling.apply(db, user.id, body)
    if agent31.enabled(user.id):
        prev = agent31.latest.get(user.id)
        agent31.log(
            {
                "state": "confirmed",
                "action": body.action,
                "trace": prev[1]["trace"] if prev and prev[0] == body.revision else [],
            }
        )
    return result


@router.post("/trial/seen")
async def seen(day: str, user: Account, db: DB):
    from app.evolve.trial import seen as observe

    await observe(db, user.id, day)
    return {"ok": True}


@router.get("/trial")
async def trial_report(user: Account, db: DB):
    from app.evolve.trial import report

    return await report(db, user.id)


@router.get("/dashboard")
async def dashboard(user: Account, db: DB):
    data = await read_dashboard(db, user.id)
    track(db, user.id, "home_view")
    await db.commit()
    return data


# Public, bundled artwork and offline soundtracks only. Never serve arbitrary paths.
MEDIA = Path(__file__).resolve().with_name("media")
PUBLIC_ASSETS = {
    "iris.jpg",
    "lilies.jpg",
    "wheat.jpg",
    "garden.jpg",
    "rhone.jpg",
    "birch.jpg",
    "sunset.jpg",
    "almond.jpg",
    "coast.jpg",
    "afterglow.mp3",
    "tide.mp3",
    "spring.mp3",
    "meadow.mp3",
    "summer-night.mp3",
}


@router.get("/media/{name}")
async def media(name: str):
    if name not in PUBLIC_ASSETS or not (MEDIA / name).is_file():
        raise HTTPException(404, "素材不存在")
    return FileResponse(
        MEDIA / name, headers={"Cache-Control": "public, max-age=86400"}
    )
