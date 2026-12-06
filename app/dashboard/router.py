from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.auth.dependencies import (
    get_admin,
    get_all_admins,
    get_master_admin,
    get_super_admin,
)
from app.core.permissions import resolve_company_scope
from app.database.connection import get_db
from app.models import (
    AIEvaluation,
    Candidate,
    Company,
    CreditAccount,
    CreditTransaction,
    Interview,
    Invoice,
    Job,
    Notification,
    Payment,
    Subscription,
    User,
)


router = APIRouter(
    prefix="/dashboard",
    tags=["Dashboard"],
)


def _company_recruitment_metrics(db: Session, company_id: int | None) -> dict:
    jobs_q = db.query(Job)
    candidates_q = db.query(Candidate)
    interviews_q = db.query(Interview)

    if company_id is not None:
        jobs_q = jobs_q.filter(Job.company_id == company_id)
        candidates_q = candidates_q.filter(Candidate.company_id == company_id)
        interviews_q = interviews_q.filter(Interview.company_id == company_id)

    total_jobs = jobs_q.count()
    open_jobs = jobs_q.filter(Job.status == "OPEN").count()

    total_candidates = candidates_q.count()
    candidate_status_counts = {
        row_status: count
        for row_status, count in (
            candidates_q.with_entities(
                Candidate.recruitment_status, func.count(Candidate.id)
            )
            .group_by(Candidate.recruitment_status)
            .all()
        )
    }
    decision_counts = {
        decision: count
        for decision, count in (
            candidates_q.with_entities(
                Candidate.final_decision, func.count(Candidate.id)
            )
            .group_by(Candidate.final_decision)
            .all()
        )
    }

    total_interviews = interviews_q.count()
    completed_interviews = interviews_q.filter(
        Interview.status == "COMPLETED"
    ).count()
    scheduled_interviews = interviews_q.filter(
        Interview.status == "SCHEDULED"
    ).count()
    average_score = interviews_q.with_entities(
        func.avg(Interview.overall_score)
    ).scalar()

    return {
        "jobs": {
            "total": total_jobs,
            "open": open_jobs,
        },
        "candidates": {
            "total": total_candidates,
            "status_counts": candidate_status_counts,
            "decision_counts": decision_counts,
        },
        "interviews": {
            "total": total_interviews,
            "completed": completed_interviews,
            "scheduled": scheduled_interviews,
            "average_score": (
                round(float(average_score), 2)
                if average_score is not None
                else None
            ),
        },
    }


@router.get("/overview")
def get_dashboard_overview(
    company_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    """
    Get dashboard statistics for the logged-in administrator.
    Company admins see their own company's data.
    Master admins can see all companies or select one company.
    """
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=company_id,
        require_for_write=False,
    )

    return {
        "success": True,
        "message": "Dashboard overview retrieved successfully",
        "data": _company_recruitment_metrics(db, scoped_company_id),
    }


