from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.auth.dependencies import get_all_admins
from app.auth.security import create_invitation_token, hash_invitation_token
from app.core.permissions import (
    get_active_company_or_404,
    resolve_company_scope,
    verify_company_resource_access,
)
from app.database.connection import get_db
from app.core.config import settings
from app.notifications.service import send_email_if_configured
from app.models import Candidate, Interview, InterviewResponse, User
from app.schemas.interview import (
    InterviewCreate,
    InterviewDetailOut,
    InterviewEvaluateRequest,
    InterviewOut,
    InterviewResponseItem,
    InterviewSessionSubmitRequest,
    InterviewStatus,
    InterviewUpdate,
    InvitationGenerateRequest,
)

router = APIRouter(prefix="/interviews", tags=["Interviews"])


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _get_authorized_interview(
    db: Session, interview_id: int, current_user: User
) -> Interview:
    interview = (
        db.query(Interview)
        .options(joinedload(Interview.responses))
        .filter(Interview.id == interview_id)
        .first()
    )
    if not interview:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Interview not found",
        )
    verify_company_resource_access(current_user, interview.company_id)
    return interview


def _issue_invitation(
    interview: Interview, expires_in_hours: int
) -> tuple[str, datetime]:
    raw_token = create_invitation_token()
    expires_at = _utcnow_naive() + timedelta(hours=expires_in_hours)

    interview.invitation_token_hash = hash_invitation_token(raw_token)
    interview.invitation_expires_at = expires_at
    if interview.status == "SCHEDULED":
        interview.status = "INVITED"

    if interview.candidate and interview.candidate.recruitment_status == "APPLIED":
        interview.candidate.recruitment_status = "INVITED"

    return raw_token, expires_at
def _send_interview_invitation_email(
    interview: Interview,
    token: str,
) -> tuple[bool, str | None]:
    candidate = interview.candidate
    job = interview.job

    invitation_url = (
        f"{settings.FRONTEND_BASE_URL.rstrip('/')}/interview/{token}"
    )

    subject = "Your HireIQ Interview Invitation"

    body = f"""Hello {candidate.full_name},

You have been invited to attend an interview.

Job Role: {job.title}
Interview Date and Time: {interview.scheduled_at.strftime('%d-%m-%Y %I:%M %p')}
Duration: {interview.duration_minutes} minutes
Interview Type: {interview.interview_type}

Click the link below to attend your interview:

{invitation_url}

Please keep this link private.

Regards,
HireIQ Team
"""

    return send_email_if_configured(
        recipient_email=candidate.email,
        subject=subject,
        body=body,
    )


def _get_valid_session_interview(db: Session, token: str) -> Interview:
    token_hash = hash_invitation_token(token)
    interview = (
        db.query(Interview)
        .options(
            joinedload(Interview.job),
            joinedload(Interview.candidate),
            joinedload(Interview.responses),
        )
        .filter(Interview.invitation_token_hash == token_hash)
        .first()
    )
    if not interview:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invalid invitation link",
        )

    if interview.status == "CANCELLED":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This interview has been cancelled",
        )

    if interview.status == "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This interview has already been completed",
        )

    now = _utcnow_naive()
    if interview.status == "EXPIRED" or (
        interview.invitation_expires_at is not None
        and interview.invitation_expires_at <= now
    ):
        if interview.status != "EXPIRED":
            interview.status = "EXPIRED"
            db.commit()
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Invitation link has expired",
        )

    return interview


def _build_session_payload(interview: Interview) -> dict:
    job = interview.job
    candidate = interview.candidate
    return {
        "interview": {
            "id": interview.id,
            "interview_type": interview.interview_type,
            "duration_minutes": interview.duration_minutes,
            "scheduled_at": interview.scheduled_at,
            "status": interview.status,
            "invitation_expires_at": interview.invitation_expires_at,
            "started_at": interview.started_at,
        },
        "candidate": {
            "id": candidate.id,
            "full_name": candidate.full_name,
            "email": candidate.email,
        },
        "job": {
            "id": job.id,
            "title": job.title,
            "department": job.department,
            "description": job.description,
            "questions": job.questions or [],
        },
        "submitted_responses": [
            InterviewResponseItem.model_validate(resp).model_dump()
            for resp in interview.responses
        ],
    }


def _complete_interview_session(interview: Interview) -> None:
    now = _utcnow_naive()
    if interview.started_at is None:
        interview.started_at = now
    interview.completed_at = now
    interview.status = "COMPLETED"
    if interview.candidate:
        interview.candidate.recruitment_status = "COMPLETED"


# --- PUBLIC CANDIDATE INTERVIEW SESSION & RESPONSE SUBMISSION APIS ---


