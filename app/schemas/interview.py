from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


InterviewStatus = Literal[
    "SCHEDULED",
    "INVITED",
    "IN_PROGRESS",
    "COMPLETED",
    "CANCELLED",
    "EXPIRED",
]


def _to_naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


class InterviewCreate(BaseModel):
    candidate_id: int
    scheduled_at: datetime
    duration_minutes: int = Field(default=30, ge=5, le=480)
    interview_type: str = Field(default="TECHNICAL", min_length=2, max_length=50)
    generate_invitation: bool = False
    expires_in_hours: int = Field(default=72, ge=1, le=720)

    @field_validator("scheduled_at")
    @classmethod
    def normalize_scheduled_at(cls, value: datetime) -> datetime:
        return _to_naive_utc(value)


class InterviewUpdate(BaseModel):
    scheduled_at: datetime | None = None
    duration_minutes: int | None = Field(default=None, ge=5, le=480)
    interview_type: str | None = Field(default=None, min_length=2, max_length=50)

    @field_validator("scheduled_at")
    @classmethod
    def normalize_scheduled_at(cls, value: datetime | None) -> datetime | None:
        return _to_naive_utc(value)


class InvitationGenerateRequest(BaseModel):
    expires_in_hours: int = Field(default=72, ge=1, le=720)


class ResponseSubmitItem(BaseModel):
    question_index: int = Field(ge=0)
    question_text: str | None = Field(default=None, min_length=1)
    answer_text: str = Field(min_length=1)


class InterviewSessionSubmitRequest(BaseModel):
    responses: list[ResponseSubmitItem] = Field(min_length=1)
    complete_interview: bool = False


class ResponseEvaluationItem(BaseModel):
    question_index: int = Field(ge=0)
    score: float | None = Field(default=None, ge=0, le=100)
    evaluation_notes: str | None = None


class InterviewEvaluateRequest(BaseModel):
    overall_score: float | None = Field(default=None, ge=0, le=100)
    summary: str | None = None
    response_evaluations: list[ResponseEvaluationItem] = Field(default_factory=list)


class InterviewResponseItem(BaseModel):
    id: int
    interview_id: int
    question_index: int
    question_text: str
    answer_text: str
    score: float | None = None
    evaluation_notes: str | None = None
    submitted_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class InterviewOut(BaseModel):
    id: int
    company_id: int
    job_id: int
    candidate_id: int
    scheduled_by: int | None = None
    scheduled_at: datetime
    duration_minutes: int
    interview_type: str
    status: str
    invitation_expires_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    overall_score: float | None = None
    summary: str | None = None
    created_at: datetime
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class InterviewDetailOut(InterviewOut):
    responses: list[InterviewResponseItem] = Field(default_factory=list)
