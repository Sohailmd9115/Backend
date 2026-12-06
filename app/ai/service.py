import json
import re
from typing import Any

import httpx

from app.core.config import settings


_STOPWORDS = {
    "about", "after", "all", "also", "and", "are", "been", "being", "between",
    "both", "build", "can", "data", "experience", "for", "from", "have", "how",
    "into", "its", "job", "more", "must", "need", "our", "out", "role", "should",
    "such", "team", "that", "the", "their", "them", "then", "this", "those",
    "through", "use", "using", "very", "was", "were", "what", "when", "where",
    "which", "will", "with", "work", "years", "you", "your",
}

_REASONING_MARKERS = {
    "because", "example", "therefore", "however", "tradeoff", "trade-off",
    "scale", "latency", "throughput", "transaction", "acid", "index", "cache",
    "security", "testing", "monitor", "rollback", "async", "queue", "architecture",
    "performance", "complexity", "reliability", "metrics",
}


def _extract_keywords(*texts: str | None) -> list[str]:
    tokens: list[str] = []
    seen: set[str] = set()
    for text in texts:
        if not text:
            continue
        for raw in re.findall(r"[A-Za-z0-9_+#.-]{2,}", text.lower()):
            cleaned = raw.strip(".,-:")
            if len(cleaned) < 2 or cleaned in _STOPWORDS:
                continue
            if cleaned not in seen:
                seen.add(cleaned)
                tokens.append(cleaned)
    return tokens


def _score_to_recommendation(score: float) -> str:
    if score >= 85:
        return "STRONG_HIRE"
    if score >= 70:
        return "HIRE"
    if score >= 50:
        return "HOLD"
    return "NO_HIRE"


def _call_external_ai_service(endpoint_path: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    if not settings.AI_SERVICE_URL:
        return None
    base = settings.AI_SERVICE_URL.rstrip("/")
    url = f"{base}/{endpoint_path.lstrip('/')}"
    headers = {"Content-Type": "application/json"}
    if settings.AI_SERVICE_API_KEY:
        headers["Authorization"] = f"Bearer {settings.AI_SERVICE_API_KEY}"

    try:
        with httpx.Client(timeout=settings.AI_TIMEOUT_SECONDS) as client:
            resp = client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, dict):
                return data
    except Exception:
        return None
    return None


def _call_llm_json(system_prompt: str, user_prompt: str) -> tuple[str, str, dict[str, Any]] | None:
    provider = (settings.AI_PROVIDER or "LOCAL_FALLBACK").upper()

    if provider == "OPENAI" and settings.OPENAI_API_KEY:
        try:
            with httpx.Client(timeout=settings.AI_TIMEOUT_SECONDS) as client:
                resp = client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": settings.AI_MODEL_NAME or "gpt-4o-mini",
                        "response_format": {"type": "json_object"},
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                        "temperature": 0.2,
                    },
                )
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
                return "OPENAI", settings.AI_MODEL_NAME or "gpt-4o-mini", json.loads(content)
        except Exception:
            return None

    if provider == "GEMINI" and settings.GEMINI_API_KEY:
        model = settings.AI_MODEL_NAME or "gemini-2.0-flash"
        try:
            with httpx.Client(timeout=settings.AI_TIMEOUT_SECONDS) as client:
                resp = client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    params={"key": settings.GEMINI_API_KEY},
                    json={
                        "contents": [
                            {
                                "parts": [
                                    {"text": f"{system_prompt}\n\nRespond ONLY with valid JSON.\n\n{user_prompt}"}
                                ]
                            }
                        ],
                        "generationConfig": {"responseMimeType": "application/json"},
                    },
                )
                resp.raise_for_status()
                text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                return "GEMINI", model, json.loads(text)
        except Exception:
            return None

    return None


