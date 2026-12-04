import ipaddress
from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog


def _parse_valid_ip(raw: str | None) -> str | None:
    if not raw:
        return None
    try:
        return str(ipaddress.ip_address(raw.strip()))
    except ValueError:
        return None


def get_client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    real_ip = _parse_valid_ip(request.headers.get("x-real-ip"))
    if real_ip:
        return real_ip
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        # Rightmost entry is appended by our reverse proxy; never trust client-supplied leftmost value
        last_hop = _parse_valid_ip(forwarded.split(",")[-1])
        if last_hop:
            return last_hop
    if request.client:
        return _parse_valid_ip(request.client.host)
    return None


def get_user_agent(request: Request | None) -> str | None:
    if request is None:
        return None
    return request.headers.get("user-agent")


async def record_audit(
    db: AsyncSession,
    *,
    action: str,
    entity_type: str,
    entity_id: str | UUID,
    user_id: UUID | None = None,
    actor_type: str = "USER",
    request: Request | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    entry = AuditLog(
        user_id=user_id,
        actor_type=actor_type,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        ip_address=ip_address if ip_address is not None else get_client_ip(request),
        user_agent=user_agent if user_agent is not None else get_user_agent(request),
        details_json=details or {},
    )
    db.add(entry)
    await db.flush()
    return entry
