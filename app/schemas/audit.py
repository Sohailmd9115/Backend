from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AuditLogCreate(BaseModel):
    company_id: int | None = None
    action: str = Field(min_length=2, max_length=80)
    entity_type: str = Field(min_length=2, max_length=50)
    entity_id: int | None = None
    description: str | None = Field(default=None, max_length=500)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class AuditLogResponse(BaseModel):
    id: int
    company_id: int | None = None
    actor_user_id: int | None = None
    actor_email: str | None = None
    actor_role: str | None = None
    action: str
    entity_type: str
    entity_id: int | None = None
    description: str | None = None
    metadata_json: dict[str, Any]
    ip_address: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
