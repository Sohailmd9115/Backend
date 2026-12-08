import json

from pydantic import ValidationError

from app.ai.document_intelligence.schemas.resume_schema import ResumeAnalysis
from app.ai.document_intelligence.prompts.document.resume_prompt import (
    build_resume_prompt,
)


def analyze_resume(resume_text, ai_function):
    if not resume_text or not resume_text.strip():
        raise ValueError("Resume text cannot be empty")

    prompt = build_resume_prompt(resume_text)
    response = ai_function(prompt)

    if isinstance(response, str):
        response = response.strip()

        if response.startswith("```json"):
            response = response[7:]
        elif response.startswith("```"):
            response = response[3:]

        if response.endswith("```"):
            response = response[:-3]

        response = json.loads(response.strip())

    analysis = ResumeAnalysis.model_validate(response)

    return analysis.model_dump()
