
from fastapi import Depends, HTTPException, status # type: ignore
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials # type: ignore
from sqlalchemy.orm import Session # type: ignore
import jwt # type: ignore

from app.database.connection import get_db
from app.models import User
from app.auth.security import decode_access_token


# Read Bearer tokens from Authorization header
security = HTTPBearer()


# Get currently logged-in user
def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    token = credentials.credentials

    try:
        payload = decode_access_token(token)

        user_id = int(payload["sub"])

    except (jwt.InvalidTokenError, KeyError, ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"}
        )

    user = db.query(User).filter(User.id == user_id).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found"
        )

    if user.status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is inactive"
        )

    return user


# Role-based access control
def require_roles(*allowed_roles: str):

    def role_checker(
        current_user: User = Depends(get_current_user)
    ):
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this resource"
            )

        return current_user

    return role_checker


# Individual role dependencies
get_master_admin = require_roles("MASTER_ADMIN")

get_super_admin = require_roles("SUPER_ADMIN")

get_admin = require_roles("ADMIN")


# Multiple-role access dependencies
get_company_admin = require_roles(
    "SUPER_ADMIN",
    "ADMIN"
)

get_all_admins = require_roles(
    "MASTER_ADMIN",
    "SUPER_ADMIN",
    "ADMIN"
)
