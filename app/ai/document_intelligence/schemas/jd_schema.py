from pydantic import BaseModel, Field


class JDAnalysis(BaseModel):
    job_title: str
    summary: str

    required_skills: list[str]
    preferred_skills: list[str]
    soft_skills: list[str]

    min_experience_years: float | None = Field(default=None, ge=0)

    qualifications: list[str]
    responsibilities: list[str]
    certifications: list[str]
