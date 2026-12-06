
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_all_admins, get_master_admin
from app.core.permissions import (
    get_active_company_or_404,
    resolve_company_scope,
    verify_company_resource_access,
)
from app.database.connection import get_db
from app.models import Company, Plan, Subscription, User
from app.schemas.subscription import (
    PlanCreate,
    PlanUpdate,
    PlanResponse,
    SubscriptionCreate,
    SubscriptionResponse,
)

router = APIRouter(
    prefix="/subscriptions",
    tags=["Plans & Subscriptions"],
)


# -------------------------
# PLAN MANAGEMENT
# -------------------------

@router.post(
    "/plans",
    status_code=status.HTTP_201_CREATED,
)
def create_plan(
    request: PlanCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_master_admin),
):
    existing_plan = db.query(Plan).filter(
        Plan.code == request.code
    ).first()

    if existing_plan:
        raise HTTPException(
            status_code=409,
            detail="A plan with this code already exists",
        )

    plan = Plan(**request.model_dump())

    db.add(plan)
    db.commit()
    db.refresh(plan)

    return {
        "success": True,
        "message": "Subscription plan created successfully",
        "data": PlanResponse.model_validate(plan).model_dump(),
    }


@router.get("/plans")
def list_plans(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    plans = db.query(Plan).order_by(Plan.id.asc()).all()

    return {
        "success": True,
        "message": "Subscription plans retrieved successfully",
        "data": [
            PlanResponse.model_validate(plan).model_dump()
            for plan in plans
        ],
    }


@router.get("/plans/{plan_id}")
def get_plan(
    plan_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    plan = db.query(Plan).filter(Plan.id == plan_id).first()

    if not plan:
        raise HTTPException(
            status_code=404,
            detail="Subscription plan not found",
        )

    return {
        "success": True,
        "message": "Subscription plan retrieved successfully",
        "data": PlanResponse.model_validate(plan).model_dump(),
    }


@router.patch("/plans/{plan_id}")
def update_plan(
    plan_id: int,
    request: PlanUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_master_admin),
):
    plan = db.query(Plan).filter(Plan.id == plan_id).first()

    if not plan:
        raise HTTPException(
            status_code=404,
            detail="Subscription plan not found",
        )

    update_data = request.model_dump(exclude_unset=True)

    if not update_data:
        raise HTTPException(
            status_code=422,
            detail="No update fields provided",
        )

    for key, value in update_data.items():
        setattr(plan, key, value)

    db.commit()
    db.refresh(plan)

    return {
        "success": True,
        "message": "Subscription plan updated successfully",
        "data": PlanResponse.model_validate(plan).model_dump(),
    }


# -------------------------
# COMPANY SUBSCRIPTIONS
# -------------------------

@router.post(
    "/",
    status_code=status.HTTP_201_CREATED,
)
def create_subscription(
    request: SubscriptionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    company_id = resolve_company_scope(
        current_user,
        requested_company_id=request.company_id,
        require_for_write=True,
    )

    get_active_company_or_404(db, company_id)

    plan = db.query(Plan).filter(
        Plan.id == request.plan_id,
        Plan.is_active.is_(True),
    ).first()

    if not plan:
        raise HTTPException(
            status_code=404,
            detail="Active subscription plan not found",
        )

    existing_subscription = db.query(Subscription).filter(
        Subscription.company_id == company_id,
        Subscription.status.in_(["ACTIVE", "PENDING_PAYMENT"]),
    ).first()

    if existing_subscription:
        raise HTTPException(
            status_code=409,
            detail="Company already has an active or pending subscription",
        )

    subscription = Subscription(
        company_id=company_id,
        plan_id=plan.id,
        status="PENDING_PAYMENT",
        created_by=current_user.id,
    )

    db.add(subscription)
    db.commit()
    db.refresh(subscription)

    return {
        "success": True,
        "message": "Subscription created and awaiting payment",
        "data": SubscriptionResponse.model_validate(
            subscription
        ).model_dump(),
    }


@router.get("/")
def list_subscriptions(
    company_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=company_id,
        require_for_write=False,
    )

    query = db.query(Subscription)

    if scoped_company_id is not None:
        query = query.filter(
            Subscription.company_id == scoped_company_id
        )

    subscriptions = query.order_by(
        Subscription.id.desc()
    ).all()

    return {
        "success": True,
        "message": "Subscriptions retrieved successfully",
        "data": [
            SubscriptionResponse.model_validate(item).model_dump()
            for item in subscriptions
        ],
    }


@router.get("/{subscription_id}")
def get_subscription(
    subscription_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    subscription = db.query(Subscription).filter(
        Subscription.id == subscription_id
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

    return {
        "success": True,
        "message": "Subscription retrieved successfully",
        "data": SubscriptionResponse.model_validate(
            subscription
        ).model_dump(),
    }


@router.patch("/{subscription_id}/cancel")
def cancel_subscription(
    subscription_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    subscription = db.query(Subscription).filter(
        Subscription.id == subscription_id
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

    if subscription.status == "CANCELLED":
        raise HTTPException(
            status_code=409,
            detail="Subscription is already cancelled",
        )

    subscription.status = "CANCELLED"
    subscription.auto_renew = False
    subscription.cancelled_at = datetime.utcnow()

    db.commit()
    db.refresh(subscription)

    return {
        "success": True,
        "message": "Subscription cancelled successfully",
        "data": SubscriptionResponse.model_validate(
            subscription
        ).model_dump(),
    }
