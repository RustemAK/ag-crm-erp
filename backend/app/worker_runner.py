import asyncio
import logging
from datetime import date, timedelta

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from sqlalchemy import select
from taskiq import InMemoryBroker, TaskiqScheduler
from taskiq.schedule_sources import LabelScheduleSource
from taskiq_redis import ListQueueBroker

from app.core import models_registry  # noqa: F401
from app.core.config import settings
from app.core.database import async_session_factory
from app.modules.ai.service import (
    AI_PAUSE_TTL_SECONDS,
    is_ai_paused,
    pause_ai_session,
    process_ai_message,
    reset_chat_history,
)
from app.modules.auth.models import User
from app.modules.documents.models import Document
from app.modules.hr.models import EmployeeMedicalRecord
from app.modules.notifications.telegram import bind_telegram_account, create_notification
from app.modules.warehouse.models import WarehouseBatch

logger = logging.getLogger(__name__)

broker = (
    ListQueueBroker(url=settings.REDIS_URL)
    if settings.REDIS_URL.startswith(("redis://", "rediss://", "unix://"))
    else InMemoryBroker()
)
scheduler = TaskiqScheduler(broker=broker, sources=[LabelScheduleSource(broker)])


@broker.task(schedule=[{"cron": "0 4 * * *"}])
async def run_daily_expiry_alerts() -> dict[str, int]:
    """Scan active contracts, warehouse batches, and medical records for expiry alerts."""
    today = date.today()
    alerts_sent = 0

    async with async_session_factory() as db:
        admins = (
            await db.execute(
                select(User).where(User.is_active.is_(True), User.deleted_at.is_(None))
            )
        ).scalars().all()
        admin_users = [
            u
            for u in admins
            if "ADMIN" in u.get_role_codes() or "DIRECTOR" in u.get_role_codes()
        ]

        expiring_docs = (
            await db.execute(
                select(Document).where(
                    Document.deleted_at.is_(None),
                    Document.status.notin_(["CANCELLED", "EXPIRED", "REJECTED"]),
                    Document.valid_until.is_not(None),
                    Document.valid_until >= today,
                    Document.valid_until <= today + timedelta(days=30),
                )
            )
        ).scalars().all()

        expiring_batches = (
            await db.execute(
                select(WarehouseBatch).where(
                    WarehouseBatch.current_qty_base > 0,
                    WarehouseBatch.expiry_date.is_not(None),
                    WarehouseBatch.expiry_date <= today + timedelta(days=60),
                )
            )
        ).scalars().all()

        expiring_meds = (
            await db.execute(
                select(EmployeeMedicalRecord).where(
                    EmployeeMedicalRecord.expiry_date <= today + timedelta(days=30)
                )
            )
        ).scalars().all()

        summary = (
            f"Ежедневная сводка сроков:\n"
            f"- Договоры/документы (<=30 дн.): {len(expiring_docs)}\n"
            f"- Партии склада (<=60 дн.): {len(expiring_batches)}\n"
            f"- Медкнижки и допуски (<=30 дн.): {len(expiring_meds)}"
        )

        if expiring_docs or expiring_batches or expiring_meds:
            for u in admin_users:
                await create_notification(
                    db,
                    user_id=u.id,
                    category="DAILY_DIGEST",
                    title="Контроль сроков CRM/ERP",
                    body=summary,
                    telegram_chat_id=u.telegram_chat_id,
                )
                alerts_sent += 1
            await db.commit()

    return {"alerts_sent": alerts_sent}


def build_telegram_dispatcher() -> Dispatcher:
    """Create aiogram Dispatcher with CRM account binding and AI lead intake handlers."""
    dp = Dispatcher()

    @dp.message(CommandStart())
    async def handle_start(message: Message) -> None:
        parts = (message.text or "").split(maxsplit=1)
        if len(parts) < 2:
            await message.answer(
                "Здравствуйте! Я виртуальный консультант ТОО «AG DISINFECTION SERVICES».\n"
                "Опишите задачу по дезинфекции, дезинсекции или дератизации — я оформлю заявку.\n\n"
                "Сәлеметсіз бе! Залалсыздандыру, дезинсекция немесе дератизация бойынша "
                "өтініміңізді жазыңыз — мен менеджерге тіркеймін.\n\n"
                "Команды: /reset (новый диалог), /manager (связь с менеджером).\n"
                "Для привязки аккаунта сотрудника используйте /start <код>."
            )
            return
        code = parts[1].strip()
        async with async_session_factory() as db:
            user = await bind_telegram_account(
                db,
                code=code,
                chat_id=message.chat.id,
                username=message.from_user.username if message.from_user else None,
            )
        if user:
            await message.answer(f"Аккаунт {user.full_name} успешно привязан к Telegram!")
        else:
            await message.answer("Код привязки недействителен или истек.")

    @dp.message(Command("reset"))
    async def handle_reset(message: Message) -> None:
        session_id = f"tg:{message.chat.id}"
        await reset_chat_history(session_id)
        await message.answer(
            "Диалог сброшен, можете начать новую заявку.\n"
            "Диалог тазартылды, жаңа өтінімді жаза аласыз."
        )

    @dp.message(Command("manager"))
    async def handle_manager(message: Message) -> None:
        session_id = f"tg:{message.chat.id}"
        await pause_ai_session(session_id, ttl_seconds=AI_PAUSE_TTL_SECONDS)
        await message.answer(
            "AI-ассистент поставлен на паузу на 2 часа. Ожидайте ответа менеджера.\n"
            "AI-көмекші 2 сағатқа тоқтатылды. Менеджердің жауабын күтіңіз."
        )

    @dp.message(F.text)
    async def handle_ai_text(message: Message) -> None:
        if getattr(message.chat, "type", "private") != "private":
            return
        text = (message.text or "").strip()
        if not text or text.startswith("/"):
            return
        if len(text) > 4000:
            await message.answer("Сообщение слишком длинное (максимум 4000 символов).")
            return
        session_id = f"tg:{message.chat.id}"
        if not settings.AI_ENABLED or await is_ai_paused(session_id):
            return
        try:
            async with async_session_factory() as db:
                resp = await process_ai_message(
                    db,
                    session_id=session_id,
                    user_message=text,
                )
            if resp.reply:
                await message.answer(resp.reply)
        except Exception as exc:
            logger.exception("Telegram polling AI error: %s", exc)
            await message.answer(
                "Сервис временно недоступен. Попробуйте позже или напишите /manager."
            )

    return dp


async def run_telegram_polling() -> None:
    """Optional standalone Telegram polling entrypoint when webhooks are not used."""
    if not settings.TELEGRAM_BOT_TOKEN or settings.TELEGRAM_BOT_TOKEN.startswith("CHANGE_ME"):
        logger.warning("TELEGRAM_BOT_TOKEN is not configured; Telegram polling skipped.")
        return

    bot = Bot(token=settings.TELEGRAM_BOT_TOKEN)
    dp = build_telegram_dispatcher()
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(run_telegram_polling())
