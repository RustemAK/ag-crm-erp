import logging
import secrets
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.redis import get_redis
from app.modules.ai.service import (
    AI_PAUSE_TTL_SECONDS,
    check_ai_rate_limit,
    is_ai_paused,
    pause_ai_session,
    process_ai_message,
    reset_chat_history,
)

logger = logging.getLogger(__name__)
from app.modules.audit.models import Notification
from app.modules.auth.deps import get_current_user
from app.modules.auth.models import User
from app.modules.notifications.telegram import bind_telegram_account, send_telegram_message


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    channel: str
    category: str
    title: str
    body: str
    entity_type: str | None
    entity_id: UUID | None
    is_read: bool
    tg_sent_at: datetime | None
    tg_error: str | None
    created_at: datetime


router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=list[NotificationOut])
async def list_my_notifications(
    unread_only: bool = False,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> list[NotificationOut]:
    stmt = (
        select(Notification)
        .where(Notification.user_id == actor.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
    )
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    rows = (await db.execute(stmt)).scalars().all()
    return [NotificationOut.model_validate(r) for r in rows]


@router.post("/{notification_id}/read", response_model=NotificationOut)
async def mark_notification_read(
    notification_id: UUID,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> NotificationOut:
    res = await db.execute(
        select(Notification).where(
            Notification.id == notification_id, Notification.user_id == actor.id
        )
    )
    notif = res.scalar_one_or_none()
    if notif is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    notif.is_read = True
    await db.commit()
    await db.refresh(notif)
    return NotificationOut.model_validate(notif)


@router.post("/telegram/webhook")
async def telegram_webhook(
    update: dict[str, Any],
    secret_header: str | None = Header(default=None, alias="X-Telegram-Bot-Api-Secret-Token"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    if settings.TELEGRAM_WEBHOOK_SECRET:
        if not secret_header or not secrets.compare_digest(
            secret_header, settings.TELEGRAM_WEBHOOK_SECRET
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook secret"
            )
    elif not settings.is_dev_or_test:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Telegram webhook secret is not configured",
        )

    # Deduplicate Telegram update_id to prevent replay / retry storms
    update_id = update.get("update_id")
    if type(update_id) is int:
        redis = await get_redis()
        dedup_key = f"tg:upd:{update_id}"
        if await redis.get(dedup_key) is not None:
            return {"status": "duplicate"}
        await redis.set(dedup_key, "1", ex=86400)

    message = update.get("message")
    if not isinstance(message, dict):
        return {"status": "ignored"}

    text = str(message.get("text") or "").strip()
    chat = message.get("chat")
    if not isinstance(chat, dict):
        return {"status": "ignored"}
    chat_type = chat.get("type")
    if chat_type is not None and chat_type != "private":
        return {"status": "ignored"}

    chat_id = chat.get("id")
    if type(chat_id) is not int:
        return {"status": "ignored"}

    from_obj = message.get("from")
    username = from_obj.get("username") if isinstance(from_obj, dict) else None

    if text.startswith("/start "):
        code = text.split(maxsplit=1)[1].strip()
        user = await bind_telegram_account(db, code=code, chat_id=chat_id, username=username)
        if user:
            await send_telegram_message(
                chat_id, f"Telegram успешно привязан к аккаунту {user.full_name} ({user.email})."
            )
            return {"status": "linked"}
        await send_telegram_message(chat_id, "Код привязки недействителен или истек.")
        return {"status": "invalid_code"}

    if text:
        session_id = f"tg:{chat_id}"
        cmd = text.split(maxsplit=1)[0].split("@", maxsplit=1)[0].lower()
        if cmd == "/reset":
            await reset_chat_history(session_id)
            await send_telegram_message(
                chat_id,
                "Диалог сброшен, можете начать новую заявку.\n"
                "Диалог тазартылды, жаңа өтінімді жаза аласыз.",
            )
            return {"status": "reset"}
        if cmd == "/manager":
            await pause_ai_session(session_id, ttl_seconds=AI_PAUSE_TTL_SECONDS)
            await send_telegram_message(
                chat_id,
                "AI-ассистент поставлен на паузу на 2 часа. Ожидайте ответа менеджера.\n"
                "AI-көмекші 2 сағатқа тоқтатылды. Менеджердің жауабын күтіңіз.",
            )
            return {"status": "paused"}
        if not text.startswith("/") and settings.AI_ENABLED and not await is_ai_paused(session_id):
            if len(text) > 4000:
                await send_telegram_message(
                    chat_id, "Сообщение слишком длинное (максимум 4000 символов)."
                )
                return {"status": "too_long"}
            try:
                await check_ai_rate_limit(session_id)
                resp = await process_ai_message(db, session_id=session_id, user_message=text)
                if resp.reply:
                    await send_telegram_message(chat_id, resp.reply)
                return {"status": "ai_replied"}
            except HTTPException as exc:
                if exc.status_code == status.HTTP_429_TOO_MANY_REQUESTS:
                    await send_telegram_message(
                        chat_id, "Слишком много сообщений. Подождите минуту и повторите."
                    )
                    return {"status": "rate_limited"}
                logger.warning("AI HTTP error in telegram webhook: %s", exc.detail)
                await send_telegram_message(
                    chat_id, "Сервис временно недоступен. Попробуйте позже или напишите /manager."
                )
                return {"status": "ai_error"}
            except Exception as exc:
                logger.exception("Unexpected error in telegram webhook AI handler: %s", exc)
                await send_telegram_message(
                    chat_id, "Сервис временно недоступен. Попробуйте позже или напишите /manager."
                )
                return {"status": "ai_error"}

    return {"status": "ignored"}
