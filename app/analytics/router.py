from collections import Counter
import csv
from datetime import datetime
import io
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.audit.service import record_audit_log
from app.auth.dependencies import get_all_admins, require_roles
from app.core.permissions import resolve_company_scope
from app.database.connection import get_db
from app.models import (
    AIEvaluation,
    Candidate,
    CreditAccount,
    CreditTransaction,
    Interview,
    Invoice,
    Job,
    Payment,
    Subscription,
    User,
)


router = APIRouter(
    prefix="/analytics",
    tags=["Analytics & Reports"],
)


def _recruitment_report_data(
    db: Session,
    scoped_company_id: int | None,
    job_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> dict:
    jobs_q = db.query(Job)
    cands_q = db.query(Candidate)
    ints_q = db.query(Interview)
    ai_q = db.query(AIEvaluation)

    if scoped_company_id is not None:
        jobs_q = jobs_q.filter(Job.company_id == scoped_company_id)
        cands_q = cands_q.filter(Candidate.company_id == scoped_company_id)
        ints_q = ints_q.filter(Interview.company_id == scoped_company_id)
        ai_q = ai_q.filter(AIEvaluation.company_id == scoped_company_id)

    if job_id is not None:
        jobs_q = jobs_q.filter(Job.id == job_id)
        cands_q = cands_q.filter(Candidate.job_id == job_id)
        ints_q = ints_q.filter(Interview.job_id == job_id)
        ai_q = ai_q.filter(AIEvaluation.job_id == job_id)

    if date_from is not None:
        cands_q = cands_q.filter(Candidate.created_at >= date_from)
        ints_q = ints_q.filter(Interview.created_at >= date_from)
        ai_q = ai_q.filter(AIEvaluation.created_at >= date_from)

    if date_to is not None:
        cands_q = cands_q.filter(Candidate.created_at <= date_to)
        ints_q = ints_q.filter(Interview.created_at <= date_to)
        ai_q = ai_q.filter(AIEvaluation.created_at <= date_to)

    jobs = jobs_q.all()
    candidates = cands_q.all()
    interviews = ints_q.all()
    ai_evals = ai_q.all()

    total_candidates = len(candidates)
    stage_counts = dict(Counter(c.recruitment_status for c in candidates))
    decision_counts = dict(Counter(c.final_decision for c in candidates))

    completed_count = stage_counts.get("COMPLETED", 0) + stage_counts.get("SHORTLISTED", 0) + stage_counts.get("HIRED", 0)
    shortlisted_or_hired = stage_counts.get("SHORTLISTED", 0) + stage_counts.get("HIRED", 0)
    hired_count = stage_counts.get("HIRED", 0)

    interview_scores = [i.overall_score for i in interviews if i.overall_score is not None]
    ai_scores = [e.overall_score for e in ai_evals if e.overall_score is not None]

    job_breakdown = []
    for job in jobs:
        job_cands = [c for c in candidates if c.job_id == job.id]
        job_ints = [i for i in interviews if i.job_id == job.id]
        job_scores = [i.overall_score for i in job_ints if i.overall_score is not None]
        job_breakdown.append(
            {
                "job_id": job.id,
                "title": job.title,
                "status": job.status,
                "candidate_count": len(job_cands),
                "interview_count": len(job_ints),
                "completed_interviews": sum(1 for i in job_ints if i.status == "COMPLETED"),
                "average_score": (
                    round(sum(job_scores) / len(job_scores), 2)
                    if job_scores
                    else None
                ),
            }
        )

    return {
        "jobs": {
            "total": len(jobs),
            "open": sum(1 for j in jobs if j.status == "OPEN"),
            "closed": sum(1 for j in jobs if j.status == "CLOSED"),
        },
        "funnel": {
            "total_candidates": total_candidates,
            "by_stage": stage_counts,
            "by_decision": decision_counts,
            "completion_rate_pct": (
                round((completed_count / total_candidates) * 100, 2)
                if total_candidates
                else 0.0
            ),
            "shortlist_rate_pct": (
                round((shortlisted_or_hired / total_candidates) * 100, 2)
                if total_candidates
                else 0.0
            ),
            "hire_rate_pct": (
                round((hired_count / total_candidates) * 100, 2)
                if total_candidates
                else 0.0
            ),
        },
        "interviews": {
            "total": len(interviews),
            "by_status": dict(Counter(i.status for i in interviews)),
            "average_score": (
                round(sum(interview_scores) / len(interview_scores), 2)
                if interview_scores
                else None
            ),
        },
        "ai_evaluations": {
            "total": len(ai_evals),
            "by_recommendation": dict(Counter(e.recommendation for e in ai_evals)),
            "average_score": (
                round(sum(ai_scores) / len(ai_scores), 2)
                if ai_scores
                else None
            ),
        },
        "job_breakdown": job_breakdown,
    }


def _billing_report_data(
    db: Session,
    scoped_company_id: int | None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> dict:
    pay_q = db.query(Payment)
    sub_q = db.query(Subscription)
    inv_q = db.query(Invoice)
    acc_q = db.query(CreditAccount)
    tx_q = db.query(CreditTransaction)

    if scoped_company_id is not None:
        pay_q = pay_q.filter(Payment.company_id == scoped_company_id)
        sub_q = sub_q.filter(Subscription.company_id == scoped_company_id)
        inv_q = inv_q.filter(Invoice.company_id == scoped_company_id)
        acc_q = acc_q.filter(CreditAccount.company_id == scoped_company_id)
        tx_q = tx_q.filter(CreditTransaction.company_id == scoped_company_id)

    if date_from is not None:
        pay_q = pay_q.filter(Payment.created_at >= date_from)
        inv_q = inv_q.filter(Invoice.issued_at >= date_from)
        tx_q = tx_q.filter(CreditTransaction.created_at >= date_from)

    if date_to is not None:
        pay_q = pay_q.filter(Payment.created_at <= date_to)
        inv_q = inv_q.filter(Invoice.issued_at <= date_to)
        tx_q = tx_q.filter(CreditTransaction.created_at <= date_to)

    payments = pay_q.all()
    subs = sub_q.all()
    invoices = inv_q.all()
    accounts = acc_q.all()
    txs = tx_q.all()

    total_revenue = sum(float(p.amount) for p in payments if p.status == "SUCCESS")
    pending_amount = sum(float(p.amount) for p in payments if p.status == "PENDING")
    credits_issued = sum(t.amount for t in txs if t.amount > 0)
    credits_consumed = abs(sum(t.amount for t in txs if t.amount < 0))

    return {
        "payments": {
            "total_count": len(payments),
            "by_status": dict(Counter(p.status for p in payments)),
            "total_revenue": round(total_revenue, 2),
            "pending_amount": round(pending_amount, 2),
        },
        "subscriptions": {
            "total": len(subs),
            "by_status": dict(Counter(s.status for s in subs)),
        },
        "invoices": {
            "total": len(invoices),
            "total_invoiced_amount": round(sum(float(i.amount) for i in invoices), 2),
        },
        "credits": {
            "total_balance": sum(a.balance for a in accounts),
            "total_issued": credits_issued,
            "total_consumed": credits_consumed,
            "transaction_count": len(txs),
        },
    }


@router.get("/recruitment")
def get_recruitment_analytics(
    company_id: int | None = None,
    job_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=company_id,
        require_for_write=False,
    )
    return {
        "success": True,
        "message": "Recruitment analytics retrieved successfully",
        "data": _recruitment_report_data(
            db, scoped_company_id, job_id=job_id, date_from=date_from, date_to=date_to
        ),
    }


@router.get("/billing")
def get_billing_analytics(
    company_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("MASTER_ADMIN", "SUPER_ADMIN")),
):
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=company_id,
        require_for_write=False,
    )
    return {
        "success": True,
        "message": "Billing analytics retrieved successfully",
        "data": _billing_report_data(
            db, scoped_company_id, date_from=date_from, date_to=date_to
        ),
    }


