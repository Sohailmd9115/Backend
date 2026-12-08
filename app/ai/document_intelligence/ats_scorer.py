import re


def calculate_ats_score(resume_text, resume_analysis):
    if not resume_text or not resume_text.strip():
        raise ValueError("Resume text cannot be empty")

    text = resume_text.lower()

    # 1. Structure: 25 marks
    structure_sections = [
        "education",
        "skills",
        "experience",
        "projects",
        "summary",
    ]

    structure_score = sum(
        5 for section in structure_sections
        if re.search(r"\b" + section + r"\b", text)
    )

    # 2. Parseability: 25 marks
    parseability_score = 25

    if len(text.split()) < 50:
        parseability_score -= 10

    if "\ufffd" in resume_text:
        parseability_score -= 10

    parseability_score = max(0, parseability_score)

    # 3. Completeness: 20 marks
    completeness_score = 0

    if resume_analysis.get("technical_skills"):
        completeness_score += 10

    if (
        resume_analysis.get("experience_years") is not None
        or resume_analysis.get("previous_roles")
    ):
        completeness_score += 5

    if resume_analysis.get("projects"):
        completeness_score += 5

    # 4. Essential sections: 20 marks
    essential_score = 0

    if re.search(r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b", text):
        essential_score += 5

    if resume_analysis.get("education"):
        essential_score += 5

    if resume_analysis.get("summary"):
        essential_score += 5

    if resume_analysis.get("technical_skills"):
        essential_score += 5

    # 5. Formatting: 10 marks
    formatting_score = 0

    if len(resume_text.split()) >= 100:
        formatting_score += 5

    if "\ufffd" not in resume_text:
        formatting_score += 5

    ats_score = (
        structure_score
        + parseability_score
        + completeness_score
        + essential_score
        + formatting_score
    )

    missing_sections = [
        section
        for section in structure_sections
        if not re.search(r"\b" + section + r"\b", text)
    ]

    suggestions = [
        f"Consider adding a {section} section."
        for section in missing_sections
    ]

    return {
        "ats_score": round(ats_score, 2),
        "score_breakdown": {
            "structure": structure_score,
            "parseability": parseability_score,
            "completeness": completeness_score,
            "essential_sections": essential_score,
            "formatting": formatting_score,
        },
        "missing_sections": missing_sections,
        "suggestions": suggestions,
    }
