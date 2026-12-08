
import os
import tempfile

from fastapi import ( # type: ignore
    APIRouter,
    Depends,
    HTTPException,
    Query,
    status,
    UploadFile,
    File,
    Form,
)
from sqlalchemy.orm import Session, joinedload # type: ignore

from starlette.concurrency import run_in_threadpool # type: ignore

from app.ai.service import (
    evaluate_interview_payload,
    generate_questions_payload,
    get_ai_provider_status,
    screen_candidate_payload,
)
from app.ai.document_intelligence.pipeline import process_documents
from app.ai.document_intelligence.ai_integration import (
    resume_ai,
    jd_ai,
    cloud_embeddings,
)
from app.audit.service import record_audit_log
from app.auth.dependencies import get_all_admins
from app.billing.credits_service import apply_credit_change
from app.core.permissions import (
    get_active_company_or_404,
    resolve_company_scope,
    verify_company_resource_access,
)
from app.database.connection import get_db
from app.models import (
    AIEvaluation,
    Candidate,
    DocumentAnalysis,
    Interview,
    Job,
    User,
)
from app.notifications.service import create_notification
from app.schemas.ai import (
    AICandidateScreenRequest,
    AIEvaluationResponse,
    AIInterviewEvaluateRequest,
    AIQuestionGenerateRequest,
    EvaluationType,
    RecommendationType,
)
from app.schemas.interview import InterviewDetailOut


router = APIRouter(
    prefix="/ai",
    tags=["AI & ML Integrations"],
)


# ---------------------------------------------------------
# EXISTING AI SERVICE STATUS
# ---------------------------------------------------------

@router.get("/status")
def ai_service_status(
    current_user: User = Depends(get_all_admins),
):
    return {
        "success": True,
        "message": "AI/ML integration status retrieved successfully",
        "data": get_ai_provider_status(),
    }






# ---------------------------------------------------------
# GET SAVED DOCUMENT ANALYSES
# ---------------------------------------------------------

@router.get("/document-analyses")
def get_document_analyses(
    company_id: int | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=company_id,
        require_for_write=False,
    )

    query = db.query(DocumentAnalysis)

    if scoped_company_id is not None:
        query = query.filter(
            DocumentAnalysis.company_id == scoped_company_id
        )

    analyses = (
        query.order_by(DocumentAnalysis.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )

    return {
        "success": True,
        "message": "Document analyses retrieved successfully",
        "data": [
            {
                "id": item.id,
                "company_id": item.company_id,
                "created_by": item.created_by,
                "filename": item.filename,
                "file_type": item.file_type,
                "ats_score": item.ats_score,
                "relevance_score": item.relevance_score,
                "analysis_result": item.analysis_result,
                "created_at": item.created_at,
            }
            for item in analyses
        ],
        "pagination": {
            "skip": skip,
            "limit": limit,
            "returned": len(analyses),
        },
    }

# ---------------------------------------------------------
# EXISTING AI CANDIDATE SCREENING
# ---------------------------------------------------------

@router.post("/evaluate-interview/{interview_id}", status_code=status.HTTP_201_CREATED)
def ai_evaluate_interview(
    interview_id: int,
    request: AIInterviewEvaluateRequest = AIInterviewEvaluateRequest(),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    interview = (
        db.query(Interview)
        .options(
            joinedload(Interview.job),
            joinedload(Interview.candidate),
            joinedload(Interview.responses),
        )
        .filter(Interview.id == interview_id)
        .first()
    )
    if not interview:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Interview not found",
        )

    verify_company_resource_access(current_user, interview.company_id)
    get_active_company_or_404(db, interview.company_id)

    if not interview.responses:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot run AI evaluation on an interview with no submitted responses",
        )

    credits_used = 0
    if request.consume_credits and request.credit_cost > 0:
        apply_credit_change(
            db,
            company_id=interview.company_id,
            delta=-request.credit_cost,
            transaction_type="DEDUCTION",
            description=f"AI evaluation for interview #{interview.id}",
            reference_type="INTERVIEW",
            reference_id=interview.id,
            created_by=current_user.id,
        )
        credits_used = request.credit_cost

    ai_result = evaluate_interview_payload(
        job_title=interview.job.title,
        job_requirements=interview.job.requirements,
        job_description=interview.job.description,
        candidate_skills=interview.candidate.skills or [],
        responses=[
            {
                "question_index": r.question_index,
                "question_text": r.question_text,
                "answer_text": r.answer_text,
            }
            for r in interview.responses
        ],
        custom_instructions=request.custom_instructions,
    )

    if request.apply_to_interview:
        resp_by_idx = {r.question_index: r for r in interview.responses}
        for item in ai_result.get("response_scores", []):
            resp = resp_by_idx.get(item.get("question_index"))
            if resp:
                if item.get("score") is not None:
                    resp.score = float(item["score"])
                if item.get("evaluation_notes"):
                    resp.evaluation_notes = item["evaluation_notes"]
        interview.overall_score = float(ai_result["overall_score"])
        interview.summary = ai_result.get("summary")

    evaluation = AIEvaluation(
        company_id=interview.company_id,
        job_id=interview.job_id,
        candidate_id=interview.candidate_id,
        interview_id=interview.id,
        evaluation_type="INTERVIEW_EVALUATION",
        provider=ai_result.get("provider", "LOCAL_FALLBACK"),
        model_name=ai_result.get("model_name"),
        overall_score=float(ai_result["overall_score"]),
        recommendation=ai_result["recommendation"],
        strengths=ai_result.get("strengths", []),
        weaknesses=ai_result.get("weaknesses", []),
        skill_matches=ai_result.get("skill_matches", []),
        missing_skills=ai_result.get("missing_skills", []),
        response_scores=ai_result.get("response_scores", []),
        summary=ai_result.get("summary"),
        raw_payload=ai_result,
        credits_used=credits_used,
        status="COMPLETED",
        created_by=current_user.id,
    )
    db.add(evaluation)
    db.flush()

    record_audit_log(
        db,
        action="AI_INTERVIEW_EVALUATED",
        entity_type="AI_EVALUATION",
        entity_id=evaluation.id,
        company_id=interview.company_id,
        actor=current_user,
        description=(
            f"AI evaluation #{evaluation.id} completed for interview #{interview.id} "
            f"(score={evaluation.overall_score})"
        ),
        metadata={
            "interview_id": interview.id,
            "candidate_id": interview.candidate_id,
            "provider": evaluation.provider,
            "credits_used": credits_used,
        },
    )
    create_notification(
        db,
        company_id=interview.company_id,
        notification_type="AI_EVALUATION_READY",
        title="AI Interview Evaluation Ready",
        message=(
            f"AI evaluation completed for {interview.candidate.full_name} "
            f"({interview.job.title}): {evaluation.overall_score}/100 ({evaluation.recommendation})."
        ),
        related_entity_type="AI_EVALUATION",
        related_entity_id=evaluation.id,
        created_by=current_user.id,
    )

    db.commit()
    db.refresh(evaluation)

    return {
        "success": True,
        "message": "Interview evaluated by AI service successfully",
        "data": AIEvaluationResponse.model_validate(evaluation).model_dump(),
    }