def get_ai_provider_status() -> dict[str, Any]:
    provider = (settings.AI_PROVIDER or "LOCAL_FALLBACK").upper()
    external_configured = bool(settings.AI_SERVICE_URL)
    openai_configured = provider == "OPENAI" and bool(settings.OPENAI_API_KEY)
    gemini_configured = provider == "GEMINI" and bool(settings.GEMINI_API_KEY)

    active_provider = "LOCAL_FALLBACK"
    if external_configured:
        active_provider = "EXTERNAL_HTTP"
    elif openai_configured:
        active_provider = "OPENAI"
    elif gemini_configured:
        active_provider = "GEMINI"

    return {
        "configured_provider": provider,
        "active_provider": active_provider,
        "model_name": settings.AI_MODEL_NAME,
        "external_service_configured": external_configured,
        "fallback_enabled": True,
    }


def evaluate_interview_payload(
    *,
    job_title: str,
    job_requirements: str | None,
    job_description: str | None,
    candidate_skills: list[str],
    responses: list[dict[str, Any]],
    custom_instructions: str | None = None,
) -> dict[str, Any]:
    """Evaluate interview Q&A via external AI/LLM if configured, else deterministic NLP scorer."""
    request_payload = {
        "job_title": job_title,
        "job_requirements": job_requirements,
        "job_description": job_description,
        "candidate_skills": candidate_skills,
        "responses": responses,
        "custom_instructions": custom_instructions,
    }

    external_result = _call_external_ai_service("/evaluate-interview", request_payload)
    if external_result and "overall_score" in external_result:
        external_result.setdefault("provider", "EXTERNAL_HTTP")
        external_result.setdefault("model_name", settings.AI_MODEL_NAME)
        external_result.setdefault(
            "recommendation",
            _score_to_recommendation(float(external_result["overall_score"])),
        )
        return external_result

    llm_result = _call_llm_json(
        "You are an expert technical interview evaluator. Return JSON with keys: "
        "overall_score (0-100 float), recommendation (STRONG_HIRE|HIRE|HOLD|NO_HIRE), "
        "strengths (list of strings), weaknesses (list of strings), skill_matches (list), "
        "missing_skills (list), response_scores (list of {question_index, score, evaluation_notes}), summary (string).",
        json.dumps(request_payload),
    )
    if llm_result and "overall_score" in llm_result[2]:
        provider, model_name, parsed = llm_result
        parsed["provider"] = provider
        parsed["model_name"] = model_name
        parsed.setdefault(
            "recommendation",
            _score_to_recommendation(float(parsed["overall_score"])),
        )
        return parsed

    # Deterministic local NLP scoring fallback
    job_keywords = _extract_keywords(job_title, job_requirements, job_description)
    skill_lower = {s.strip().lower() for s in candidate_skills if s and s.strip()}
    combined_answers = " ".join(r.get("answer_text", "") for r in responses).lower()
    answer_keywords = set(_extract_keywords(combined_answers))

    skill_matches = [
        s for s in candidate_skills
        if s and (s.lower() in combined_answers or s.lower() in " ".join(job_keywords))
    ]
    missing_skills = [
        kw for kw in job_keywords[:10]
        if kw not in answer_keywords and kw not in skill_lower
    ][:5]

    response_scores: list[dict[str, Any]] = []
    strengths: list[str] = []
    weaknesses: list[str] = []

    for resp in responses:
        q_idx = resp["question_index"]
        q_text = resp.get("question_text", "")
        a_text = resp.get("answer_text", "").strip()
        words = re.findall(r"\b\w+\b", a_text.lower())
        word_count = len(words)

        q_keywords = set(_extract_keywords(q_text)) | set(job_keywords[:12])
        a_tokens = set(words)
        overlap = q_keywords & a_tokens
        reasoning_hits = _REASONING_MARKERS & a_tokens

        depth_score = min(40.0, (word_count / 35.0) * 40.0)
        relevance_score = min(40.0, (len(overlap) / max(1, min(len(q_keywords), 6))) * 40.0)
        reasoning_score = min(20.0, len(reasoning_hits) * 7.0 + (8.0 if word_count >= 12 else 2.0))
        q_score = round(min(100.0, max(15.0, depth_score + relevance_score + reasoning_score)), 2)

        if q_score >= 75:
            note = f"Strong, relevant answer covering key concepts ({', '.join(sorted(overlap)[:4]) or 'core topic'})."
        elif q_score >= 55:
            note = "Adequate answer; could include deeper examples or technical trade-offs."
        else:
            note = "Brief or incomplete answer; lacks sufficient technical detail."

        response_scores.append(
            {
                "question_index": q_idx,
                "score": q_score,
                "evaluation_notes": note,
            }
        )

    overall_score = round(
        sum(item["score"] for item in response_scores) / max(1, len(response_scores)),
        2,
    )
    recommendation = _score_to_recommendation(overall_score)

    if overall_score >= 75:
        strengths.append("Demonstrates solid domain understanding across interview responses.")
    if skill_matches:
        strengths.append(f"Demonstrated alignment with skills: {', '.join(skill_matches[:5])}.")
    if not strengths:
        strengths.append("Completed interview responses for review.")

    if overall_score < 70:
        weaknesses.append("Responses could provide greater depth and concrete engineering examples.")
    if missing_skills:
        weaknesses.append(f"Limited coverage of role keywords: {', '.join(missing_skills[:5])}.")

    summary = (
        f"AI evaluation for {job_title} scored {overall_score}/100 ({recommendation}) "
        f"across {len(responses)} response(s)."
    )

    return {
        "provider": "LOCAL_FALLBACK",
        "model_name": settings.AI_MODEL_NAME,
        "overall_score": overall_score,
        "recommendation": recommendation,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "skill_matches": skill_matches,
        "missing_skills": missing_skills,
        "response_scores": response_scores,
        "summary": summary,
    }