@router.get("/master-admin")
def get_master_admin_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_master_admin),
):
    """Platform-wide KPIs and recent activity for MASTER_ADMIN."""
    total_companies = db.query(Company).count()
    active_companies = db.query(Company).filter(Company.status == "ACTIVE").count()

    user_role_counts = {
        role: count
        for role, count in (
            db.query(User.role, func.count(User.id))
            .group_by(User.role)
            .all()
        )
    }
    total_users = sum(user_role_counts.values())
    active_users = db.query(User).filter(User.status == "ACTIVE").count()

    subscription_status_counts = {
        sub_status: count
        for sub_status, count in (
            db.query(Subscription.status, func.count(Subscription.id))
            .group_by(Subscription.status)
            .all()
        )
    }

    total_revenue = (
        db.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.status == "SUCCESS")
        .scalar()
    )
    successful_payments = db.query(Payment).filter(Payment.status == "SUCCESS").count()
    pending_payments = db.query(Payment).filter(Payment.status == "PENDING").count()
    failed_payments = db.query(Payment).filter(Payment.status == "FAILED").count()
    total_invoices = db.query(Invoice).count()

    total_credit_balance = (
        db.query(func.coalesce(func.sum(CreditAccount.balance), 0)).scalar()
    )
    total_credits_issued = (
        db.query(func.coalesce(func.sum(CreditTransaction.amount), 0))
        .filter(CreditTransaction.amount > 0)
        .scalar()
    )
    total_credits_consumed = abs(
        int(
            db.query(func.coalesce(func.sum(CreditTransaction.amount), 0))
            .filter(CreditTransaction.amount < 0)
            .scalar()
            or 0
        )
    )

    ai_evaluations_count = db.query(AIEvaluation).count()
    recruitment = _company_recruitment_metrics(db, None)
    recruitment["ai_evaluations_count"] = ai_evaluations_count

    recent_companies = (
        db.query(Company).order_by(Company.id.desc()).limit(5).all()
    )
    recent_payments = (
        db.query(Payment).order_by(Payment.id.desc()).limit(5).all()
    )

    return {
        "success": True,
        "message": "Master Admin dashboard retrieved successfully",
        "data": {
            "companies": {
                "total": total_companies,
                "active": active_companies,
                "inactive": total_companies - active_companies,
            },
            "users": {
                "total": total_users,
                "active": active_users,
                "by_role": user_role_counts,
            },
            "subscriptions": {
                "total": sum(subscription_status_counts.values()),
                "active": subscription_status_counts.get("ACTIVE", 0),
                "pending_payment": subscription_status_counts.get("PENDING_PAYMENT", 0),
                "cancelled": subscription_status_counts.get("CANCELLED", 0),
                "by_status": subscription_status_counts,
            },
            "billing": {
                "total_revenue": float(total_revenue or 0),
                "successful_payments": successful_payments,
                "pending_payments": pending_payments,
                "failed_payments": failed_payments,
                "total_invoices": total_invoices,
            },
            "credits": {
                "total_balance": int(total_credit_balance or 0),
                "total_issued": int(total_credits_issued or 0),
                "total_consumed": total_credits_consumed,
            },
            "recruitment": recruitment,
            "recent_companies": [
                {
                    "id": c.id,
                    "company_name": c.company_name,
                    "email": c.email,
                    "status": c.status,
                    "created_at": c.created_at,
                }
                for c in recent_companies
            ],
            "recent_payments": [
                {
                    "id": p.id,
                    "company_id": p.company_id,
                    "subscription_id": p.subscription_id,
                    "amount": float(p.amount),
                    "currency": p.currency,
                    "status": p.status,
                    "paid_at": p.paid_at,
                    "created_at": p.created_at,
                }
                for p in recent_payments
            ],
        },
    }


@router.get("/super-admin")
def get_super_admin_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_super_admin),
):
    """Company-level executive dashboard for SUPER_ADMIN."""
    if current_user.company_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Super Admin has no company assigned",
        )

    company_id = current_user.company_id
    company = db.query(Company).filter(Company.id == company_id).first()
    if not company:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Company not found",
        )

    latest_sub = (
        db.query(Subscription)
        .options(joinedload(Subscription.plan))
        .filter(Subscription.company_id == company_id)
        .order_by(Subscription.id.desc())
        .first()
    )

    credit_account = (
        db.query(CreditAccount)
        .filter(CreditAccount.company_id == company_id)
        .first()
    )
    credits_issued = (
        db.query(func.coalesce(func.sum(CreditTransaction.amount), 0))
        .filter(
            CreditTransaction.company_id == company_id,
            CreditTransaction.amount > 0,
        )
        .scalar()
    )
    credits_consumed = abs(
        int(
            db.query(func.coalesce(func.sum(CreditTransaction.amount), 0))
            .filter(
                CreditTransaction.company_id == company_id,
                CreditTransaction.amount < 0,
            )
            .scalar()
            or 0
        )
    )

    team_users = db.query(User).filter(User.company_id == company_id).all()
    active_team_users = [u for u in team_users if u.status == "ACTIVE"]
    admin_count = sum(1 for u in team_users if u.role == "ADMIN")
    super_admin_count = sum(1 for u in team_users if u.role == "SUPER_ADMIN")

    total_paid = (
        db.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.company_id == company_id, Payment.status == "SUCCESS")
        .scalar()
    )
    pending_payments = (
        db.query(Payment)
        .filter(Payment.company_id == company_id, Payment.status == "PENDING")
        .count()
    )
    invoice_count = (
        db.query(Invoice).filter(Invoice.company_id == company_id).count()
    )

    ai_evaluations_count = (
        db.query(AIEvaluation)
        .filter(AIEvaluation.company_id == company_id)
        .count()
    )
    unread_notifications = (
        db.query(Notification)
        .filter(
            Notification.company_id == company_id,
            Notification.is_read.is_(False),
        )
        .count()
    )
    pending_reminders = (
        db.query(Notification)
        .filter(
            Notification.company_id == company_id,
            Notification.is_reminder.is_(True),
            Notification.status != "DISMISSED",
        )
        .count()
    )

    recruitment = _company_recruitment_metrics(db, company_id)
    recruitment["ai_evaluations_count"] = ai_evaluations_count

    return {
        "success": True,
        "message": "Super Admin dashboard retrieved successfully",
        "data": {
            "company": {
                "id": company.id,
                "company_name": company.company_name,
                "status": company.status,
            },
            "subscription": (
                {
                    "id": latest_sub.id,
                    "status": latest_sub.status,
                    "plan_id": latest_sub.plan_id,
                    "plan_name": latest_sub.plan.name if latest_sub.plan else None,
                    "plan_code": latest_sub.plan.code if latest_sub.plan else None,
                    "credits_per_cycle": (
                        latest_sub.plan.credits_per_cycle if latest_sub.plan else 0
                    ),
                    "max_users": latest_sub.plan.max_users if latest_sub.plan else None,
                    "max_jobs": latest_sub.plan.max_jobs if latest_sub.plan else None,
                    "starts_at": latest_sub.starts_at,
                    "ends_at": latest_sub.ends_at,
                }
                if latest_sub
                else None
            ),
            "credits": {
                "balance": credit_account.balance if credit_account else 0,
                "total_issued": int(credits_issued or 0),
                "total_consumed": credits_consumed,
            },
            "team": {
                "total_users": len(team_users),
                "active_users": len(active_team_users),
                "admin_count": admin_count,
                "super_admin_count": super_admin_count,
            },
            "billing": {
                "total_paid": float(total_paid or 0),
                "pending_payments": pending_payments,
                "invoice_count": invoice_count,
            },
            "recruitment": recruitment,
            "notifications": {
                "unread_count": unread_notifications,
                "pending_reminders": pending_reminders,
            },
        },
    }


