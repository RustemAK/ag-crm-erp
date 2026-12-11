import re

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.modules.ai.schemas import (
    AIAssistantRequest,
    AIAssistantResponse,
    AIChatRequest,
    AIChatResponse,
    AISessionActionRequest,
    AISessionActionResponse,
)
from app.modules.ai.service import (
    AI_PAUSE_TTL_SECONDS,
    check_ai_rate_limit,
    pause_ai_session,
    process_assistant_message,
    process_ai_message,
    reset_chat_history,
)
from app.modules.auth.deps import get_current_user, require_permissions
from app.modules.auth.models import User

router = APIRouter(prefix="/ai", tags=["ai"])

_SESSION_SLUG_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def _resolve_user_session_id(actor: User, raw_session_id: str | None) -> str:
    """Strictly scope HTTP AI sessions to the authenticated actor to prevent cross-user IDOR."""
    if not raw_session_id:
        return f"user:{actor.id}"
    slug = raw_session_id.strip()
    if not _SESSION_SLUG_RE.match(slug):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid session_id format (allowed: letters, digits, '-', '_', max 64 chars)",
        )
    return f"user:{actor.id}:{slug}"


@router.post("/chat", response_model=AIChatResponse)
async def ai_chat_endpoint(
    body: AIChatRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("crm.counterparties.write", "crm.deals.write")),
) -> AIChatResponse:
    await check_ai_rate_limit(f"user:{actor.id}")
    session_id = _resolve_user_session_id(actor, body.session_id)
    return await process_ai_message(
        db,
        session_id=session_id,
        user_message=body.message,
        actor=actor,
        request=request,
    )


@router.post("/reset", response_model=AISessionActionResponse)
async def ai_reset_endpoint(
    body: AISessionActionRequest,
    actor: User = Depends(get_current_user),
) -> AISessionActionResponse:
    session_id = _resolve_user_session_id(actor, body.session_id)
    await reset_chat_history(session_id)
    return AISessionActionResponse(session_id=session_id, status="reset")


@router.post("/pause", response_model=AISessionActionResponse)
async def ai_pause_endpoint(
    body: AISessionActionRequest,
    actor: User = Depends(get_current_user),
) -> AISessionActionResponse:
    session_id = _resolve_user_session_id(actor, body.session_id)
    await pause_ai_session(session_id, ttl_seconds=AI_PAUSE_TTL_SECONDS)
    return AISessionActionResponse(session_id=session_id, status="paused_2h")


@router.post("/assistant", response_model=AIAssistantResponse)
async def ai_assistant_endpoint(
    body: AIAssistantRequest,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> AIAssistantResponse:
    await check_ai_rate_limit(f"user:{actor.id}")
    session_id = _resolve_user_session_id(actor, body.session_id)
    return await process_assistant_message(
        db,
        actor=actor,
        session_id=session_id,
        user_message=body.message,
        lang=body.lang,
    )
