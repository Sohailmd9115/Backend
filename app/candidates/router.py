from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.auth.dependencies import get_all_admins
from app.candidates.bulk_parser import (
    _clean_cell,
    parse_candidate_upload,
    parse_experience_years,
    parse_skills,
)
from app.core.permissions import (
    get_active_company_or_404,
    resolve_company_scope,
    verify_company_resource_access,
)
from app.database.connection import get_db
from app.models import Candidate, Job, User
from app.schemas.candidate import (
    CandidateCreate,
    CandidateDecisionUpdate,
    CandidateResponse,
    CandidateStatusUpdate,
    CandidateUpdate,
    FinalDecision,
    RecruitmentStatus,
)

router = APIRouter(prefix="/candidates", tags=["Candidates"])

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB

DECISION_TO_STATUS_MAP = {
    "SELECTED": "SHORTLISTED",
    "REJECTED": "REJECTED",
    "HOLD": "ON_HOLD",
}


def _get_authorized_job_for_candidates(
    db: Session, job_id: int, current_user: User
) -> Job:
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found",
        )
    verify_company_resource_access(current_user, job.company_id)
    get_active_company_or_404(db, job.company_id)
    if job.status == "CLOSED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot add candidates to a closed job",
        )
    return job


def _get_authorized_candidate(
    db: Session, candidate_id: int, current_user: User
) -> Candidate:
    candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Candidate not found",
        )
    verify_company_resource_access(current_user, candidate.company_id)
    return candidate


