from pydantic import BaseModel, Field


class DocumentAnalysis(BaseModel):
    resume_summary: str
    jd_summary: str

    candidate_skills: list[str]
    required_skills: list[str]
    matched_skills: list[str]
    missing_skills: list[str]

    experience_years: float | None = Field(default=None, ge=0)

    ats_score: float = Field(ge=0, le=100)
    relevance_score: float = Field(ge=0, le=100)
