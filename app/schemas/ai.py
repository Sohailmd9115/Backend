from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


EvaluationType = Literal["INTERVIEW_EVALUATION", "RESUME_SCREENING", "QUESTION_GENERATION"]
RecommendationType = Literal["STRONG_HIRE", "HIRE", "HOLD", "NO_HIRE"]


class AIInterviewEvaluateRequest(BaseModel):
    apply_to_interview: bool = True
    consume_credits: bool = False
    credit_cost: int = Field(default=1, ge=0, le=100)
    custom_instructions: str | None = None


class AICandidateScreenRequest(BaseModel):
    resume_text: str | None = None
    consume_credits: bool = False
    credit_cost: int = Field(default=1, ge=0, le=100)


class AIQuestionGenerateRequest(BaseModel):
    job_id: int | None = None
    job_title: str | None = Field(default=None, min_length=2, max_length=200)
    requirements: str | None = None
    description: str | None = None
    experience_level: str | None = None
    count: int = Field(default=5, ge=1, le=20)
    consume_credits: bool = False
    credit_cost: int = Field(default=1, ge=0, le=100)


class AIEvaluationResponse(BaseModel):
    id: int
    company_id: int
    job_id: int
    candidate_id: int
    interview_id: int | None = None
    evaluation_type: str
    provider: str
    model_name: str | None = None
    overall_score: float
    recommendation: str
    strengths: list[str]
    weaknesses: list[str]
    skill_matches: list[str]
    missing_skills: list[str]
    response_scores: list[dict[str, Any]]
    summary: str | None = None
    credits_used: int
    status: str
    created_by: int | None = None
    created_at: datetime
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
