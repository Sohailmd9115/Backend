
from fastapi import APIRouter, Depends, HTTPException, status # pyright: ignore[reportMissingImports]
from sqlalchemy.orm import Session # type: ignore
from sqlalchemy.exc import IntegrityError # type: ignore
from app.database.connection import get_db
from app.models import User
from app.auth.dependencies import get_current_user
from app.auth.security import hash_password
from app.schemas.user import (
    UserCreate,
    UserUpdate,
    UserStatusUpdate,
    UserResponse
)

router = APIRouter(prefix="/users", tags=["Users"])


def check_user_access(current_user: User, target_user: User):
    if current_user.role == "MASTER_ADMIN":
        return

    if (
        current_user.role == "SUPER_ADMIN"
        and target_user.company_id == current_user.company_id
        and target_user.role == "ADMIN"
    ):
        return

    raise HTTPException(
        status_code=403,
        detail="You do not have permission to manage this user"
    )


@router.post("/", status_code=status.HTTP_201_CREATED)
def create_user(
    request: UserCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if current_user.role not in ["MASTER_ADMIN", "SUPER_ADMIN"]:
        raise HTTPException(status_code=403, detail="Permission denied")

    if current_user.role == "MASTER_ADMIN":
        if request.company_id is None:
            raise HTTPException(status_code=422, detail="Company ID is required")

        company_id = request.company_id

    else:
        if request.role != "ADMIN":
            raise HTTPException(
                status_code=403,
                detail="Super Admin can only create Admin accounts"
            )

        if current_user.company_id is None:
            raise HTTPException(status_code=403, detail="Super Admin has no company assigned")

        if request.company_id is not None and request.company_id != current_user.company_id:
            raise HTTPException(status_code=403, detail="Cannot create users for another company")

        company_id = current_user.company_id

    from app.models import Company

    company = db.query(Company).filter(
        Company.id == company_id
    ).first()

    if not company or company.status != "ACTIVE":
        raise HTTPException(status_code=404, detail="Active company not found")

    existing_user = db.query(User).filter(
        User.email == request.email
    ).first()

    if existing_user:
        raise HTTPException(status_code=409, detail="Email already registered")

    user = User(
        full_name=request.full_name,
        email=request.email,
        password_hash=hash_password(request.password),
        role=request.role,
        company_id=company_id,
        status="ACTIVE"
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return {
        "success": True,
        "message": "User created successfully",
        "data": UserResponse.model_validate(user).model_dump()
    }


@router.get("/")
def list_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if current_user.role == "MASTER_ADMIN":
        users = db.query(User).order_by(User.id.desc()).all()

    elif current_user.role == "SUPER_ADMIN":
        users = db.query(User).filter(
            User.company_id == current_user.company_id,
            User.role == "ADMIN"
        ).order_by(User.id.desc()).all()

    else:
        raise HTTPException(status_code=403, detail="Permission denied")

    return {
        "success": True,
        "message": "Users retrieved successfully",
        "data": [
            UserResponse.model_validate(user).model_dump()
            for user in users
        ]
    }


@router.get("/{user_id}")
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    user = db.query(User).filter(User.id == user_id).first()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    check_user_access(current_user, user)

    return {
        "success": True,
        "message": "User retrieved successfully",
        "data": UserResponse.model_validate(user).model_dump()
    }


@router.put("/{user_id}")
def update_user(
    user_id: int,
    request: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    user = db.query(User).filter(User.id == user_id).first()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    check_user_access(current_user, user)

    update_data = request.model_dump(exclude_unset=True)

    if not update_data:
        raise HTTPException(status_code=422, detail="No update fields provided")

    if "email" in update_data and update_data["email"]:
        existing = db.query(User).filter(
            User.email == update_data["email"],
            User.id != user_id
        ).first()

        if existing:
            raise HTTPException(status_code=409, detail="Email already registered")

    for key, value in update_data.items():
        setattr(user, key, value)

    db.commit()
    db.refresh(user)

    return {
        "success": True,
        "message": "User updated successfully",
        "data": UserResponse.model_validate(user).model_dump()
    }


@router.patch("/{user_id}/status")
def update_user_status(
    user_id: int,
    request: UserStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    user = db.query(User).filter(User.id == user_id).first()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    check_user_access(current_user, user)

    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="You cannot change your own account status")

    user.status = request.status
    db.commit()
    db.refresh(user)

    return {
        "success": True,
        "message": "User status updated successfully",
        "data": UserResponse.model_validate(user).model_dump()
    }
@router.delete("/{user_id}")
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    user = db.query(User).filter(User.id == user_id).first()

    if not user:
        raise HTTPException(
            status_code=404,
            detail="User not found"
        )

    check_user_access(current_user, user)

    if user.id == current_user.id:
        raise HTTPException(
            status_code=400,
            detail="You cannot delete your own account"
        )

    try:
        db.delete(user)
        db.commit()

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Cannot delete user because related records exist"
        )

    return {
        "success": True,
        "message": "User deleted successfully",
        "user_id": user_id
    }