from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_all_admins, get_master_admin
from app.audit.service import record_audit_log
from app.billing.credits_service import (
    apply_credit_change,
    get_or_create_credit_account,
)
from app.core.permissions import (
    get_active_company_or_404,
    resolve_company_scope,
    verify_company_resource_access,
)
from app.database.connection import get_db
from app.models import (
    CreditAccount,
    CreditTransaction,
    Invoice,
    Payment,
    Plan,
    Subscription,
    User,
)
from app.notifications.service import create_notification
from app.schemas.billing import (
    CreditAccountResponse,
    CreditAdjustRequest,
    CreditConsumeRequest,
    CreditTransactionResponse,
    CreditTransactionType,
    InvoiceResponse,
    PaymentCreate,
    PaymentResponse,
    PaymentVerifyRequest,
)


router = APIRouter(
    prefix="/billing",
    tags=["Billing & Payments"],
)


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# CREATE PAYMENT RECORD
@router.post(
    "/payments",
    status_code=status.HTTP_201_CREATED,
)
def create_payment(
    request: PaymentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    subscription = db.query(Subscription).filter(
        Subscription.id == request.subscription_id
    ).first()

    if not subscription:
        raise HTTPException(
            status_code=404,
            detail="Subscription not found",
        )

    verify_company_resource_access(
        current_user,
        subscription.company_id,
    )

    if subscription.status != "PENDING_PAYMENT":
        raise HTTPException(
            status_code=409,
            detail="Subscription is not awaiting payment",
        )

    existing_payment = db.query(Payment).filter(
        Payment.subscription_id == subscription.id,
        Payment.status == "PENDING",
    ).first()

    if existing_payment:
        raise HTTPException(
            status_code=409,
            detail="A pending payment already exists for this subscription",
        )

    plan = db.query(Plan).filter(
        Plan.id == subscription.plan_id
    ).first()

    if not plan:
        raise HTTPException(
            status_code=404,
            detail="Subscription plan not found",
        )

    payment = Payment(
        company_id=subscription.company_id,
        subscription_id=subscription.id,
        amount=plan.price,
        currency="INR",
        payment_method=request.payment_method,
        gateway="MANUAL",
        status="PENDING",
        created_by=current_user.id,
    )

    try:
        db.add(payment)
        db.flush()
        record_audit_log(
            db,
            action="PAYMENT_CREATED",
            entity_type="PAYMENT",
            entity_id=payment.id,
            company_id=payment.company_id,
            actor=current_user,
            description=f"Created payment #{payment.id} for subscription #{subscription.id}",
            metadata={"amount": float(payment.amount), "currency": payment.currency},
        )
        db.commit()
        db.refresh(payment)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to create payment record",
        )

    return {
        "success": True,
        "message": "Pending payment record created. Verify the payment to activate the subscription.",
        "data": PaymentResponse.model_validate(
            payment
        ).model_dump(),
    }


