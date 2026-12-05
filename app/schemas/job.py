from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


JobStatus = Literal["DRAFT", "OPEN", "ON_HOLD", "CLOSED"]


class JobQuestion(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    max_score: float = Field(default=10.0, gt=0)


def _normalize_questions(value: Any) -> Any:
    if not isinstance(value, list):
        return value
    normalized = []
    for item in value:
        if isinstance(item, str):
            normalized.append({"question": item, "max_score": 10.0})
        else:
            normalized.append(item)
    return normalized


class JobCreate(BaseModel):
    company_id: int | None = None
    title: str = Field(min_length=2, max_length=200)
    department: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, max_length=150)
    employment_type: str | None = Field(default=None, max_length=50)
    experience_level: str | None = Field(default=None, max_length=100)
    description: str | None = None
    requirements: str | None = None
    questions: list[JobQuestion] = Field(default_factory=list)
    status: JobStatus = "OPEN"

    @field_validator("questions", mode="before")
    @classmethod
    def normalize_questions(cls, value: Any) -> Any:
        return _normalize_questions(value)


class JobUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    department: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, max_length=150)
    employment_type: str | None = Field(default=None, max_length=50)
    experience_level: str | None = Field(default=None, max_length=100)
    description: str | None = None
    requirements: str | None = None
    questions: list[JobQuestion] | None = None
    status: JobStatus | None = None

    @field_validator("questions", mode="before")
    @classmethod
    def normalize_questions(cls, value: Any) -> Any:
        if value is None:
            return None
        return _normalize_questions(value)


class JobStatusUpdate(BaseModel):
    status: JobStatus


class JobResponse(BaseModel):
    id: int
    company_id: int
    created_by: int | None = None
    title: str
    department: str | None = None
    location: str | None = None
    employment_type: str | None = None
    experience_level: str | None = None
    description: str | None = None
    requirements: str | None = None
    questions: list[dict[str, Any]]
    status: str
    created_at: datetime
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
