"""
결과 스키마.

이 파일이 프론트와의 계약입니다. 브랜치가 형식을 어기면
사용자에게 깨진 화면이 가는 대신 여기서 먼저 터집니다.
스키마를 바꾸면 계획서 3장과 프론트를 함께 고쳐야 합니다.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

VerdictClass = Literal["real", "audio_fake", "video_fake", "both_fake"]
Level = Literal["high", "medium", "low"]


class Segment(BaseModel):
    """브랜치 timeline의 한 구간. 겹쳐도 되고 프레임 단위여도 됩니다."""

    start_sec: float = Field(ge=0)
    end_sec: float = Field(ge=0)
    fake_score: float = Field(ge=0, le=1)

    @field_validator("end_sec")
    @classmethod
    def _ordered(cls, v, info):
        start = info.data.get("start_sec")
        if start is not None and v < start:
            raise ValueError("end_sec가 start_sec보다 작습니다")
        return v


class Branch(BaseModel):
    id: str
    label: str
    model: str
    agg: str
    available: bool
    score: float | None = Field(default=None, ge=0, le=1)
    level: Level | None = None
    timeline: list[Segment] = []

    @field_validator("score")
    @classmethod
    def _score_required(cls, v, info):
        if info.data.get("available") and v is None:
            raise ValueError("available=True인 브랜치는 score가 필요합니다")
        return v


class Verdict(BaseModel):
    cls_: VerdictClass = Field(alias="class")
    level: Level
    fusion: str

    model_config = {"populate_by_name": True}


class Suspicious(BaseModel):
    start_sec: float
    end_sec: float
    branches: list[str]
    peak: float


class Window(BaseModel):
    start_sec: float
    end_sec: float


class Reliability(BaseModel):
    dataset: str
    note: str


class Meta(BaseModel):
    preprocessed: bool
    ood_warning: bool
    sha256: str | None = None


class Validity(BaseModel):
    """검증 상태. 화면과 보고서에 그대로 노출됩니다."""

    level: Literal["validated", "operational_test"]
    branches: dict[str, str]
    unvalidated: list[str]
    note: str


class Versions(BaseModel):
    pipeline: str
    video: str
    audio: str
    fusion: str


class Result(BaseModel):
    job_id: str
    display_name: str
    source: Literal["upload", "sample"]
    video_url: str | None
    duration_sec: float
    analyzed_window: Window
    verdict: Verdict
    branches: list[Branch]
    suspicious_segments: list[Suspicious]
    reliability: Reliability
    explanation: list[str]
    validity: Validity
    meta: Meta
    versions: Versions
    analyzed_at: str

    model_config = {"populate_by_name": True}


def validate(payload: dict) -> dict:
    """조립된 결과가 계약을 지키는지 확인하고 그대로 돌려줍니다."""
    Result.model_validate(payload)
    return payload
