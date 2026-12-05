
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, ConfigDict # type: ignore


class UserCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(min_length=8)
    role: Literal["SUPER_ADMIN", "ADMIN"]
    company_id: int | None = None


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    email: EmailStr | None = None


class UserStatusUpdate(BaseModel):
    status: Literal["ACTIVE", "INACTIVE"]


class UserResponse(BaseModel):
    id: int
    company_id: int | None
    full_name: str
    email: EmailStr
    role: str
    status: str
    created_at: datetime
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
