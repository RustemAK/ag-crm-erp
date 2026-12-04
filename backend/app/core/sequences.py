from datetime import UTC, datetime

from sqlalchemy import Integer, String, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class NumberSequence(Base):
    __tablename__ = "number_sequences"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    last_value: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


async def next_sequence_number(
    db: AsyncSession,
    *,
    scope: str,
    prefix: str,
    year: int | None = None,
) -> str:
    yr = year or datetime.now(UTC).year
    seq_key = f"{scope}:{yr}"
    stmt = text(
        "INSERT INTO number_sequences (key, last_value) VALUES (:key, 1) "
        "ON CONFLICT (key) DO UPDATE SET last_value = number_sequences.last_value + 1 "
        "RETURNING last_value"
    )
    res = await db.execute(stmt, {"key": seq_key})
    val = int(res.scalar_one())
    return f"{prefix}-{yr}-{val:04d}"

