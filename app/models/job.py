from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database.base import Base


class Job(Base):
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(
        Integer,
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    title = Column(String(200), nullable=False)
    department = Column(String(100), nullable=True)
    location = Column(String(150), nullable=True)
    employment_type = Column(String(50), nullable=True)
    experience_level = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    requirements = Column(Text, nullable=True)
    questions = Column(JSON, nullable=False, default=list)
    status = Column(String(30), nullable=False, default="OPEN")
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),
    )

    candidates = relationship(
        "Candidate",
        back_populates="job",
        cascade="all, delete-orphan",
    )
    interviews = relationship(
        "Interview",
        back_populates="job",
        cascade="all, delete-orphan",
    )