# VERIFY PAYMENT & ACTIVATE SUBSCRIPTION
@router.post("/payments/{payment_id}/verify")
def verify_payment_and_activate(
    payment_id: int,
    request: PaymentVerifyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    payment = db.query(Payment).filter(Payment.id == payment_id).first()
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")

    verify_company_resource_access(current_user, payment.company_id)

    if payment.status == "SUCCESS":
        raise HTTPException(
            status_code=409,
            detail="Payment is already verified as successful",
        )

    subscription = (
        db.query(Subscription)
        .filter(Subscription.id == payment.subscription_id)
        .first()
    )
    if not subscription:
        raise HTTPException(status_code=404, detail="Subscription not found")

    plan = db.query(Plan).filter(Plan.id == subscription.plan_id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Subscription plan not found")

    now = _utcnow_naive()
    if request.gateway:
        payment.gateway = request.gateway
    if request.payment_method:
        payment.payment_method = request.payment_method

    if request.status == "FAILED":
        payment.status = "FAILED"
        payment.failure_reason = request.failure_reason or "Payment verification failed"
        record_audit_log(
            db,
            action="PAYMENT_FAILED",
            entity_type="PAYMENT",
            entity_id=payment.id,
            company_id=payment.company_id,
            actor=current_user,
            description=f"Payment #{payment.id} marked FAILED",
            metadata={"reason": payment.failure_reason},
        )
        create_notification(
            db,
            company_id=payment.company_id,
            notification_type="PAYMENT_UPDATE",
            title="Payment Verification Failed",
            message=f"Payment #{payment.id} failed: {payment.failure_reason}",
            related_entity_type="PAYMENT",
            related_entity_id=payment.id,
            created_by=current_user.id,
        )
        db.commit()
        db.refresh(payment)
        return {
            "success": True,
            "message": "Payment marked as failed",
            "data": {
                "payment": PaymentResponse.model_validate(payment).model_dump(),
                "subscription_status": subscription.status,
            },
        }

    # Check uniqueness of gateway IDs if provided
    if request.gateway_order_id:
        dup_order = (
            db.query(Payment)
            .filter(
                Payment.gateway_order_id == request.gateway_order_id,
                Payment.id != payment.id,
            )
            .first()
        )
        if dup_order:
            raise HTTPException(status_code=409, detail="Duplicate gateway_order_id")
        payment.gateway_order_id = request.gateway_order_id
    elif not payment.gateway_order_id:
        payment.gateway_order_id = f"ORD-{now:%Y%m%d}-{uuid4().hex[:8].upper()}"

    if request.gateway_payment_id:
        dup_pay = (
            db.query(Payment)
            .filter(
                Payment.gateway_payment_id == request.gateway_payment_id,
                Payment.id != payment.id,
            )
            .first()
        )
        if dup_pay:
            raise HTTPException(status_code=409, detail="Duplicate gateway_payment_id")
        payment.gateway_payment_id = request.gateway_payment_id
    elif not payment.gateway_payment_id:
        payment.gateway_payment_id = f"PAY-{now:%Y%m%d}-{uuid4().hex[:8].upper()}"

    payment.status = "SUCCESS"
    payment.failure_reason = None
    payment.paid_at = now

    # Activate subscription
    cycle_days = 365 if plan.billing_interval == "YEARLY" else 30
    subscription.status = "ACTIVE"
    subscription.starts_at = now
    subscription.ends_at = now + timedelta(days=cycle_days)

    # Grant cycle credits
    if plan.credits_per_cycle > 0:
        credit_account, _ = apply_credit_change(
            db,
            company_id=payment.company_id,
            delta=plan.credits_per_cycle,
            transaction_type="SUBSCRIPTION_CREDIT",
            description=f"Credits allocated for {plan.name} subscription #{subscription.id}",
            reference_type="PAYMENT",
            reference_id=payment.id,
            created_by=current_user.id,
        )
    else:
        credit_account = get_or_create_credit_account(db, payment.company_id)

    invoice = (
        db.query(Invoice).filter(Invoice.payment_id == payment.id).first()
    )
    if request.auto_generate_invoice and not invoice:
        invoice = Invoice(
            invoice_number=f"INV-{now:%Y%m%d}-{uuid4().hex[:8].upper()}",
            payment_id=payment.id,
            company_id=payment.company_id,
            amount=payment.amount,
            currency=payment.currency,
        )
        db.add(invoice)
        db.flush()

    record_audit_log(
        db,
        action="PAYMENT_VERIFIED_SUBSCRIPTION_ACTIVATED",
        entity_type="SUBSCRIPTION",
        entity_id=subscription.id,
        company_id=payment.company_id,
        actor=current_user,
        description=(
            f"Verified payment #{payment.id}, activated subscription #{subscription.id}, "
            f"and credited {plan.credits_per_cycle} credits"
        ),
        metadata={
            "payment_id": payment.id,
            "plan_code": plan.code,
            "credits_added": plan.credits_per_cycle,
            "invoice_number": invoice.invoice_number if invoice else None,
        },
    )
    create_notification(
        db,
        company_id=payment.company_id,
        notification_type="PAYMENT_UPDATE",
        title="Subscription Activated",
        message=(
            f"Payment #{payment.id} succeeded. Your {plan.name} subscription is now ACTIVE "
            f"with {plan.credits_per_cycle} credits allocated."
        ),
        related_entity_type="SUBSCRIPTION",
        related_entity_id=subscription.id,
        created_by=current_user.id,
    )

    db.commit()
    db.refresh(payment)
    db.refresh(subscription)
    db.refresh(credit_account)
    if invoice:
        db.refresh(invoice)

    return {
        "success": True,
        "message": "Payment verified and subscription activated successfully",
        "data": {
            "payment": PaymentResponse.model_validate(payment).model_dump(),
            "subscription": {
                "id": subscription.id,
                "company_id": subscription.company_id,
                "plan_id": subscription.plan_id,
                "status": subscription.status,
                "starts_at": subscription.starts_at,
                "ends_at": subscription.ends_at,
            },
            "credit_account": CreditAccountResponse.model_validate(
                credit_account
            ).model_dump(),
            "invoice": (
                InvoiceResponse.model_validate(invoice).model_dump()
                if invoice
                else None
            ),
        },
    }


# COMPANY BILLING HISTORY
@router.get("/payments")
def get_payment_history(
    company_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    query = db.query(Payment)

    if current_user.role == "MASTER_ADMIN":
        if company_id is not None:
            query = query.filter(
                Payment.company_id == company_id
            )
    else:
        if current_user.company_id is None:
            raise HTTPException(
                status_code=403,
                detail="User has no company assigned",
            )

        if (
            company_id is not None
            and company_id != current_user.company_id
        ):
            raise HTTPException(
                status_code=403,
                detail="You cannot access another company's billing history",
            )

        query = query.filter(
            Payment.company_id == current_user.company_id
        )

    payments = query.order_by(
        Payment.created_at.desc()
    ).all()

    return {
        "success": True,
        "message": "Billing history retrieved successfully",
        "data": [
            PaymentResponse.model_validate(
                payment
            ).model_dump()
            for payment in payments
        ],
    }


# GET PAYMENT DETAILS
@router.get("/payments/{payment_id}")
def get_payment(
    payment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    payment = db.query(Payment).filter(
        Payment.id == payment_id
    ).first()

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="Payment not found",
        )

    verify_company_resource_access(
        current_user,
        payment.company_id,
    )

    return {
        "success": True,
        "message": "Payment details retrieved successfully",
        "data": PaymentResponse.model_validate(
            payment
        ).model_dump(),
    }


# GENERATE INVOICE
@router.post("/invoices/{payment_id}/generate")
def generate_invoice(
    payment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    payment = db.query(Payment).filter(
        Payment.id == payment_id
    ).first()

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="Payment not found",
        )

    verify_company_resource_access(
        current_user,
        payment.company_id,
    )

    if payment.status != "SUCCESS":
        raise HTTPException(
            status_code=409,
            detail="Invoice can only be generated for successful payments",
        )

    existing_invoice = db.query(Invoice).filter(
        Invoice.payment_id == payment.id
    ).first()

    if existing_invoice:
        return {
            "success": True,
            "message": "Invoice already exists",
            "data": InvoiceResponse.model_validate(
                existing_invoice
            ).model_dump(),
        }

    invoice = Invoice(
        invoice_number=f"INV-{_utcnow_naive():%Y%m%d}-{uuid4().hex[:8].upper()}",
        payment_id=payment.id,
        company_id=payment.company_id,
        amount=payment.amount,
        currency=payment.currency,
    )

    try:
        db.add(invoice)
        db.commit()
        db.refresh(invoice)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to generate invoice",
        )

    return {
        "success": True,
        "message": "Invoice generated successfully",
        "data": InvoiceResponse.model_validate(
            invoice
        ).model_dump(),
    }


# GET INVOICE DETAILS
@router.get("/invoices/{invoice_id}")
def get_invoice(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    invoice = db.query(Invoice).filter(
        Invoice.id == invoice_id
    ).first()

    if not invoice:
        raise HTTPException(
            status_code=404,
            detail="Invoice not found",
        )

    verify_company_resource_access(
        current_user,
        invoice.company_id,
    )

    return {
        "success": True,
        "message": "Invoice retrieved successfully",
        "data": InvoiceResponse.model_validate(
            invoice
        ).model_dump(),
    }


# COMPANY INVOICE HISTORY
@router.get("/invoices")
def get_invoice_history(
    company_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    query = db.query(Invoice)

    if current_user.role == "MASTER_ADMIN":
        if company_id is not None:
            query = query.filter(
                Invoice.company_id == company_id
            )
    else:
        if current_user.company_id is None:
            raise HTTPException(
                status_code=403,
                detail="User has no company assigned",
            )

        if (
            company_id is not None
            and company_id != current_user.company_id
        ):
            raise HTTPException(
                status_code=403,
                detail="You cannot access another company's invoices",
            )

        query = query.filter(
            Invoice.company_id == current_user.company_id
        )

    invoices = query.order_by(
        Invoice.issued_at.desc()
    ).all()

    return {
        "success": True,
        "message": "Invoice history retrieved successfully",
        "data": [
            InvoiceResponse.model_validate(
                invoice
            ).model_dump()
            for invoice in invoices
        ],
    }


# -------------------------
# CREDIT BALANCE & USAGE
# -------------------------


@router.get("/credits/balance")
def get_credit_balance(
    company_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=company_id,
        require_for_write=True,
    )
    get_active_company_or_404(db, scoped_company_id)

    account = get_or_create_credit_account(db, scoped_company_id)
    db.commit()
    db.refresh(account)

    return {
        "success": True,
        "message": "Credit balance retrieved successfully",
        "data": CreditAccountResponse.model_validate(account).model_dump(),
    }


@router.get("/credits/accounts")
def list_credit_accounts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_master_admin),
):
    accounts = db.query(CreditAccount).order_by(CreditAccount.id.asc()).all()
    return {
        "success": True,
        "message": "All company credit accounts retrieved successfully",
        "data": [
            CreditAccountResponse.model_validate(acc).model_dump()
            for acc in accounts
        ],
    }


@router.get("/credits/transactions")
def list_credit_transactions(
    company_id: int | None = None,
    transaction_type: CreditTransactionType | None = None,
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
    query = db.query(CreditTransaction)
    if scoped_company_id is not None:
        query = query.filter(CreditTransaction.company_id == scoped_company_id)
    if transaction_type is not None:
        query = query.filter(CreditTransaction.transaction_type == transaction_type)

    txs = (
        query.order_by(CreditTransaction.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return {
        "success": True,
        "message": "Credit transactions retrieved successfully",
        "data": [
            CreditTransactionResponse.model_validate(tx).model_dump()
            for tx in txs
        ],
    }


@router.post("/credits/consume")
def consume_credits(
    request: CreditConsumeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=request.company_id,
        require_for_write=True,
    )
    get_active_company_or_404(db, scoped_company_id)

    account, tx = apply_credit_change(
        db,
        company_id=scoped_company_id,
        delta=-request.amount,
        transaction_type="DEDUCTION",
        description=request.description,
        reference_type=request.reference_type,
        reference_id=request.reference_id,
        created_by=current_user.id,
    )

    if account.balance <= 5:
        create_notification(
            db,
            company_id=scoped_company_id,
            notification_type="CREDIT_LOW",
            title="Low Credit Balance Warning",
            message=f"Your company credit balance is low ({account.balance} credits remaining).",
            related_entity_type="CREDIT_ACCOUNT",
            related_entity_id=account.id,
            created_by=current_user.id,
        )

    record_audit_log(
        db,
        action="CREDITS_CONSUMED",
        entity_type="CREDIT_ACCOUNT",
        entity_id=account.id,
        company_id=scoped_company_id,
        actor=current_user,
        description=request.description,
        metadata={"amount": request.amount, "balance_after": account.balance},
    )
    db.commit()
    db.refresh(account)
    db.refresh(tx)

    return {
        "success": True,
        "message": "Credits deducted successfully",
        "data": {
            "account": CreditAccountResponse.model_validate(account).model_dump(),
            "transaction": CreditTransactionResponse.model_validate(tx).model_dump(),
        },
    }


@router.post("/credits/adjust")
def adjust_credits(
    request: CreditAdjustRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_master_admin),
):
    get_active_company_or_404(db, request.company_id)

    account, tx = apply_credit_change(
        db,
        company_id=request.company_id,
        delta=request.amount,
        transaction_type=request.transaction_type,
        description=request.description,
        reference_type=request.reference_type,
        reference_id=request.reference_id,
        created_by=current_user.id,
    )

    record_audit_log(
        db,
        action=f"CREDITS_{request.transaction_type}",
        entity_type="CREDIT_ACCOUNT",
        entity_id=account.id,
        company_id=request.company_id,
        actor=current_user,
        description=request.description,
        metadata={"delta": request.amount, "balance_after": account.balance},
    )
    create_notification(
        db,
        company_id=request.company_id,
        notification_type="PAYMENT_UPDATE",
        title="Credit Balance Updated",
        message=f"Credit adjustment ({request.amount:+d}) applied. New balance: {account.balance}.",
        related_entity_type="CREDIT_ACCOUNT",
        related_entity_id=account.id,
        created_by=current_user.id,
    )
    db.commit()
    db.refresh(account)
    db.refresh(tx)

    return {
        "success": True,
        "message": "Credit balance adjusted successfully",
        "data": {
            "account": CreditAccountResponse.model_validate(account).model_dump(),
            "transaction": CreditTransactionResponse.model_validate(tx).model_dump(),
        },
    }
