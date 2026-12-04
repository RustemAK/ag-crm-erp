import logging
from datetime import UTC, datetime
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.redis import get_redis
from app.modules.audit.models import Notification
from app.modules.auth.models import User

logger = logging.getLogger(__name__)


async def send_telegram_message(chat_id: int, text: str) -> tuple[bool, str | None]:
    if not settings.TELEGRAM_BOT_TOKEN or settings.TELEGRAM_BOT_TOKEN.startswith("CHANGE_ME"):
        return False, "TELEGRAM_BOT_TOKEN not configured"
    url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json={"chat_id": chat_id, "text": text})
            if resp.status_code == 200:
                return True, None
            return False, f"HTTP {resp.status_code}: {resp.text[:200]}"
    except Exception as exc:
        logger.warning("Failed to send Telegram message: %s", exc)
        return False, str(exc)[:200]


async def bind_telegram_account(
    db: AsyncSession, *, code: str, chat_id: int, username: str | None
) -> User | None:
    redis = await get_redis()
    user_id_raw = await redis.get(f"tg:link:{code}")
    if not user_id_raw:
        return None
    res = await db.execute(select(User).where(User.id == UUID(user_id_raw), User.deleted_at.is_(None)))
    user = res.scalar_one_or_none()
    if user is None:
        return None
    user.telegram_chat_id = chat_id
    user.telegram_username = username
    await redis.delete(f"tg:link:{code}")
    await db.commit()
    return user


async def create_notification(
    db: AsyncSession,
    *,
    user_id: UUID,
    category: str,
    title: str,
    body: str,
    channel: str = "BOTH",
    entity_type: str | None = None,
    entity_id: UUID | None = None,
    telegram_chat_id: int | None = None,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        channel=channel,
        category=category,
        title=title,
        body=body,
        entity_type=entity_type,
        entity_id=entity_id,
    )
    db.add(notif)
    await db.flush()

    if channel in {"TELEGRAM", "BOTH"} and telegram_chat_id:
        ok, err = await send_telegram_message(telegram_chat_id, f"{title}\n\n{body}")
        if ok:
            notif.tg_sent_at = datetime.now(UTC)
        else:
            notif.tg_error = err

    return notif
