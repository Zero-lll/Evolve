"""Validated request bodies shared by the app and the isolated demo."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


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
