
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


BillingInterval = Literal["MONTHLY", "YEARLY"]


class PlanCreate(BaseModel):
    code: str = Field(min_length=2, max_length=50)
    name: str = Field(min_length=2, max_length=100)
    description: str | None = None
    price: Decimal = Field(ge=0)
    billing_interval: BillingInterval
    credits_per_cycle: int = Field(default=0, ge=0)
    max_users: int | None = Field(default=None, ge=1)
    max_jobs: int | None = Field(default=None, ge=1)
    features: dict[str, Any] = Field(default_factory=dict)


class PlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = None
    price: Decimal | None = Field(default=None, ge=0)
    billing_interval: BillingInterval | None = None
    credits_per_cycle: int | None = Field(default=None, ge=0)
    max_users: int | None = Field(default=None, ge=1)
    max_jobs: int | None = Field(default=None, ge=1)
    features: dict[str, Any] | None = None
    is_active: bool | None = None


class PlanResponse(BaseModel):
    id: int
    code: str
    name: str
    description: str | None
    price: Decimal
    billing_interval: str
    credits_per_cycle: int
    max_users: int | None
    max_jobs: int | None
    features: dict[str, Any]
    is_active: bool
    created_at: datetime
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class SubscriptionCreate(BaseModel):
    company_id: int | None = None
    plan_id: int


class SubscriptionResponse(BaseModel):
    id: int
    company_id: int
    plan_id: int
    status: str
    starts_at: datetime | None
    ends_at: datetime | None
    auto_renew: bool
    created_by: int | None
    cancelled_at: datetime | None
    created_at: datetime
    updated_at: datetime | None

    model_config = ConfigDict(from_attributes=True)