def screen_candidate_payload(
    *,
    job_title: str,
    job_requirements: str | None,
    job_description: str | None,
    experience_level: str | None,
    candidate_name: str,
    candidate_skills: list[str],
    experience_years: float | None,
    notes: str | None,
    resume_text: str | None = None,
) -> dict[str, Any]:
    """Score candidate profile/resume fit against a job description."""
    request_payload = {
        "job_title": job_title,
        "job_requirements": job_requirements,
        "job_description": job_description,
        "experience_level": experience_level,
        "candidate_name": candidate_name,
        "candidate_skills": candidate_skills,
        "experience_years": experience_years,
        "notes": notes,
        "resume_text": resume_text,
    }

    external_result = _call_external_ai_service("/screen-candidate", request_payload)
    if external_result and "overall_score" in external_result:
        external_result.setdefault("provider", "EXTERNAL_HTTP")
        external_result.setdefault("model_name", settings.AI_MODEL_NAME)
        external_result.setdefault(
            "recommendation",
            _score_to_recommendation(float(external_result["overall_score"])),
        )
        return external_result

    llm_result = _call_llm_json(
        "You are an expert ATS resume screener. Return JSON with keys: "
        "overall_score (0-100 float), recommendation (STRONG_HIRE|HIRE|HOLD|NO_HIRE), "
        "strengths (list), weaknesses (list), skill_matches (list), missing_skills (list), summary (string).",
        json.dumps(request_payload),
    )
    if llm_result and "overall_score" in llm_result[2]:
        provider, model_name, parsed = llm_result
        parsed["provider"] = provider
        parsed["model_name"] = model_name
        parsed.setdefault("response_scores", [])
        parsed.setdefault(
            "recommendation",
            _score_to_recommendation(float(parsed["overall_score"])),
        )
        return parsed

    job_keywords = _extract_keywords(job_title, job_requirements, job_description)
    cand_text = " ".join(
        filter(None, [" ".join(candidate_skills), notes, resume_text])
    ).lower()
    cand_keywords = set(_extract_keywords(cand_text))

    skill_matches = [
        s for s in candidate_skills
        if s.strip().lower() in set(job_keywords) or s.strip().lower() in " ".join(job_keywords)
    ]
    matched_kw = [kw for kw in job_keywords if kw in cand_keywords]
    missing_skills = [kw for kw in job_keywords[:12] if kw not in cand_keywords][:6]

    keyword_ratio = len(matched_kw) / max(1, min(len(job_keywords), 10))
    keyword_score = min(70.0, keyword_ratio * 70.0)
    exp_score = min(30.0, (experience_years or 1.0) * 6.0)
    overall_score = round(min(100.0, max(20.0, keyword_score + exp_score)), 2)
    recommendation = _score_to_recommendation(overall_score)

    strengths = []
    if skill_matches:
        strengths.append(f"Matching candidate skills: {', '.join(skill_matches[:6])}.")
    if experience_years is not None:
        strengths.append(f"Reported {experience_years} years of experience.")
    if not strengths:
        strengths.append("Profile parsed successfully against job requirements.")

    weaknesses = []
    if missing_skills:
        weaknesses.append(f"Missing or unverified job keywords: {', '.join(missing_skills[:5])}.")

    return {
        "provider": "LOCAL_FALLBACK",
        "model_name": settings.AI_MODEL_NAME,
        "overall_score": overall_score,
        "recommendation": recommendation,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "skill_matches": skill_matches or matched_kw[:6],
        "missing_skills": missing_skills,
        "response_scores": [],
        "summary": (
            f"Resume screening for {candidate_name} on {job_title}: "
            f"{overall_score}/100 ({recommendation})."
        ),
    }


