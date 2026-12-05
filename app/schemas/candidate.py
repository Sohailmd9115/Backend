from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


RecruitmentStatus = Literal[
    "APPLIED",
    "INVITED",
    "IN_PROGRESS",
    "COMPLETED",
    "SHORTLISTED",
    "REJECTED",
    "HIRED",
    "ON_HOLD",
]

FinalDecision = Literal["PENDING", "SELECTED", "REJECTED", "HOLD"]


class CandidateBase(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=30)
    resume_url: str | None = Field(default=None, max_length=500)
    experience_years: float | None = Field(default=None, ge=0, le=70)
    skills: list[str] = Field(default_factory=list)
    notes: str | None = None

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("full_name", mode="before")
    @classmethod
    def strip_full_name(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip()
        return value


class CandidateCreate(CandidateBase):
    job_id: int


class CandidateUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    resume_url: str | None = Field(default=None, max_length=500)
    experience_years: float | None = Field(default=None, ge=0, le=70)
    skills: list[str] | None = None
    notes: str | None = None

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class CandidateStatusUpdate(BaseModel):
    recruitment_status: RecruitmentStatus


class CandidateDecisionUpdate(BaseModel):
    final_decision: FinalDecision
    decision_notes: str | None = None
    recruitment_status: RecruitmentStatus | None = None


class CandidateResponse(BaseModel):
    id: int
    company_id: int
    job_id: int
    created_by: int | None = None
    full_name: str
    email: EmailStr
    phone: str | None = None
    resume_url: str | None = None
    experience_years: float | None = None
    skills: list[str]
    notes: str | None = None
    source: str
    recruitment_status: str
    final_decision: str
    decision_notes: str | None = None
    decided_by: int | None = None
    decided_at: datetime | None = None
    created_at: datetime
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
