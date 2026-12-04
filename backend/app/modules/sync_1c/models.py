from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, DateTime, Integer, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.types import JSONBType


class ExternalMapping(Base):
    __tablename__ = "external_mappings"
    __table_args__ = (
        UniqueConstraint("system_name", "entity_type", "local_id"),
        UniqueConstraint("system_name", "entity_type", "external_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    system_name: Mapped[str] = mapped_column(String(30), default="1C_KZ", nullable=False)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    local_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)
    external_code: Mapped[str | None] = mapped_column(String(64))
    last_synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SyncLog(Base):
    __tablename__ = "sync_logs"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    direction: Mapped[str] = mapped_column(String(20), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    records_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    records_success: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    records_failed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    error_details: Mapped[list[Any]] = mapped_column(JSONBType, default=list, nullable=False)
