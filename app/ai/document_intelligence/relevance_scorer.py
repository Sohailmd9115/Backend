from app.ai.document_intelligence.embeddings import (
    calculate_semantic_similarity,
)


def calculate_relevance(
    resume_analysis,
    jd_analysis,
    embedding_function,
):
    candidate_skills = {
        skill.strip().lower()
        for skill in resume_analysis.get("technical_skills", [])
        if skill.strip()
    }

    required_skills = {
        skill.strip().lower()
        for skill in jd_analysis.get("required_skills", [])
        if skill.strip()
    }

    matched_skills = sorted(candidate_skills & required_skills)
    missing_skills = sorted(required_skills - candidate_skills)

    # Required skills: 40%
    skill_score = (
        len(matched_skills) / len(required_skills) * 100
        if required_skills else None
    )

    # Semantic similarity: 30%
    semantic_result = calculate_semantic_similarity(
        resume_analysis.get("summary", ""),
        jd_analysis.get("summary", ""),
        embedding_function,
    )

    semantic_score = semantic_result["similarity_score"]

    # Experience: 20%
    candidate_experience = resume_analysis.get("experience_years")
    required_experience = jd_analysis.get("min_experience_years")

    if candidate_experience is None or required_experience is None:
        experience_score = None
    elif required_experience <= 0:
        experience_score = 100.0
    else:
        experience_score = min(
            candidate_experience / required_experience, 1.0
        ) * 100

    # Qualifications: 10%
    candidate_education = {
        item.strip().lower()
        for item in resume_analysis.get("education", [])
        if item.strip()
    }

    required_qualifications = {
        item.strip().lower()
        for item in jd_analysis.get("qualifications", [])
        if item.strip()
    }

    if not required_qualifications:
        qualification_score = None
    else:
        qualification_score = (
            len(candidate_education & required_qualifications)
            / len(required_qualifications)
        ) * 100

    components = [
        (skill_score, 40),
        (semantic_score, 30),
        (experience_score, 20),
        (qualification_score, 10),
    ]

    available = [
        (score, weight)
        for score, weight in components
        if score is not None
    ]

    if not available:
        raise ValueError(
            "Insufficient information to calculate relevance score"
        )

    total_weight = sum(weight for _, weight in available)

    relevance_score = sum(
        score * weight for score, weight in available
    ) / total_weight

    return {
        "relevance_score": round(relevance_score, 2),
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "semantic_similarity": semantic_result["similarity"],
        "score_breakdown": {
            "skill_match": skill_score,
            "semantic_similarity": semantic_score,
            "experience_match": experience_score,
            "qualification_match": qualification_score,
        },
        "scoring_coverage": round(total_weight, 2),
    }
