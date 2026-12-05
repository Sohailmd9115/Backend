
from datetime import datetime, timezone

import jwt # type: ignore
from fastapi import APIRouter, Depends, HTTPException, status # type: ignore
from sqlalchemy.orm import Session # type: ignore

from app.database.connection import get_db
from app.models import User, RefreshToken
from app.schemas.auth import (
    LoginRequest,
    RefreshTokenRequest,
    LogoutRequest,
    UserResponse
)
from app.auth.security import (
    verify_password,
    create_access_token,
    create_refresh_token,
    hash_refresh_token,
    get_refresh_token_expiry,
    decode_access_token
)
from app.auth.dependencies import get_current_user


router = APIRouter(prefix="/auth", tags=["Authentication"])


# ADMIN LOGIN
@router.post("/login")
def login(
    request: LoginRequest,
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(
        User.email == request.email
    ).first()

    if not user or not verify_password(
        request.password,
        user.password_hash
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )

    if user.status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is inactive"
        )

    access_token = create_access_token(
        user_id=user.id,
        role=user.role,
        company_id=user.company_id
    )

    refresh_token = create_refresh_token()

    token_record = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(refresh_token),
        expires_at=get_refresh_token_expiry()
    )

    db.add(token_record)
    db.commit()

    return {
        "success": True,
        "message": "Login successful",
        "data": {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer"
        }
    }


# REFRESH ACCESS TOKEN AND ROTATE REFRESH TOKEN
@router.post("/refresh")
def refresh(
    request: RefreshTokenRequest,
    db: Session = Depends(get_db)
):
    hashed_token = hash_refresh_token(request.refresh_token)

    token_record = db.query(RefreshToken).filter(
        RefreshToken.token_hash == hashed_token
    ).first()

    if not token_record or token_record.revoked:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked refresh token"
        )

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    if token_record.expires_at <= now:
        token_record.revoked = True
        db.commit()

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has expired"
        )

    user = db.query(User).filter(
        User.id == token_record.user_id
    ).first()

    if not user or user.status != "ACTIVE":
        token_record.revoked = True
        db.commit()

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is unavailable"
        )

    # Revoke the old refresh token
    token_record.revoked = True

    # Generate new tokens
    new_access_token = create_access_token(
        user_id=user.id,
        role=user.role,
        company_id=user.company_id
    )

    new_refresh_token = create_refresh_token()

    new_record = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(new_refresh_token),
        expires_at=get_refresh_token_expiry()
    )

    db.add(new_record)
    db.commit()

    return {
        "success": True,
        "message": "Tokens refreshed successfully",
        "data": {
            "access_token": new_access_token,
            "refresh_token": new_refresh_token,
            "token_type": "bearer"
        }
    }


# LOGOUT
@router.post("/logout")
def logout(
    request: LogoutRequest,
    db: Session = Depends(get_db)
):
    hashed_token = hash_refresh_token(request.refresh_token)

    token_record = db.query(RefreshToken).filter(
        RefreshToken.token_hash == hashed_token
    ).first()

    if token_record and not token_record.revoked:
        token_record.revoked = True
        db.commit()

    return {
        "success": True,
        "message": "Logout successful"
    }


# GET CURRENT LOGGED-IN USER
@router.get("/me", response_model=UserResponse)
def get_me(
    current_user: User = Depends(get_current_user)
):
    return current_user
