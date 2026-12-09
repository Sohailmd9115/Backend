from sqlalchemy import Column, Integer, String, DateTime
from sqlalchemy.sql import func

from app.database.base import Base


class DemoBooking(Base):
    __tablename__ = "demo_bookings"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String(150), nullable=False)
    company_name = Column(String(150), nullable=False)
    website_url = Column(String(255), nullable=True)
    contact_number = Column(String(20), nullable=False)
    email = Column(String(150), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="NEW")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
