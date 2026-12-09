from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, HttpUrl, ConfigDict


class DemoBookingCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    company_name: str = Field(min_length=2, max_length=150)
    website_url: HttpUrl | None = None
    contact_number: str = Field(min_length=7, max_length=20)
    email: EmailStr


class DemoBookingResponse(BaseModel):
    id: int
    full_name: str
    company_name: str
    website_url: str | None
    contact_number: str
    email: EmailStr
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