@router.post(
    "/screen-candidate/{candidate_id}",
    status_code=status.HTTP_201_CREATED,
)
def ai_screen_candidate(
    candidate_id: int,
    request: AICandidateScreenRequest = AICandidateScreenRequest(),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    candidate = (
        db.query(Candidate)
        .options(joinedload(Candidate.job))
        .filter(Candidate.id == candidate_id)
        .first()
    )

    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Candidate not found",
        )

    verify_company_resource_access(current_user, candidate.company_id)
    get_active_company_or_404(db, candidate.company_id)

    credits_used = 0

    if request.consume_credits and request.credit_cost > 0:
        apply_credit_change(
            db,
            company_id=candidate.company_id,
            delta=-request.credit_cost,
            transaction_type="DEDUCTION",
            description=f"AI resume screening for candidate #{candidate.id}",
            reference_type="CANDIDATE",
            reference_id=candidate.id,
            created_by=current_user.id,
        )
        credits_used = request.credit_cost

    ai_result = screen_candidate_payload(
        job_title=candidate.job.title,
        job_requirements=candidate.job.requirements,
        job_description=candidate.job.description,
        experience_level=candidate.job.experience_level,
        candidate_name=candidate.full_name,
        candidate_skills=candidate.skills or [],
        experience_years=candidate.experience_years,
        notes=candidate.notes,
        resume_text=request.resume_text,
    )

    evaluation = AIEvaluation(
        company_id=candidate.company_id,
        job_id=candidate.job_id,
        candidate_id=candidate.id,
        interview_id=None,
        evaluation_type="RESUME_SCREENING",
        provider=ai_result.get("provider", "LOCAL_FALLBACK"),
        model_name=ai_result.get("model_name"),
        overall_score=float(ai_result["overall_score"]),
        recommendation=ai_result["recommendation"],
        strengths=ai_result.get("strengths", []),
        weaknesses=ai_result.get("weaknesses", []),
        skill_matches=ai_result.get("skill_matches", []),
        missing_skills=ai_result.get("missing_skills", []),
        response_scores=[],
        summary=ai_result.get("summary"),
        raw_payload=ai_result,
        credits_used=credits_used,
        status="COMPLETED",
        created_by=current_user.id,
    )

    db.add(evaluation)
    db.flush()

    record_audit_log(
        db,
        action="AI_CANDIDATE_SCREENED",
        entity_type="AI_EVALUATION",
        entity_id=evaluation.id,
        company_id=candidate.company_id,
        actor=current_user,
        description=(
            f"AI resume screening #{evaluation.id} completed "
            f"for candidate #{candidate.id} "
            f"(score={evaluation.overall_score})"
        ),
        metadata={
            "candidate_id": candidate.id,
            "credits_used": credits_used,
        },
    )

    db.commit()
    db.refresh(evaluation)

    return {
        "success": True,
        "message": "Candidate screened by AI service successfully",
        "data": AIEvaluationResponse.model_validate(evaluation).model_dump(),
    }


