
from pydantic import BaseModel, EmailStr, Field # type: ignore


# Login request
class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)


# Token response
class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


# Refresh token request
class RefreshTokenRequest(BaseModel):
    refresh_token: str


# Logout request
class LogoutRequest(BaseModel):
    refresh_token: str


# User information response
class UserResponse(BaseModel):
    id: int
    full_name: str
    email: EmailStr
    role: str
    company_id: int | None = None
    status: str

    model_config = {"from_attributes": True}


# Authentication response
class LoginResponse(BaseModel):
    success: bool = True
    message: str
    data: TokenResponse
