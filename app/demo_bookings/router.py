from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models import DemoBooking
from app.schemas.demo_booking import DemoBookingCreate, DemoBookingResponse
from app.auth.dependencies import get_master_admin


router = APIRouter(tags=["Demo Bookings"])


# Public endpoint: no login or access token required
@router.post("/demo-bookings", status_code=status.HTTP_201_CREATED)
def create_demo_booking(
    request: DemoBookingCreate,
    db: Session = Depends(get_db)
):
    booking = DemoBooking(
        full_name=request.full_name,
        company_name=request.company_name,
        website_url=str(request.website_url) if request.website_url else None,
        contact_number=request.contact_number,
        email=str(request.email)
    )

    db.add(booking)
    db.commit()
    db.refresh(booking)

    return {
        "success": True,
        "message": "Demo booking submitted successfully",
        "data": {
            "id": booking.id
        }
    }


# Protected endpoint: Master Admin only
@router.get("/master-admin/demo-bookings")
def get_demo_bookings(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user=Depends(get_master_admin)
):
    bookings = (
        db.query(DemoBooking)
        .order_by(DemoBooking.created_at.desc(), DemoBooking.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    return {
        "success": True,
        "message": "Demo bookings retrieved successfully",
        "data": [
            DemoBookingResponse.model_validate(booking).model_dump()
            for booking in bookings
        ],
        "pagination": {
            "limit": limit,
            "offset": offset,
            "count": len(bookings)
        }
    }
