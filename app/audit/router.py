from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.auth.dependencies import get_all_admins
from app.core.permissions import get_active_company_or_404, resolve_company_scope
from app.database.connection import get_db
from app.models import AIEvaluation, AuditLog, Candidate, Interview, Payment, User
from app.schemas.audit import AuditLogCreate, AuditLogResponse


router = APIRouter(
    prefix="/audit",
    tags=["Audit Logs & Activity Feed"],
)


@router.get("/logs")
def list_audit_logs(
    company_id: int | None = None,
    action: str | None = None,
    entity_type: str | None = None,
    actor_user_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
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
    query = db.query(AuditLog)
    if scoped_company_id is not None:
        query = query.filter(AuditLog.company_id == scoped_company_id)
    if action:
        query = query.filter(AuditLog.action == action)
    if entity_type:
        query = query.filter(AuditLog.entity_type == entity_type)
    if actor_user_id is not None:
        query = query.filter(AuditLog.actor_user_id == actor_user_id)
    if date_from is not None:
        query = query.filter(AuditLog.created_at >= date_from)
    if date_to is not None:
        query = query.filter(AuditLog.created_at <= date_to)

    total = query.count()
    logs = (
        query.order_by(AuditLog.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )

    return {
        "success": True,
        "message": "Audit logs retrieved successfully",
        "data": {
            "total": total,
            "items": [
                AuditLogResponse.model_validate(item).model_dump()
                for item in logs
            ],
        },
    }


@router.post("/logs", status_code=status.HTTP_201_CREATED)
def create_audit_log_entry(
    payload: AuditLogCreate,
    http_request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=payload.company_id,
        require_for_write=False,
    )
    if scoped_company_id is not None:
        get_active_company_or_404(db, scoped_company_id)

    client_ip = http_request.client.host if http_request.client else None
    entry = record_audit_log(
        db,
        action=payload.action,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        company_id=scoped_company_id,
        actor=current_user,
        description=payload.description,
        metadata=payload.metadata_json,
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(entry)

    return {
        "success": True,
        "message": "Audit log recorded successfully",
        "data": AuditLogResponse.model_validate(entry).model_dump(),
    }


@router.get("/activity-feed")
def get_activity_feed(
    company_id: int | None = None,
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=company_id,
        require_for_write=False,
    )

    events: list[dict] = []

    audit_q = db.query(AuditLog)
    cand_q = db.query(Candidate)
    int_q = db.query(Interview)
    pay_q = db.query(Payment)
    ai_q = db.query(AIEvaluation)

    if scoped_company_id is not None:
        audit_q = audit_q.filter(AuditLog.company_id == scoped_company_id)
        cand_q = cand_q.filter(Candidate.company_id == scoped_company_id)
        int_q = int_q.filter(Interview.company_id == scoped_company_id)
        pay_q = pay_q.filter(Payment.company_id == scoped_company_id)
        ai_q = ai_q.filter(AIEvaluation.company_id == scoped_company_id)

    for log in audit_q.order_by(AuditLog.id.desc()).limit(limit).all():
        events.append(
            {
                "source": "AUDIT_LOG",
                "event_type": log.action,
                "entity_type": log.entity_type,
                "entity_id": log.entity_id,
                "company_id": log.company_id,
                "actor_email": log.actor_email,
                "description": log.description,
                "timestamp": log.created_at,
            }
        )

    for cand in cand_q.order_by(Candidate.id.desc()).limit(10).all():
        events.append(
            {
                "source": "CANDIDATE",
                "event_type": f"CANDIDATE_{cand.recruitment_status}",
                "entity_type": "CANDIDATE",
                "entity_id": cand.id,
                "company_id": cand.company_id,
                "actor_email": None,
                "description": f"Candidate {cand.full_name} ({cand.recruitment_status}, decision={cand.final_decision})",
                "timestamp": cand.updated_at or cand.created_at,
            }
        )

    for interview in int_q.order_by(Interview.id.desc()).limit(10).all():
        events.append(
            {
                "source": "INTERVIEW",
                "event_type": f"INTERVIEW_{interview.status}",
                "entity_type": "INTERVIEW",
                "entity_id": interview.id,
                "company_id": interview.company_id,
                "actor_email": None,
                "description": f"Interview #{interview.id} ({interview.interview_type}) status: {interview.status}",
                "timestamp": interview.completed_at or interview.updated_at or interview.created_at,
            }
        )

    for pay in pay_q.order_by(Payment.id.desc()).limit(10).all():
        events.append(
            {
                "source": "PAYMENT",
                "event_type": f"PAYMENT_{pay.status}",
                "entity_type": "PAYMENT",
                "entity_id": pay.id,
                "company_id": pay.company_id,
                "actor_email": None,
                "description": f"Payment #{pay.id} ({pay.amount} {pay.currency}) status: {pay.status}",
                "timestamp": pay.paid_at or pay.updated_at or pay.created_at,
            }
        )

    for ev in ai_q.order_by(AIEvaluation.id.desc()).limit(10).all():
        events.append(
            {
                "source": "AI_EVALUATION",
                "event_type": ev.evaluation_type,
                "entity_type": "AI_EVALUATION",
                "entity_id": ev.id,
                "company_id": ev.company_id,
                "actor_email": None,
                "description": f"AI {ev.evaluation_type} #{ev.id}: {ev.overall_score}/100 ({ev.recommendation})",
                "timestamp": ev.created_at,
            }
        )

    events.sort(
        key=lambda item: item["timestamp"] or datetime.min,
        reverse=True,
    )

    return {
        "success": True,
        "message": "Activity feed retrieved successfully",
        "data": events[:limit],
    }