@router.get("/session/{token}")
def get_candidate_interview_session(
    token: str,
    db: Session = Depends(get_db),
):
    interview = _get_valid_session_interview(db, token)
    return {
        "success": True,
        "message": "Interview session retrieved successfully",
        "data": _build_session_payload(interview),
    }


@router.post("/session/{token}/start")
def start_candidate_interview_session(
    token: str,
    db: Session = Depends(get_db),
):
    interview = _get_valid_session_interview(db, token)

    if interview.status in ("SCHEDULED", "INVITED"):
        interview.status = "IN_PROGRESS"
    if interview.started_at is None:
        interview.started_at = _utcnow_naive()

    if interview.candidate and interview.candidate.recruitment_status in (
        "APPLIED",
        "INVITED",
    ):
        interview.candidate.recruitment_status = "IN_PROGRESS"

    db.commit()
    db.refresh(interview)

    return {
        "success": True,
        "message": "Interview session started",
        "data": _build_session_payload(interview),
    }


@router.post("/session/{token}/responses")
def submit_interview_responses(
    token: str,
    request: InterviewSessionSubmitRequest,
    db: Session = Depends(get_db),
):
    interview = _get_valid_session_interview(db, token)

    if interview.status in ("SCHEDULED", "INVITED"):
        interview.status = "IN_PROGRESS"
    if interview.started_at is None:
        interview.started_at = _utcnow_naive()
    if interview.candidate and interview.candidate.recruitment_status in (
        "APPLIED",
        "INVITED",
    ):
        interview.candidate.recruitment_status = "IN_PROGRESS"

    job_questions = interview.job.questions or []
    existing_by_idx = {resp.question_index: resp for resp in interview.responses}
    now = _utcnow_naive()

    for item in request.responses:
        question_text = item.question_text
        if not question_text:
            if 0 <= item.question_index < len(job_questions):
                q_entry = job_questions[item.question_index]
                question_text = (
                    q_entry.get("question")
                    if isinstance(q_entry, dict)
                    else str(q_entry)
                )
            else:
                raise HTTPException(
                    status_code=422,
                    detail=f"question_text is required for question_index {item.question_index}",
                )

        existing_resp = existing_by_idx.get(item.question_index)
        if existing_resp:
            existing_resp.question_text = question_text
            existing_resp.answer_text = item.answer_text
            existing_resp.submitted_at = now
        else:
            new_resp = InterviewResponse(
                interview_id=interview.id,
                question_index=item.question_index,
                question_text=question_text,
                answer_text=item.answer_text,
                submitted_at=now,
            )
            db.add(new_resp)
            existing_by_idx[item.question_index] = new_resp

    if request.complete_interview:
        _complete_interview_session(interview)

    db.commit()
    db.refresh(interview)

    return {
        "success": True,
        "message": (
            "Interview responses submitted and session completed"
            if request.complete_interview
            else "Interview responses submitted successfully"
        ),
        "data": _build_session_payload(interview),
    }


@router.post("/session/{token}/complete")
def complete_candidate_interview_session(
    token: str,
    db: Session = Depends(get_db),
):
    interview = _get_valid_session_interview(db, token)
    _complete_interview_session(interview)

    db.commit()
    db.refresh(interview)

    return {
        "success": True,
        "message": "Interview completed successfully",
        "data": InterviewDetailOut.model_validate(interview).model_dump(),
    }


# --- ADMIN INTERVIEW SCHEDULING, INVITATION & EVALUATION APIS ---


@router.post("/", status_code=status.HTTP_201_CREATED)
def schedule_interview(
    request: InterviewCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    candidate = (
        db.query(Candidate)
        .filter(Candidate.id == request.candidate_id)
        .first()
    )

    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Candidate not found",
        )

    verify_company_resource_access(current_user, candidate.company_id)
    get_active_company_or_404(db, candidate.company_id)

    interview = Interview(
        company_id=candidate.company_id,
        job_id=candidate.job_id,
        candidate_id=candidate.id,
        scheduled_by=current_user.id,
        scheduled_at=request.scheduled_at,
        duration_minutes=request.duration_minutes,
        interview_type=request.interview_type,
        status="SCHEDULED",
    )

    interview.candidate = candidate

    invitation_data = None
    raw_token = None

    if request.generate_invitation:
        raw_token, expires_at = _issue_invitation(
            interview,
            request.expires_in_hours,
        )

        invitation_data = {
            "invitation_token": raw_token,
            "invitation_url": (
                f"{settings.FRONTEND_BASE_URL.rstrip('/')}/interview/{raw_token}"
            ),
            "expires_at": expires_at,
        }

    db.add(interview)
    db.commit()
    db.refresh(interview)

    if raw_token:
        email_sent, email_error = _send_interview_invitation_email(
            interview,
            raw_token,
        )

        invitation_data["email_sent"] = email_sent

        if not email_sent:
            invitation_data["email_error"] = email_error

    payload = InterviewOut.model_validate(interview).model_dump()

    if invitation_data:
        payload["invitation"] = invitation_data

    return {
        "success": True,
        "message": "Interview scheduled successfully",
        "data": payload,
    }