# ---------------------------------------------------------
# EXISTING AI QUESTION GENERATION
# ---------------------------------------------------------

@router.post("/generate-questions")
def ai_generate_questions(
    request: AIQuestionGenerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    job = None

    if request.job_id is not None:
        job = db.query(Job).filter(Job.id == request.job_id).first()

        if not job:
            raise HTTPException(
                status_code=404,
                detail="Job not found",
            )

        verify_company_resource_access(current_user, job.company_id)
        get_active_company_or_404(db, job.company_id)

    job_title = request.job_title or (job.title if job else None)

    if not job_title:
        raise HTTPException(
            status_code=422,
            detail="Either job_id or job_title is required",
        )

    if request.consume_credits and request.credit_cost > 0:
        target_company_id = (
            job.company_id if job else current_user.company_id
        )

        if target_company_id is None:
            raise HTTPException(
                status_code=422,
                detail="job_id is required to deduct company credits",
            )

        apply_credit_change(
            db,
            company_id=target_company_id,
            delta=-request.credit_cost,
            transaction_type="DEDUCTION",
            description=f"AI question generation for {job_title}",
            reference_type="JOB",
            reference_id=job.id if job else None,
            created_by=current_user.id,
        )

    result = generate_questions_payload(
        job_title=job_title,
        requirements=request.requirements or (job.requirements if job else None),
        description=request.description or (job.description if job else None),
        experience_level=request.experience_level or (
            job.experience_level if job else None
        ),
        count=request.count,
    )

    record_audit_log(
        db,
        action="AI_QUESTIONS_GENERATED",
        entity_type="JOB",
        entity_id=job.id if job else None,
        company_id=job.company_id if job else current_user.company_id,
        actor=current_user,
        description=(
            f"Generated {len(result.get('questions', []))} "
            f"AI interview questions for {job_title}"
        ),
    )

    db.commit()

    return {
        "success": True,
        "message": "Interview questions generated successfully",
        "data": result,
    }


# ---------------------------------------------------------
# EXISTING AI EVALUATION LIST
# ---------------------------------------------------------

@router.get("/evaluations")
def list_ai_evaluations(
    company_id: int | None = None,
    job_id: int | None = None,
    candidate_id: int | None = None,
    interview_id: int | None = None,
    evaluation_type: EvaluationType | None = None,
    recommendation: RecommendationType | None = None,
    min_score: float | None = Query(default=None, ge=0, le=100),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=company_id,
        require_for_write=False,
    )

    query = db.query(AIEvaluation)

    if scoped_company_id is not None:
        query = query.filter(
            AIEvaluation.company_id == scoped_company_id
        )

    if job_id is not None:
        query = query.filter(AIEvaluation.job_id == job_id)

    if candidate_id is not None:
        query = query.filter(
            AIEvaluation.candidate_id == candidate_id
        )

    if interview_id is not None:
        query = query.filter(
            AIEvaluation.interview_id == interview_id
        )

    if evaluation_type is not None:
        query = query.filter(
            AIEvaluation.evaluation_type == evaluation_type
        )

    if recommendation is not None:
        query = query.filter(
            AIEvaluation.recommendation == recommendation
        )

    if min_score is not None:
        query = query.filter(
            AIEvaluation.overall_score >= min_score
        )

    evaluations = (
        query.order_by(AIEvaluation.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )

    return {
        "success": True,
        "message": "AI evaluation results retrieved successfully",
        "data": [
            AIEvaluationResponse.model_validate(item).model_dump()
            for item in evaluations
        ],
    }


# ---------------------------------------------------------
# EXISTING GET SINGLE AI EVALUATION
# ---------------------------------------------------------

@router.get("/evaluations/{evaluation_id}")
def get_ai_evaluation(
    evaluation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    evaluation = (
        db.query(AIEvaluation)
        .filter(AIEvaluation.id == evaluation_id)
        .first()
    )

    if not evaluation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="AI evaluation not found",
        )

    verify_company_resource_access(
        current_user,
        evaluation.company_id,
    )

    candidate = (
        db.query(Candidate)
        .filter(Candidate.id == evaluation.candidate_id)
        .first()
    )

    job = (
        db.query(Job)
        .filter(Job.id == evaluation.job_id)
        .first()
    )

    return {
        "success": True,
        "message": "AI evaluation retrieved successfully",
        "data": {
            "evaluation": AIEvaluationResponse.model_validate(
                evaluation
            ).model_dump(),
            "candidate": (
                {
                    "id": candidate.id,
                    "full_name": candidate.full_name,
                    "email": candidate.email,
                    "recruitment_status": candidate.recruitment_status,
                    "final_decision": candidate.final_decision,
                }
                if candidate
                else None
            ),
            "job": (
                {
                    "id": job.id,
                    "title": job.title,
                    "department": job.department,
                }
                if job
                else None
            ),
        },
    }


# ---------------------------------------------------------
# EXISTING CANDIDATE AI AND INTERVIEW EVALUATIONS
# ---------------------------------------------------------

@router.get("/candidates/{candidate_id}/evaluations")
def get_candidate_ai_and_interview_evaluations(
    candidate_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    candidate = (
        db.query(Candidate)
        .options(
            joinedload(Candidate.job),
            joinedload(Candidate.interviews).joinedload(
                Interview.responses
            ),
        )
        .filter(Candidate.id == candidate_id)
        .first()
    )

    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Candidate not found",
        )

    verify_company_resource_access(
        current_user,
        candidate.company_id,
    )

    ai_evals = (
        db.query(AIEvaluation)
        .filter(AIEvaluation.candidate_id == candidate.id)
        .order_by(AIEvaluation.id.desc())
        .all()
    )

    sorted_interviews = sorted(
        candidate.interviews,
        key=lambda item: item.id,
        reverse=True,
    )

    return {
        "success": True,
        "message": "Candidate AI and interview evaluations retrieved successfully",
        "data": {
            "candidate_id": candidate.id,
            "full_name": candidate.full_name,
            "job_title": (
                candidate.job.title if candidate.job else None
            ),
            "ai_evaluations": [
                AIEvaluationResponse.model_validate(e).model_dump()
                for e in ai_evals
            ],
            "interviews": [
                InterviewDetailOut.model_validate(i).model_dump()
                for i in sorted_interviews
            ],
        },
    }


# ---------------------------------------------------------
# NEW DOCUMENT INTELLIGENCE API
# ---------------------------------------------------------

@router.post("/analyze-document")
async def analyze_document(
    resume: UploadFile = File(...),
    job_description: str = Form(...),
    company_id: int | None = Form(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    MAX_FILE_SIZE = 10 * 1024 * 1024
    temp_path = None

    try:
        # 1. Validate company access
        scoped_company_id = resolve_company_scope(
            current_user,
            requested_company_id=company_id,
            require_for_write=True,
        )

        if scoped_company_id is None:
            raise HTTPException(
                status_code=422,
                detail="A valid company ID is required",
            )

        get_active_company_or_404(
            db,
            scoped_company_id,
        )

        # 2. Validate job description
        if not job_description.strip():
            raise HTTPException(
                status_code=400,
                detail="Job description cannot be empty",
            )

        # 3. Validate file extension
        filename = resume.filename or ""
        extension = os.path.splitext(filename)[1].lower()

        if extension not in (".pdf", ".docx"):
            raise HTTPException(
                status_code=400,
                detail="Only PDF and DOCX files are supported",
            )

        # 4. Read file and validate size
        file_content = await resume.read(MAX_FILE_SIZE + 1)

        if not file_content:
            raise HTTPException(
                status_code=400,
                detail="Uploaded resume is empty",
            )

        if len(file_content) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413,
                detail="Resume file must not exceed 10 MB",
            )

        # 5. Save resume temporarily
        with tempfile.NamedTemporaryFile(
            mode="wb",
            suffix=extension,
            delete=False,
        ) as temp_file:
            temp_file.write(file_content)
            temp_path = temp_file.name

        # 6. Execute document analysis
        result = await run_in_threadpool(
            process_documents,
            temp_path,
            job_description,
            resume_ai,
            jd_ai,
            cloud_embeddings,
        )

        # 7. Return result
        return {
            "success": True,
            "message": "Document analysis completed successfully",
            "company_id": scoped_company_id,
            "data": result,
        }

    except HTTPException:
        raise

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from None

    except RuntimeError:
        raise HTTPException(
            status_code=503,
            detail=(
                "AI providers are currently unavailable. "
                "Please try again later."
            ),
        ) from None

    except Exception:
        raise HTTPException(
            status_code=502,
            detail=(
                "Document analysis failed. "
                "Please check the AI provider configuration."
            ),
        ) from None

    finally:
        # 8. Remove temporary resume file
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)

        await resume.close()