@router.post("/", status_code=status.HTTP_201_CREATED)
def create_candidate(
    request: CandidateCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    job = _get_authorized_job_for_candidates(db, request.job_id, current_user)

    existing = (
        db.query(Candidate)
        .filter(Candidate.job_id == job.id, Candidate.email == request.email)
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Candidate with this email already exists for this job",
        )

    candidate = Candidate(
        company_id=job.company_id,
        job_id=job.id,
        created_by=current_user.id,
        full_name=request.full_name,
        email=request.email,
        phone=request.phone,
        resume_url=request.resume_url,
        experience_years=request.experience_years,
        skills=request.skills,
        notes=request.notes,
        source="MANUAL",
        recruitment_status="APPLIED",
        final_decision="PENDING",
    )

    db.add(candidate)
    db.commit()
    db.refresh(candidate)

    return {
        "success": True,
        "message": "Candidate created successfully",
        "data": CandidateResponse.model_validate(candidate).model_dump(),
    }


@router.post("/bulk-upload")
async def bulk_upload_candidates(
    job_id: int = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    job = _get_authorized_job_for_candidates(db, job_id, current_user)

    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Uploaded file exceeds 10 MB limit",
        )

    parsed_rows = parse_candidate_upload(file.filename, content)
    if not parsed_rows:
        raise HTTPException(
            status_code=422,
            detail="No candidate rows found in uploaded file",
        )

    existing_emails = {
        email
        for (email,) in db.query(Candidate.email)
        .filter(Candidate.job_id == job.id)
        .all()
    }

    created_candidates: list[Candidate] = []
    errors: list[dict] = []

    for row_number, raw_row in parsed_rows:
        raw_email = _clean_cell(raw_row.get("email"))
        try:
            experience_years = parse_experience_years(raw_row.get("experience_years"))
            validated = CandidateCreate(
                job_id=job.id,
                full_name=_clean_cell(raw_row.get("full_name")) or "",
                email=raw_email or "",
                phone=_clean_cell(raw_row.get("phone")),
                resume_url=_clean_cell(raw_row.get("resume_url")),
                experience_years=experience_years,
                skills=parse_skills(raw_row.get("skills")),
                notes=_clean_cell(raw_row.get("notes")),
            )
        except (ValidationError, ValueError) as exc:
            errors.append(
                {
                    "row_number": row_number,
                    "email": raw_email,
                    "error": str(exc),
                }
            )
            continue

        if validated.email in existing_emails:
            errors.append(
                {
                    "row_number": row_number,
                    "email": validated.email,
                    "error": "Duplicate email for this job",
                }
            )
            continue

        existing_emails.add(validated.email)
        candidate = Candidate(
            company_id=job.company_id,
            job_id=job.id,
            created_by=current_user.id,
            full_name=validated.full_name,
            email=validated.email,
            phone=validated.phone,
            resume_url=validated.resume_url,
            experience_years=validated.experience_years,
            skills=validated.skills,
            notes=validated.notes,
            source="BULK_UPLOAD",
            recruitment_status="APPLIED",
            final_decision="PENDING",
        )
        db.add(candidate)
        created_candidates.append(candidate)

    if created_candidates:
        db.commit()
        for candidate in created_candidates:
            db.refresh(candidate)

    return {
        "success": True,
        "message": f"Processed {len(parsed_rows)} rows: {len(created_candidates)} created, {len(errors)} failed",
        "data": {
            "total_rows": len(parsed_rows),
            "created_count": len(created_candidates),
            "failed_count": len(errors),
            "created_candidates": [
                CandidateResponse.model_validate(c).model_dump()
                for c in created_candidates
            ],
            "errors": errors,
        },
    }


@router.get("/")
def list_candidates(
    company_id: int | None = None,
    job_id: int | None = None,
    recruitment_status: RecruitmentStatus | None = None,
    final_decision: FinalDecision | None = None,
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

    query = db.query(Candidate)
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
        query = query.filter(
            Candidate.full_name.ilike(term) | Candidate.email.ilike(term)
        )

    candidates = query.order_by(Candidate.id.desc()).offset(skip).limit(limit).all()

    return {
        "success": True,
        "message": "Candidates retrieved successfully",
        "data": [
            CandidateResponse.model_validate(candidate).model_dump()
            for candidate in candidates
        ],
    }


@router.get("/{candidate_id}")
def get_candidate(
    candidate_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    candidate = _get_authorized_candidate(db, candidate_id, current_user)

    return {
        "success": True,
        "message": "Candidate retrieved successfully",
        "data": CandidateResponse.model_validate(candidate).model_dump(),
    }


@router.put("/{candidate_id}")
def update_candidate(
    candidate_id: int,
    request: CandidateUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    candidate = _get_authorized_candidate(db, candidate_id, current_user)

    update_data = request.model_dump(exclude_unset=True)
    if not update_data:
        raise HTTPException(
            status_code=422,
            detail="No update fields provided",
        )

    if "email" in update_data and update_data["email"]:
        existing = (
            db.query(Candidate)
            .filter(
                Candidate.job_id == candidate.job_id,
                Candidate.email == update_data["email"],
                Candidate.id != candidate.id,
            )
            .first()
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Candidate with this email already exists for this job",
            )

    for key, value in update_data.items():
        setattr(candidate, key, value)

    db.commit()
    db.refresh(candidate)

    return {
        "success": True,
        "message": "Candidate updated successfully",
        "data": CandidateResponse.model_validate(candidate).model_dump(),
    }


@router.patch("/{candidate_id}/status")
def update_candidate_status(
    candidate_id: int,
    request: CandidateStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    candidate = _get_authorized_candidate(db, candidate_id, current_user)
    candidate.recruitment_status = request.recruitment_status

    db.commit()
    db.refresh(candidate)

    return {
        "success": True,
        "message": "Candidate recruitment status updated successfully",
        "data": CandidateResponse.model_validate(candidate).model_dump(),
    }


@router.patch("/{candidate_id}/decision")
def update_candidate_decision(
    candidate_id: int,
    request: CandidateDecisionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    candidate = _get_authorized_candidate(db, candidate_id, current_user)

    candidate.final_decision = request.final_decision
    if request.decision_notes is not None:
        candidate.decision_notes = request.decision_notes
    candidate.decided_by = current_user.id
    candidate.decided_at = datetime.now(timezone.utc).replace(tzinfo=None)

    if request.recruitment_status is not None:
        candidate.recruitment_status = request.recruitment_status
    elif request.final_decision in DECISION_TO_STATUS_MAP:
        candidate.recruitment_status = DECISION_TO_STATUS_MAP[request.final_decision]

    db.commit()
    db.refresh(candidate)

    return {
        "success": True,
        "message": "Candidate final decision updated successfully",
        "data": CandidateResponse.model_validate(candidate).model_dump(),
    }


@router.delete("/{candidate_id}")
def delete_candidate(
    candidate_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    candidate = _get_authorized_candidate(db, candidate_id, current_user)

    db.delete(candidate)
    db.commit()

    return {
        "success": True,
        "message": "Candidate deleted successfully",
    }