@router.get("/")
def list_interviews(
    company_id: int | None = None,
    job_id: int | None = None,
    candidate_id: int | None = None,
    interview_status: InterviewStatus | None = Query(default=None, alias="status"),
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

    query = db.query(Interview)
    if scoped_company_id is not None:
        query = query.filter(Interview.company_id == scoped_company_id)
    if job_id is not None:
        query = query.filter(Interview.job_id == job_id)
    if candidate_id is not None:
        query = query.filter(Interview.candidate_id == candidate_id)
    if interview_status is not None:
        query = query.filter(Interview.status == interview_status)

    interviews = query.order_by(Interview.id.desc()).offset(skip).limit(limit).all()

    return {
        "success": True,
        "message": "Interviews retrieved successfully",
        "data": [
            InterviewOut.model_validate(item).model_dump() for item in interviews
        ],
    }


@router.get("/{interview_id}")
def get_interview(
    interview_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    interview = _get_authorized_interview(db, interview_id, current_user)

    return {
        "success": True,
        "message": "Interview retrieved successfully",
        "data": InterviewDetailOut.model_validate(interview).model_dump(),
    }


@router.put("/{interview_id}")
def update_interview(
    interview_id: int,
    request: InterviewUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    interview = _get_authorized_interview(db, interview_id, current_user)
    if interview.status in ("COMPLETED", "CANCELLED"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot update an interview with status {interview.status}",
        )

    update_data = request.model_dump(exclude_unset=True)
    if not update_data:
        raise HTTPException(
            status_code=422,
            detail="No update fields provided",
        )

    for key, value in update_data.items():
        setattr(interview, key, value)

    db.commit()
    db.refresh(interview)

    return {
        "success": True,
        "message": "Interview updated successfully",
        "data": InterviewOut.model_validate(interview).model_dump(),
    }


@router.patch("/{interview_id}/cancel")
def cancel_interview(
    interview_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    interview = _get_authorized_interview(db, interview_id, current_user)
    if interview.status == "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot cancel a completed interview",
        )

    interview.status = "CANCELLED"
    interview.invitation_token_hash = None

    db.commit()
    db.refresh(interview)

    return {
        "success": True,
        "message": "Interview cancelled successfully",
        "data": InterviewOut.model_validate(interview).model_dump(),
    }


@router.post("/{interview_id}/invitation")
def generate_interview_invitation(
    interview_id: int,
    request: InvitationGenerateRequest = InvitationGenerateRequest(),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    interview = (
        db.query(Interview)
        .options(
            joinedload(Interview.candidate),
            joinedload(Interview.job),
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

    if interview.status in ("COMPLETED", "CANCELLED"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot generate invitation for a {interview.status} interview",
        )

    raw_token, expires_at = _issue_invitation(
        interview,
        request.expires_in_hours,
    )

    db.commit()
    db.refresh(interview)

    email_sent, email_error = _send_interview_invitation_email(
        interview,
        raw_token,
    )

    invitation_data = {
        "interview_id": interview.id,
        "invitation_token": raw_token,
        "invitation_url": (
            f"{settings.FRONTEND_BASE_URL.rstrip('/')}/interview/{raw_token}"
        ),
        "expires_at": expires_at,
        "status": interview.status,
        "email_sent": email_sent,
    }

    if not email_sent:
        invitation_data["email_error"] = email_error

    return {
        "success": True,
        "message": "Invitation link generated successfully",
        "data": invitation_data,
    }

@router.patch("/{interview_id}/evaluate")
def evaluate_interview(
    interview_id: int,
    request: InterviewEvaluateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    interview = _get_authorized_interview(db, interview_id, current_user)
    responses_by_idx = {resp.question_index: resp for resp in interview.responses}

    for eval_item in request.response_evaluations:
        resp = responses_by_idx.get(eval_item.question_index)
        if not resp:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Response for question_index {eval_item.question_index} not found",
            )
        if eval_item.score is not None:
            resp.score = eval_item.score
        if eval_item.evaluation_notes is not None:
            resp.evaluation_notes = eval_item.evaluation_notes

    if request.overall_score is not None:
        interview.overall_score = request.overall_score
    else:
        scored = [r.score for r in interview.responses if r.score is not None]
        if scored:
            interview.overall_score = round(sum(scored) / len(scored), 2)

    if request.summary is not None:
        interview.summary = request.summary

    db.commit()
    db.refresh(interview)

    return {
        "success": True,
        "message": "Interview evaluation saved successfully",
        "data": InterviewDetailOut.model_validate(interview).model_dump(),
    }
