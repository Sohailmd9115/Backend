from pydantic import BaseModel, Field


class ResumeAnalysis(BaseModel):
    summary: str
    technical_skills: list[str]
    soft_skills: list[str]

    experience_years: float | None = Field(default=None, ge=0)

    education: list[str]
    certifications: list[str]
    projects: list[str]
    previous_roles: list[str]
    languages: list[str]
