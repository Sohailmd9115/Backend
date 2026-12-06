from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


PaymentVerifyStatus = Literal["SUCCESS", "FAILED"]
CreditTransactionType = Literal[
    "SUBSCRIPTION_CREDIT",
    "TOPUP",
    "DEDUCTION",
    "REFUND",
    "ADJUSTMENT",
]


class PaymentCreate(BaseModel):
    subscription_id: int
    payment_method: str | None = Field(
        default=None,
        max_length=50,
    )


class PaymentVerifyRequest(BaseModel):
    status: PaymentVerifyStatus = "SUCCESS"
    gateway: str | None = Field(default=None, max_length=50)
    gateway_order_id: str | None = Field(default=None, max_length=150)
    gateway_payment_id: str | None = Field(default=None, max_length=150)
    payment_method: str | None = Field(default=None, max_length=50)
    failure_reason: str | None = Field(default=None, max_length=500)
    auto_generate_invoice: bool = True


class PaymentResponse(BaseModel):
    id: int
    company_id: int
    subscription_id: int
    amount: Decimal
    currency: str
    payment_method: str | None
    gateway: str
    gateway_order_id: str | None
    gateway_payment_id: str | None
    status: str
    failure_reason: str | None
    created_by: int | None
    paid_at: datetime | None
    created_at: datetime
    updated_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class InvoiceResponse(BaseModel):
    id: int
    invoice_number: str
    payment_id: int
    company_id: int
    amount: Decimal
    currency: str
    issued_at: datetime
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CreditAccountResponse(BaseModel):
    id: int
    company_id: int
    balance: int
    created_at: datetime
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class CreditConsumeRequest(BaseModel):
    company_id: int | None = None
    amount: int = Field(ge=1, le=10000)
    description: str = Field(min_length=2, max_length=500)
    reference_type: str | None = Field(default=None, max_length=50)
    reference_id: int | None = None


class CreditAdjustRequest(BaseModel):
    company_id: int
    amount: int = Field(ne=0, ge=-100000, le=100000)
    transaction_type: Literal["TOPUP", "REFUND", "ADJUSTMENT"] = "TOPUP"
    description: str = Field(min_length=2, max_length=500)
    reference_type: str | None = Field(default=None, max_length=50)
    reference_id: int | None = None


class CreditTransactionResponse(BaseModel):
    id: int
    company_id: int
    credit_account_id: int
    transaction_type: str
    amount: int
    balance_after: int
    description: str | None = None
    reference_type: str | None = None
    reference_id: int | None = None
    created_by: int | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
