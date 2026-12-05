
from fastapi import APIRouter, Depends, HTTPException, status # type: ignore
from sqlalchemy.orm import Session # type: ignore

from app.database.connection import get_db
from app.models import Company
from app.auth.dependencies import get_master_admin
from app.schemas.company import (
    CompanyCreate,
    CompanyUpdate,
    CompanyStatusUpdate,
    CompanyResponse
)

router = APIRouter(prefix="/companies", tags=["Companies"])


@router.post("/", status_code=status.HTTP_201_CREATED)
def create_company(
    request: CompanyCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_master_admin)
):
    if request.email:
        existing = db.query(Company).filter(
            Company.email == request.email
        ).first()

        if existing:
            raise HTTPException(
                status_code=409,
                detail="Company email already exists"
            )

    company = Company(**request.model_dump())

    db.add(company)
    db.commit()
    db.refresh(company)

    return {
        "success": True,
        "message": "Company created successfully",
        "data": CompanyResponse.model_validate(company).model_dump()
    }


@router.get("/")
def list_companies(
    db: Session = Depends(get_db),
    current_user=Depends(get_master_admin)
):
    companies = db.query(Company).order_by(Company.id.desc()).all()

    return {
        "success": True,
        "message": "Companies retrieved successfully",
        "data": [
            CompanyResponse.model_validate(company).model_dump()
            for company in companies
        ]
    }


@router.get("/{company_id}")
def get_company(
    company_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_master_admin)
):
    company = db.query(Company).filter(
        Company.id == company_id
    ).first()

    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    return {
        "success": True,
        "message": "Company retrieved successfully",
        "data": CompanyResponse.model_validate(company).model_dump()
    }


@router.put("/{company_id}")
def update_company(
    company_id: int,
    request: CompanyUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_master_admin)
):
    company = db.query(Company).filter(
        Company.id == company_id
    ).first()

    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    update_data = request.model_dump(exclude_unset=True)

    if not update_data:
        raise HTTPException(status_code=422, detail="No update fields provided")

    if "email" in update_data and update_data["email"]:
        existing = db.query(Company).filter(
            Company.email == update_data["email"],
            Company.id != company_id
        ).first()

        if existing:
            raise HTTPException(status_code=409, detail="Company email already exists")

    for key, value in update_data.items():
        setattr(company, key, value)

    db.commit()
    db.refresh(company)

    return {
        "success": True,
        "message": "Company updated successfully",
        "data": CompanyResponse.model_validate(company).model_dump()
    }


@router.patch("/{company_id}/status")
def update_company_status(
    company_id: int,
    request: CompanyStatusUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_master_admin)
):
    company = db.query(Company).filter(
        Company.id == company_id
    ).first()

    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    company.status = request.status
    db.commit()
    db.refresh(company)

    return {
        "success": True,
        "message": "Company status updated successfully",
        "data": CompanyResponse.model_validate(company).model_dump()
    }
