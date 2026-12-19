"""Validated request bodies shared by the app and the isolated demo."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Resolution(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["separate", "correct", "append", "planned"]
    target: str | None = Field(None, max_length=80)
    version: str = Field(pattern="^[0-9a-f]{64}$")


class Capture(BaseModel):
    resolution: Resolution | None = None
    extra_session: bool = Field(False, strict=True)
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=800)
    flow: str | None = Field(default=None, pattern=r"^[a-f0-9]{16,40}$")
    duration_ms: int | None = Field(default=None, ge=0, le=86400000)
    as_note: bool = False
    source: Literal["text", "voice", "voice_edited"] = "text"
    replace_id: str | None = Field(default=None, min_length=1, max_length=80)


class MemorySearch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    keyword: str = Field(min_length=1, max_length=80)
    include_expired: bool = False
    offset: int = Field(0, ge=0)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["confirm", "reject"]
    expected_version: int = Field(ge=1)
    auto_adjust: bool = Field(False, strict=True)


class StartVoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    flow: str = Field(pattern=r"^[a-f0-9]{16,40}$")


class WeeklyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    keep_days: list[int] = Field(min_length=1, max_length=6)
    request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{10,64}$")


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=400)
    propose: bool = False
    reference_session_id: str | None = Field(default=None, min_length=1, max_length=80)
    reference_exercise_id: str | None = Field(default=None, min_length=1, max_length=80)


class LearningFeedback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal[
        "on", "off", "observe", "accept", "reject", "correct", "shown", "reviewed"
    ]
    kind: (
        Literal[
            "time", "weekly", "sets", "swap", "duration", "order", "morning", "evening"
        ]
        | None
    ) = None
    movement: str | None = Field(default=None, pattern=r"^swap_[0-9a-f]{12}$")
    version: str | None = Field(default=None, max_length=80)
    choice: Literal["采纳", "保留", "临时", "器械"] | None = None
