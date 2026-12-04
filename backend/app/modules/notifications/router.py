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
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook secret")

    message = update.get("message") or {}
    text = str(message.get("text") or "").strip()
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    username = (message.get("from") or {}).get("username")

    if text.startswith("/start ") and isinstance(chat_id, int):
        code = text.split(maxsplit=1)[1].strip()
        user = await bind_telegram_account(db, code=code, chat_id=chat_id, username=username)
        if user:
            await send_telegram_message(
                chat_id, f"Telegram успешно привязан к аккаунту {user.full_name} ({user.email})."
            )
            return {"status": "linked"}
        await send_telegram_message(chat_id, "Код привязки недействителен или истек.")
        return {"status": "invalid_code"}

    return {"status": "ignored"}
