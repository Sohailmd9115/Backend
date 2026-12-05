
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, ConfigDict # type: ignore


class CompanyCreate(BaseModel):
    company_name: str = Field(min_length=2, max_length=150)
    email: EmailStr | None = None
    phone: str | None = None
    address: str | None = None


class CompanyUpdate(BaseModel):
    company_name: str | None = Field(default=None, min_length=2, max_length=150)
    email: EmailStr | None = None
    phone: str | None = None
    address: str | None = None


class CompanyStatusUpdate(BaseModel):
    status: Literal["ACTIVE", "INACTIVE"]


class CompanyResponse(BaseModel):
    id: int
    company_name: str
    email: str | None
    phone: str | None
    address: str | None
    status: str
    created_at: datetime
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
