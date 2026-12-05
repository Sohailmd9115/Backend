from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_all_admins
from app.core.permissions import (
    get_active_company_or_404,
    resolve_company_scope,
    verify_company_resource_access,
)
from app.database.connection import get_db
from app.models import Job, User
from app.schemas.job import (
    JobCreate,
    JobResponse,
    JobStatus,
    JobStatusUpdate,
    JobUpdate,
)

router = APIRouter(prefix="/jobs", tags=["Jobs"])


def _get_authorized_job(db: Session, job_id: int, current_user: User) -> Job:
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found",
        )
    verify_company_resource_access(current_user, job.company_id)
    return job


@router.post("/", status_code=status.HTTP_201_CREATED)
def create_job(
    request: JobCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    company_id = resolve_company_scope(
        current_user,
        requested_company_id=request.company_id,
        require_for_write=True,
    )
    get_active_company_or_404(db, company_id)

    job_data = request.model_dump(exclude={"company_id"})
    job = Job(
        **job_data,
        company_id=company_id,
        created_by=current_user.id,
    )

    db.add(job)
    db.commit()
    db.refresh(job)

    return {
        "success": True,
        "message": "Job created successfully",
        "data": JobResponse.model_validate(job).model_dump(),
    }


@router.get("/")
def list_jobs(
    company_id: int | None = None,
    job_status: JobStatus | None = Query(default=None, alias="status"),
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

    query = db.query(Job)
    if scoped_company_id is not None:
        query = query.filter(Job.company_id == scoped_company_id)
    if job_status is not None:
        query = query.filter(Job.status == job_status)
    if search:
        term = f"%{search.strip()}%"
        query = query.filter(
            Job.title.ilike(term)
            | Job.department.ilike(term)
            | Job.location.ilike(term)
        )

    jobs = query.order_by(Job.id.desc()).offset(skip).limit(limit).all()

    return {
        "success": True,
        "message": "Jobs retrieved successfully",
        "data": [JobResponse.model_validate(job).model_dump() for job in jobs],
    }


@router.get("/{job_id}")
def get_job(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    job = _get_authorized_job(db, job_id, current_user)

    return {
        "success": True,
        "message": "Job retrieved successfully",
        "data": JobResponse.model_validate(job).model_dump(),
    }


@router.put("/{job_id}")
def update_job(
    job_id: int,
    request: JobUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    job = _get_authorized_job(db, job_id, current_user)

    update_data = request.model_dump(exclude_unset=True)
    if not update_data:
        raise HTTPException(
            status_code=422,
            detail="No update fields provided",
        )

    for key, value in update_data.items():
        setattr(job, key, value)

    db.commit()
    db.refresh(job)

    return {
        "success": True,
        "message": "Job updated successfully",
        "data": JobResponse.model_validate(job).model_dump(),
    }


@router.patch("/{job_id}/status")
def update_job_status(
    job_id: int,
    request: JobStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    job = _get_authorized_job(db, job_id, current_user)
    job.status = request.status

    db.commit()
    db.refresh(job)

    return {
        "success": True,
        "message": "Job status updated successfully",
        "data": JobResponse.model_validate(job).model_dump(),
    }


@router.delete("/{job_id}")
def delete_job(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    job = _get_authorized_job(db, job_id, current_user)

    db.delete(job)
    db.commit()

    return {
        "success": True,
        "message": "Job deleted successfully",
    }
