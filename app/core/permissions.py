from fastapi import HTTPException, status

from app.models import Company, User


def get_active_company_or_404(db, company_id: int) -> Company:
    """Return an active company by ID or raise 404."""
    company = db.query(Company).filter(Company.id == company_id).first()
    if not company or company.status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active company not found",
        )
    return company


def resolve_company_scope(
    current_user: User,
    requested_company_id: int | None = None,
    require_for_write: bool = True,
) -> int | None:
    """Resolve and validate the company_id scope for the current user.

    - MASTER_ADMIN can access any company (or all companies on read when
      requested_company_id is None). On write, requested_company_id is required.
    - SUPER_ADMIN and ADMIN are strictly scoped to their own company_id.
    """
    if current_user.role == "MASTER_ADMIN":
        if require_for_write and requested_company_id is None:
            raise HTTPException(
                status_code=422,
                detail="Company ID is required",
            )
        return requested_company_id

    if current_user.role in ("SUPER_ADMIN", "ADMIN"):
        if current_user.company_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User has no company assigned",
            )
        if (
            requested_company_id is not None
            and requested_company_id != current_user.company_id
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access another company's resources",
            )
        return current_user.company_id

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Permission denied",
    )


def verify_company_resource_access(current_user: User, resource_company_id: int) -> None:
    """Ensure the current user is allowed to access a resource belonging to resource_company_id."""
    if current_user.role == "MASTER_ADMIN":
        return

    if (
        current_user.role in ("SUPER_ADMIN", "ADMIN")
        and current_user.company_id is not None
        and current_user.company_id == resource_company_id
    ):
        return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have permission to access this resource",
    )