def generate_questions_payload(
    *,
    job_title: str,
    requirements: str | None,
    description: str | None,
    experience_level: str | None,
    count: int = 5,
) -> dict[str, Any]:
    """Generate role-specific interview questions."""
    request_payload = {
        "job_title": job_title,
        "requirements": requirements,
        "description": description,
        "experience_level": experience_level,
        "count": count,
    }

    external_result = _call_external_ai_service("/generate-questions", request_payload)
    if external_result and isinstance(external_result.get("questions"), list):
        external_result.setdefault("provider", "EXTERNAL_HTTP")
        external_result.setdefault("model_name", settings.AI_MODEL_NAME)
        return external_result

    llm_result = _call_llm_json(
        "You are an expert technical recruiter. Return JSON with key 'questions' containing a list of objects "
        "with keys: question (string), category (string), difficulty (EASY|MEDIUM|HARD), max_score (float).",
        json.dumps(request_payload),
    )
    if llm_result and isinstance(llm_result[2].get("questions"), list):
        provider, model_name, parsed = llm_result
        parsed["provider"] = provider
        parsed["model_name"] = model_name
        return parsed

    keywords = _extract_keywords(requirements, description, job_title)
    templates = [
        (
            f"Walk through a real-world project you built for a {job_title} role and key architectural decisions.",
            "ARCHITECTURE",
            "MEDIUM",
        ),
        (
            f"How do you apply {keywords[0] if keywords else job_title} best practices to ensure reliability and maintainability?",
            "TECHNICAL",
            "MEDIUM",
        ),
        (
            f"Describe a challenging production bug involving {keywords[1] if len(keywords) > 1 else 'core systems'} and how you resolved it.",
            "PROBLEM_SOLVING",
            "HARD",
        ),
        (
            f"How do you approach testing, performance tuning, and security for {job_title} deliverables?",
            "QUALITY",
            "MEDIUM",
        ),
        (
            f"Explain trade-offs you consider when scaling systems or workflows for {experience_level or 'production'} environments.",
            "SYSTEM_DESIGN",
            "HARD",
        ),
    ]

    questions = []
    for idx in range(count):
        q_text, cat, diff = templates[idx % len(templates)]
        if idx >= len(templates):
            kw = keywords[idx % max(1, len(keywords))] if keywords else job_title
            q_text = f"Deep dive #{idx + 1}: How would you design and validate a solution using {kw}?"
        questions.append(
            {
                "question": q_text,
                "category": cat,
                "difficulty": diff,
                "max_score": 10.0,
            }
        )

    return {
        "provider": "LOCAL_FALLBACK",
        "model_name": settings.AI_MODEL_NAME,
        "questions": questions,
    }
