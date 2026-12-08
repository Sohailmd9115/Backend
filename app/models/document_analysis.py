
from sqlalchemy import ( # type: ignore
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
)
from sqlalchemy.sql import func # type: ignore

from app.database.base import Base


class DocumentAnalysis(Base):
    __tablename__ = "document_analyses"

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

    filename = Column(String(255), nullable=False)
    file_type = Column(String(10), nullable=False)

    ats_score = Column(Float, nullable=False)
    relevance_score = Column(Float, nullable=False)

    analysis_result = Column(JSON, nullable=False)

    created_at = Column(
        DateTime,
        server_default=func.now(),
        nullable=False,
        index=True,
    )
