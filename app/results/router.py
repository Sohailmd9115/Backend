from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.auth.dependencies import get_all_admins
from app.core.permissions import (
    resolve_company_scope,
    verify_company_resource_access,
)
from app.database.connection import get_db
from app.models import Candidate, Interview, Job, User
from app.schemas.candidate import (
    CandidateResponse,
    FinalDecision,
    RecruitmentStatus,
)
from app.schemas.interview import InterviewDetailOut, InterviewStatus
from app.schemas.job import JobResponse

router = APIRouter(prefix="/results", tags=["Results"])


def _latest_interview(interviews: list[Interview]) -> Interview | None:
    if not interviews:
        return None
    return max(interviews, key=lambda item: item.id)


@router.get("/")
def list_unified_results(
    company_id: int | None = None,
    job_id: int | None = None,
    recruitment_status: RecruitmentStatus | None = None,
    final_decision: FinalDecision | None = None,
    interview_status: InterviewStatus | None = None,
    search: str | None = None,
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

    query = db.query(Candidate).options(
        joinedload(Candidate.job),
        joinedload(Candidate.interviews).joinedload(Interview.responses),
    )

    if scoped_company_id is not None:
        query = query.filter(Candidate.company_id == scoped_company_id)
    if job_id is not None:
        query = query.filter(Candidate.job_id == job_id)
    if recruitment_status is not None:
        query = query.filter(Candidate.recruitment_status == recruitment_status)
    if final_decision is not None:
        query = query.filter(Candidate.final_decision == final_decision)
    if search:
        term = f"%{search.strip()}%"
        query = query.join(Candidate.job).filter(
            Candidate.full_name.ilike(term)
            | Candidate.email.ilike(term)
            | Job.title.ilike(term)
        )

    candidates = query.order_by(Candidate.id.desc()).all()

    if interview_status is not None:
        filtered_candidates = []
        for candidate in candidates:
            latest = _latest_interview(candidate.interviews)
            if latest and latest.status == interview_status:
                filtered_candidates.append(candidate)
        candidates = filtered_candidates

    status_counts = Counter(c.recruitment_status for c in candidates)
    decision_counts = Counter(c.final_decision for c in candidates)

    scores: list[float] = []
    completed_interviews = 0
    for candidate in candidates:
        for interview in candidate.interviews:
            if interview.status == "COMPLETED":
                completed_interviews += 1
            if interview.overall_score is not None:
                scores.append(interview.overall_score)

    paginated = candidates[skip : skip + limit]
    items = []
    for candidate in paginated:
        latest = _latest_interview(candidate.interviews)
        items.append(
            {
                "candidate": CandidateResponse.model_validate(candidate).model_dump(),
                "job": {
                    "id": candidate.job.id,
                    "title": candidate.job.title,
                    "department": candidate.job.department,
                    "status": candidate.job.status,
                },
                "total_interviews": len(candidate.interviews),
                "latest_interview": (
                    {
                        "id": latest.id,
                        "status": latest.status,
                        "interview_type": latest.interview_type,
                        "scheduled_at": latest.scheduled_at,
                        "completed_at": latest.completed_at,
                        "overall_score": latest.overall_score,
                        "summary": latest.summary,
                        "response_count": len(latest.responses),
                    }
                    if latest
                    else None
                ),
            }
        )

    return {
        "success": True,
        "message": "Unified recruitment results retrieved successfully",
        "data": {
            "summary": {
                "total_candidates": len(candidates),
                "status_counts": dict(status_counts),
                "decision_counts": dict(decision_counts),
                "completed_interviews": completed_interviews,
                "average_score": (
                    round(sum(scores) / len(scores), 2) if scores else None
                ),
            },
            "items": items,
        },
    }


@router.get("/candidates/{candidate_id}")
def get_candidate_unified_result(
    candidate_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    candidate = (
        db.query(Candidate)
        .options(
            joinedload(Candidate.job),
            joinedload(Candidate.interviews).joinedload(Interview.responses),
        )
        .filter(Candidate.id == candidate_id)
        .first()
    )
    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Candidate not found",
        )

    verify_company_resource_access(current_user, candidate.company_id)

    sorted_interviews = sorted(
        candidate.interviews, key=lambda item: item.id, reverse=True
    )

    return {
        "success": True,
        "message": "Candidate result details retrieved successfully",
        "data": {
            "candidate": CandidateResponse.model_validate(candidate).model_dump(),
            "job": JobResponse.model_validate(candidate.job).model_dump(),
            "interviews": [
                InterviewDetailOut.model_validate(interview).model_dump()
                for interview in sorted_interviews
            ],
        },
    }
