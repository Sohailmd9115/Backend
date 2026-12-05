
from datetime import datetime, timedelta, timezone
import hashlib
import secrets

import jwt # type: ignore
from pwdlib import PasswordHash # type: ignore

from app.core.config import settings


# Argon2 password hashing
password_hasher = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """Hash a password before storing it in the database."""
    return password_hasher.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    """Verify a login password against its stored hash."""
    return password_hasher.verify(password, hashed_password)


# JWT access token
def create_access_token(
    user_id: int,
    role: str,
    company_id: int | None = None
) -> str:

    now = datetime.now(timezone.utc)

    payload = {
        "sub": str(user_id),
        "role": role,
        "company_id": company_id,
        "token_type": "access",
        "iat": now,
        "exp": now + timedelta(
            minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
        )
    }

    return jwt.encode(
        payload,
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM
    )


# Secure refresh token generation
def create_refresh_token() -> str:
    """Generate a cryptographically secure random refresh token."""
    return secrets.token_urlsafe(48)


# Store only the hash of refresh tokens in PostgreSQL
def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_invitation_token() -> str:
    """Generate a cryptographically secure candidate invitation token."""
    return secrets.token_urlsafe(32)


def hash_invitation_token(token: str) -> str:
    """Hash a candidate invitation token with SHA-256 for DB storage."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def get_refresh_token_expiry() -> datetime:
    # Store UTC time as a naive datetime to match the current DB column
    return datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
        days=settings.REFRESH_TOKEN_EXPIRE_DAYS
    )


# Decode and validate access tokens
def decode_access_token(token: str) -> dict:
    payload = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM]
    )

    if payload.get("token_type") != "access":
        raise jwt.InvalidTokenError("Invalid token type")

    return payload