@router.get("/admin")
def get_admin_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_admin),
):
    """Operational recruitment dashboard for company ADMIN."""
    if current_user.company_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin has no company assigned",
        )

    company_id = current_user.company_id
    recruitment = _company_recruitment_metrics(db, company_id)

    closed_jobs = (
        db.query(Job)
        .filter(Job.company_id == company_id, Job.status == "CLOSED")
        .count()
    )
    my_jobs = (
        db.query(Job)
        .filter(Job.company_id == company_id, Job.created_by == current_user.id)
        .count()
    )

    invited_interviews = (
        db.query(Interview)
        .filter(Interview.company_id == company_id, Interview.status == "INVITED")
        .count()
    )
    in_progress_interviews = (
        db.query(Interview)
        .filter(Interview.company_id == company_id, Interview.status == "IN_PROGRESS")
        .count()
    )
    pending_evaluation_interviews = (
        db.query(Interview)
        .filter(
            Interview.company_id == company_id,
            Interview.status == "COMPLETED",
            Interview.overall_score.is_(None),
        )
        .count()
    )

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    upcoming_interviews = (
        db.query(Interview)
        .filter(
            Interview.company_id == company_id,
            Interview.status.in_(["SCHEDULED", "INVITED"]),
            Interview.scheduled_at >= now,
        )
        .order_by(Interview.scheduled_at.asc())
        .limit(5)
        .all()
    )

    ai_eval_q = db.query(AIEvaluation).filter(AIEvaluation.company_id == company_id)
    ai_evaluations_count = ai_eval_q.count()
    ai_avg_score = ai_eval_q.with_entities(func.avg(AIEvaluation.overall_score)).scalar()

    unread_notifications = (
        db.query(Notification)
        .filter(
            Notification.company_id == company_id,
            Notification.is_read.is_(False),
            (Notification.user_id.is_(None) | (Notification.user_id == current_user.id)),
        )
        .count()
    )
    pending_reminders = (
        db.query(Notification)
        .filter(
            Notification.company_id == company_id,
            Notification.is_reminder.is_(True),
            Notification.status != "DISMISSED",
            (Notification.user_id.is_(None) | (Notification.user_id == current_user.id)),
        )
        .count()
    )

    return {
        "success": True,
        "message": "Admin dashboard retrieved successfully",
        "data": {
            "company_id": company_id,
            "jobs": {
                **recruitment["jobs"],
                "closed": closed_jobs,
                "created_by_me": my_jobs,
            },
            "candidates": recruitment["candidates"],
            "interviews": {
                **recruitment["interviews"],
                "invited": invited_interviews,
                "in_progress": in_progress_interviews,
                "pending_evaluation": pending_evaluation_interviews,
                "upcoming": [
                    {
                        "id": i.id,
                        "candidate_id": i.candidate_id,
                        "job_id": i.job_id,
                        "interview_type": i.interview_type,
                        "status": i.status,
                        "scheduled_at": i.scheduled_at,
                    }
                    for i in upcoming_interviews
                ],
            },
            "ai_evaluations": {
                "total": ai_evaluations_count,
                "average_score": (
                    round(float(ai_avg_score), 2) if ai_avg_score is not None else None
                ),
            },
            "notifications": {
                "unread_count": unread_notifications,
                "pending_reminders": pending_reminders,
            },
        },
    }
