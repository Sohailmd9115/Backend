import json

from app.ai.document_intelligence.schemas.jd_schema import JDAnalysis
from app.ai.document_intelligence.prompts.document.jd_prompt import (
    build_jd_prompt,
)


def analyze_jd(jd_text, ai_function):
    if not jd_text or not jd_text.strip():
        raise ValueError("Job description cannot be empty")

    prompt = build_jd_prompt(jd_text)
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

    analysis = JDAnalysis.model_validate(response)

    return analysis.model_dump()
