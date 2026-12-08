from app.ai.document_intelligence.resume_parser import parse_resume
from app.ai.document_intelligence.resume_analyzer import analyze_resume
from app.ai.document_intelligence.ats_scorer import calculate_ats_score
from app.ai.document_intelligence.jd_summarizer import analyze_jd
from app.ai.document_intelligence.relevance_scorer import calculate_relevance
from app.ai.document_intelligence.embeddings import calculate_semantic_similarity
from app.ai.document_intelligence.schemas.document_schema import DocumentAnalysis


def process_documents(
    resume_path,
    jd_text,
    resume_ai_function,
    jd_ai_function,
    embedding_function,
):
    if not jd_text or not jd_text.strip():
        raise ValueError("Job description cannot be empty")

    # Step 1: Parse resume
    parsed_resume = parse_resume(resume_path)

    # Step 2: Analyze resume
    resume_analysis = analyze_resume(
        parsed_resume["text"],
        resume_ai_function,
    )

    # Step 3: Calculate ATS score
    ats_result = calculate_ats_score(
        parsed_resume["text"],
        resume_analysis,
    )

    # Step 4: Analyze job description
    jd_analysis = analyze_jd(
        jd_text,
        jd_ai_function,
    )

    # Step 5: Calculate relevance
    relevance_result = calculate_relevance(
        resume_analysis,
        jd_analysis,
        embedding_function,
    )

    # Step 6: Build final response
    result = DocumentAnalysis(
        resume_summary=resume_analysis["summary"],
        jd_summary=jd_analysis["summary"],
        candidate_skills=resume_analysis["technical_skills"],
        required_skills=jd_analysis["required_skills"],
        matched_skills=relevance_result["matched_skills"],
        missing_skills=relevance_result["missing_skills"],
        experience_years=resume_analysis["experience_years"],
        ats_score=ats_result["ats_score"],
        relevance_score=relevance_result["relevance_score"],
    )

    return {
        "document_analysis": result.model_dump(),
        "resume_analysis": resume_analysis,
        "jd_analysis": jd_analysis,
        "ats_details": ats_result,
        "relevance_details": relevance_result,
    }
