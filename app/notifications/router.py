from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.audit.service import record_audit_log
from app.auth.dependencies import get_all_admins
from app.core.permissions import (
    get_active_company_or_404,
    resolve_company_scope,
    verify_company_resource_access,
)
from app.database.connection import get_db
from app.models import Interview, Notification, Subscription, User
from app.notifications.service import create_notification
from app.schemas.notification import (
    NotificationCreate,
    NotificationResponse,
    NotificationType,
    ReminderGenerateRequest,
)


router = APIRouter(
    prefix="/notifications",
    tags=["Notifications & Reminders"],
)


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _get_authorized_notification(
    db: Session, notification_id: int, current_user: User
) -> Notification:
    notification = (
        db.query(Notification).filter(Notification.id == notification_id).first()
    )
    if not notification:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found",
        )
    if notification.company_id is None:
        if current_user.role != "MASTER_ADMIN" and notification.user_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this notification",
            )
    else:
        verify_company_resource_access(current_user, notification.company_id)
        if (
            current_user.role != "MASTER_ADMIN"
            and notification.user_id is not None
            and notification.user_id != current_user.id
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this notification",
            )
    return notification


@router.post("/", status_code=status.HTTP_201_CREATED)
def create_notification_endpoint(
    request: NotificationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=request.company_id,
        require_for_write=False,
    )
    if scoped_company_id is not None:
        get_active_company_or_404(db, scoped_company_id)

    recipient_email = request.recipient_email
    if request.user_id is not None:
        target_user = db.query(User).filter(User.id == request.user_id).first()
        if not target_user:
            raise HTTPException(status_code=404, detail="Target user not found")
        if scoped_company_id is not None and target_user.company_id != scoped_company_id:
            raise HTTPException(
                status_code=403,
                detail="Target user does not belong to this company",
            )
        if recipient_email is None:
            recipient_email = target_user.email

    notification = create_notification(
        db,
        company_id=scoped_company_id,
        user_id=request.user_id,
        notification_type=request.notification_type,
        channel=request.channel,
        title=request.title,
        message=request.message,
        related_entity_type=request.related_entity_type,
        related_entity_id=request.related_entity_id,
        is_reminder=request.is_reminder,
        remind_at=request.remind_at,
        created_by=current_user.id,
        recipient_email=recipient_email,
    )
    db.flush()

    record_audit_log(
        db,
        action="NOTIFICATION_CREATED",
        entity_type="NOTIFICATION",
        entity_id=notification.id,
        company_id=scoped_company_id,
        actor=current_user,
        description=f"Created {notification.notification_type} notification #{notification.id}",
    )
    db.commit()
    db.refresh(notification)

    return {
        "success": True,
        "message": "Notification created successfully",
        "data": NotificationResponse.model_validate(notification).model_dump(),
    }