@router.get("/ai-usage")
def get_ai_usage_analytics(
    company_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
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
        query = query.filter(AIEvaluation.company_id == scoped_company_id)
    if date_from is not None:
        query = query.filter(AIEvaluation.created_at >= date_from)
    if date_to is not None:
        query = query.filter(AIEvaluation.created_at <= date_to)

    evals = query.all()
    scores = [e.overall_score for e in evals]

    return {
        "success": True,
        "message": "AI usage analytics retrieved successfully",
        "data": {
            "total_evaluations": len(evals),
            "by_type": dict(Counter(e.evaluation_type for e in evals)),
            "by_provider": dict(Counter(e.provider for e in evals)),
            "by_recommendation": dict(Counter(e.recommendation for e in evals)),
            "average_score": (
                round(sum(scores) / len(scores), 2) if scores else None
            ),
            "total_credits_used": sum(e.credits_used for e in evals),
        },
    }


@router.get("/reports/summary")
def get_executive_summary_report(
    company_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=company_id,
        require_for_write=False,
    )
    recruitment = _recruitment_report_data(
        db, scoped_company_id, date_from=date_from, date_to=date_to
    )
    billing = _billing_report_data(
        db, scoped_company_id, date_from=date_from, date_to=date_to
    )

    return {
        "success": True,
        "message": "Executive summary report generated successfully",
        "data": {
            "company_id": scoped_company_id,
            "recruitment": recruitment,
            "billing": billing,
        },
    }


@router.get("/reports/export")
def export_report(
    report_type: Literal["recruitment", "ai_evaluations", "billing", "credits"] = "recruitment",
    export_format: Literal["csv", "json"] = Query(default="csv", alias="format"),
    company_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=company_id,
        require_for_write=False,
    )

    rows: list[dict] = []
    if report_type == "recruitment":
        q = db.query(Candidate)
        if scoped_company_id is not None:
            q = q.filter(Candidate.company_id == scoped_company_id)
        for c in q.order_by(Candidate.id.desc()).all():
            rows.append(
                {
                    "candidate_id": c.id,
                    "company_id": c.company_id,
                    "job_id": c.job_id,
                    "full_name": c.full_name,
                    "email": c.email,
                    "recruitment_status": c.recruitment_status,
                    "final_decision": c.final_decision,
                    "experience_years": c.experience_years,
                    "created_at": c.created_at.isoformat() if c.created_at else None,
                }
            )
    elif report_type == "ai_evaluations":
        q = db.query(AIEvaluation)
        if scoped_company_id is not None:
            q = q.filter(AIEvaluation.company_id == scoped_company_id)
        for e in q.order_by(AIEvaluation.id.desc()).all():
            rows.append(
                {
                    "evaluation_id": e.id,
                    "company_id": e.company_id,
                    "job_id": e.job_id,
                    "candidate_id": e.candidate_id,
                    "interview_id": e.interview_id,
                    "evaluation_type": e.evaluation_type,
                    "provider": e.provider,
                    "overall_score": e.overall_score,
                    "recommendation": e.recommendation,
                    "credits_used": e.credits_used,
                    "created_at": e.created_at.isoformat() if e.created_at else None,
                }
            )
    elif report_type == "billing":
        q = db.query(Payment)
        if scoped_company_id is not None:
            q = q.filter(Payment.company_id == scoped_company_id)
        for p in q.order_by(Payment.id.desc()).all():
            rows.append(
                {
                    "payment_id": p.id,
                    "company_id": p.company_id,
                    "subscription_id": p.subscription_id,
                    "amount": float(p.amount),
                    "currency": p.currency,
                    "gateway": p.gateway,
                    "status": p.status,
                    "paid_at": p.paid_at.isoformat() if p.paid_at else None,
                    "created_at": p.created_at.isoformat() if p.created_at else None,
                }
            )
    elif report_type == "credits":
        q = db.query(CreditTransaction)
        if scoped_company_id is not None:
            q = q.filter(CreditTransaction.company_id == scoped_company_id)
        for tx in q.order_by(CreditTransaction.id.desc()).all():
            rows.append(
                {
                    "transaction_id": tx.id,
                    "company_id": tx.company_id,
                    "transaction_type": tx.transaction_type,
                    "amount": tx.amount,
                    "balance_after": tx.balance_after,
                    "description": tx.description,
                    "reference_type": tx.reference_type,
                    "reference_id": tx.reference_id,
                    "created_at": tx.created_at.isoformat() if tx.created_at else None,
                }
            )

    record_audit_log(
        db,
        action="REPORT_EXPORTED",
        entity_type="REPORT",
        company_id=scoped_company_id,
        actor=current_user,
        description=f"Exported {report_type} report as {export_format}",
        metadata={"report_type": report_type, "format": export_format, "row_count": len(rows)},
    )
    db.commit()

    if export_format == "json":
        return {
            "success": True,
            "message": f"{report_type} report exported successfully",
            "data": {
                "report_type": report_type,
                "count": len(rows),
                "rows": rows,
            },
        }

    buf = io.StringIO()
    if rows:
        writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    else:
        buf.write("message\nNo records found\n")

    buf.seek(0)
    filename = f"hireiq_{report_type}_report.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
