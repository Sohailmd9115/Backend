from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


NotificationChannel = Literal["IN_APP", "EMAIL", "BOTH"]
NotificationType = Literal[
    "INTERVIEW_REMINDER",
    "SUBSCRIPTION_EXPIRY",
    "PAYMENT_UPDATE",
    "AI_EVALUATION_READY",
    "CREDIT_LOW",
    "SYSTEM",
]


def _to_naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


class NotificationCreate(BaseModel):
    company_id: int | None = None
    user_id: int | None = None
    notification_type: NotificationType = "SYSTEM"
    channel: NotificationChannel = "IN_APP"
    title: str = Field(min_length=2, max_length=200)
    message: str = Field(min_length=2)
    related_entity_type: str | None = Field(default=None, max_length=50)
    related_entity_id: int | None = None
    is_reminder: bool = False
    remind_at: datetime | None = None
    recipient_email: EmailStr | None = None

    @field_validator("remind_at")
    @classmethod
    def normalize_remind_at(cls, value: datetime | None) -> datetime | None:
        return _to_naive_utc(value)


class ReminderGenerateRequest(BaseModel):
    company_id: int | None = None
    hours_ahead: int = Field(default=24, ge=1, le=720)
    subscription_days_ahead: int = Field(default=7, ge=1, le=90)


class NotificationResponse(BaseModel):
    id: int
    company_id: int | None = None
    user_id: int | None = None
    notification_type: str
    channel: str
    title: str
    message: str
    related_entity_type: str | None = None
    related_entity_id: int | None = None
    is_read: bool
    read_at: datetime | None = None
    is_reminder: bool
    remind_at: datetime | None = None
    status: str
    email_sent: bool
    email_error: str | None = None
    created_by: int | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