@router.get("/")
def list_notifications(
    company_id: int | None = None,
    unread_only: bool = False,
    is_reminder: bool | None = None,
    notification_type: NotificationType | None = None,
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
    query = db.query(Notification)
    if scoped_company_id is not None:
        query = query.filter(Notification.company_id == scoped_company_id)
    if current_user.role != "MASTER_ADMIN":
        query = query.filter(
            Notification.user_id.is_(None)
            | (Notification.user_id == current_user.id)
        )

    unread_count = query.filter(Notification.is_read.is_(False)).count()

    if unread_only:
        query = query.filter(Notification.is_read.is_(False))
    if is_reminder is not None:
        query = query.filter(Notification.is_reminder.is_(is_reminder))
    if notification_type is not None:
        query = query.filter(Notification.notification_type == notification_type)

    items = (
        query.order_by(Notification.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )

    return {
        "success": True,
        "message": "Notifications retrieved successfully",
        "data": {
            "unread_count": unread_count,
            "items": [
                NotificationResponse.model_validate(item).model_dump()
                for item in items
            ],
        },
    }


@router.patch("/read-all")
def mark_all_notifications_read(
    company_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=company_id,
        require_for_write=False,
    )
    query = db.query(Notification).filter(Notification.is_read.is_(False))
    if scoped_company_id is not None:
        query = query.filter(Notification.company_id == scoped_company_id)
    if current_user.role != "MASTER_ADMIN":
        query = query.filter(
            Notification.user_id.is_(None)
            | (Notification.user_id == current_user.id)
        )

    now = _utcnow_naive()
    items = query.all()
    for item in items:
        item.is_read = True
        item.read_at = now
    db.commit()

    return {
        "success": True,
        "message": "All notifications marked as read",
        "data": {"updated_count": len(items)},
    }


@router.patch("/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    notification = _get_authorized_notification(db, notification_id, current_user)
    if not notification.is_read:
        notification.is_read = True
        notification.read_at = _utcnow_naive()
        db.commit()
        db.refresh(notification)

    return {
        "success": True,
        "message": "Notification marked as read",
        "data": NotificationResponse.model_validate(notification).model_dump(),
    }


@router.patch("/{notification_id}/dismiss")
def dismiss_notification(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    notification = _get_authorized_notification(db, notification_id, current_user)
    notification.status = "DISMISSED"
    if not notification.is_read:
        notification.is_read = True
        notification.read_at = _utcnow_naive()
    db.commit()
    db.refresh(notification)

    return {
        "success": True,
        "message": "Notification dismissed successfully",
        "data": NotificationResponse.model_validate(notification).model_dump(),
    }


@router.post("/reminders/generate")
def generate_reminders(
    request: ReminderGenerateRequest = ReminderGenerateRequest(),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=request.company_id,
        require_for_write=False,
    )

    now = _utcnow_naive()
    interview_cutoff = now + timedelta(hours=request.hours_ahead)
    sub_cutoff = now + timedelta(days=request.subscription_days_ahead)

    interviews_q = (
        db.query(Interview)
        .options(joinedload(Interview.candidate), joinedload(Interview.job))
        .filter(
            Interview.status.in_(["SCHEDULED", "INVITED"]),
            Interview.scheduled_at >= now,
            Interview.scheduled_at <= interview_cutoff,
        )
    )
    subs_q = (
        db.query(Subscription)
        .options(joinedload(Subscription.plan))
        .filter(
            Subscription.status == "ACTIVE",
            Subscription.ends_at.isnot(None),
            Subscription.ends_at >= now,
            Subscription.ends_at <= sub_cutoff,
        )
    )

    if scoped_company_id is not None:
        interviews_q = interviews_q.filter(Interview.company_id == scoped_company_id)
        subs_q = subs_q.filter(Subscription.company_id == scoped_company_id)

    created_items: list[Notification] = []

    for interview in interviews_q.all():
        exists = (
            db.query(Notification)
            .filter(
                Notification.is_reminder.is_(True),
                Notification.related_entity_type == "INTERVIEW",
                Notification.related_entity_id == interview.id,
                Notification.status != "DISMISSED",
            )
            .first()
        )
        if exists:
            continue
        candidate_name = interview.candidate.full_name if interview.candidate else f"Candidate #{interview.candidate_id}"
        job_title = interview.job.title if interview.job else f"Job #{interview.job_id}"
        notif = create_notification(
            db,
            company_id=interview.company_id,
            notification_type="INTERVIEW_REMINDER",
            title=f"Upcoming Interview: {candidate_name}",
            message=(
                f"Interview #{interview.id} for {candidate_name} ({job_title}) "
                f"is scheduled at {interview.scheduled_at:%Y-%m-%d %H:%M UTC}."
            ),
            related_entity_type="INTERVIEW",
            related_entity_id=interview.id,
            is_reminder=True,
            remind_at=interview.scheduled_at,
            created_by=current_user.id,
        )
        created_items.append(notif)

    for sub in subs_q.all():
        exists = (
            db.query(Notification)
            .filter(
                Notification.is_reminder.is_(True),
                Notification.related_entity_type == "SUBSCRIPTION",
                Notification.related_entity_id == sub.id,
                Notification.status != "DISMISSED",
            )
            .first()
        )
        if exists:
            continue
        plan_name = sub.plan.name if sub.plan else f"Plan #{sub.plan_id}"
        notif = create_notification(
            db,
            company_id=sub.company_id,
            notification_type="SUBSCRIPTION_EXPIRY",
            title=f"Subscription Expiring Soon ({plan_name})",
            message=(
                f"Subscription #{sub.id} ({plan_name}) expires on "
                f"{sub.ends_at:%Y-%m-%d %H:%M UTC}."
            ),
            related_entity_type="SUBSCRIPTION",
            related_entity_id=sub.id,
            is_reminder=True,
            remind_at=sub.ends_at,
            created_by=current_user.id,
        )
        created_items.append(notif)

    db.flush()
    if created_items:
        record_audit_log(
            db,
            action="REMINDERS_GENERATED",
            entity_type="NOTIFICATION",
            company_id=scoped_company_id,
            actor=current_user,
            description=f"Generated {len(created_items)} reminder notifications",
        )
    db.commit()
    for item in created_items:
        db.refresh(item)

    return {
        "success": True,
        "message": f"Generated {len(created_items)} reminder(s)",
        "data": {
            "generated_count": len(created_items),
            "reminders": [
                NotificationResponse.model_validate(item).model_dump()
                for item in created_items
            ],
        },
    }


@router.get("/reminders/due")
def list_due_reminders(
    company_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_all_admins),
):
    scoped_company_id = resolve_company_scope(
        current_user,
        requested_company_id=company_id,
        require_for_write=False,
    )
    query = db.query(Notification).filter(
        Notification.is_reminder.is_(True),
        Notification.status != "DISMISSED",
    )
    if scoped_company_id is not None:
        query = query.filter(Notification.company_id == scoped_company_id)
    if current_user.role != "MASTER_ADMIN":
        query = query.filter(
            Notification.user_id.is_(None)
            | (Notification.user_id == current_user.id)
        )

    reminders = query.order_by(Notification.remind_at.asc(), Notification.id.desc()).all()
    return {
        "success": True,
        "message": "Due reminders retrieved successfully",
        "data": [
            NotificationResponse.model_validate(item).model_dump()
            for item in reminders
        ],
    }
