from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    user_id: UUID | None
    actor_type: str
    action: str
    entity_type: str
    entity_id: str
    ip_address: str | None
    user_agent: str | None
    details_json: dict[str, Any]


class AuditLogListResponse(BaseModel):
    items: list[AuditLogOut]
    total: int
    limit: int
    offset: int
