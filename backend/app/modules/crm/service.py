from datetime import UTC, date, datetime
from io import BytesIO
from uuid import UUID

from fastapi import HTTPException, Request, status
from openpyxl import load_workbook
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.sequences import next_sequence_number
from app.modules.audit.service import record_audit
from app.modules.auth.models import User
from app.modules.crm.models import (
    Counterparty,
    CounterpartyContact,
    Deal,
    DealObject,
    DealStageHistory,
    TreatmentObject,
    TreatmentSchedule,
)
from app.modules.crm.schemas import (
    ContactCreate,
    CounterpartyCreate,
    CounterpartyUpdate,
    DealCreate,
    DealMoveStage,
    DealUpdate,
    ExcelImportResult,
    ExcelImportRowResult,
    TreatmentObjectCreate,
    TreatmentObjectUpdate,
    TreatmentScheduleCreate,
    TreatmentScheduleUpdate,
)


async def list_counterparties(
    db: AsyncSession, *, q: str | None = None, limit: int = 50, offset: int = 0
) -> tuple[list[Counterparty], int]:
    stmt = select(Counterparty).where(Counterparty.deleted_at.is_(None))
    count_stmt = (
        select(func.count()).select_from(Counterparty).where(Counterparty.deleted_at.is_(None))
    )
    if q:
        pattern = f"%{q.strip()}%"
        cond = or_(
            Counterparty.name.ilike(pattern),
            Counterparty.bin_iin.ilike(pattern),
            Counterparty.short_name.ilike(pattern),
        )
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        await db.execute(stmt.order_by(Counterparty.created_at.desc()).limit(limit).offset(offset))
    ).scalars().all()
    return list(rows), total


async def get_counterparty(db: AsyncSession, counterparty_id: UUID) -> Counterparty:
    res = await db.execute(
        select(Counterparty).where(
            Counterparty.id == counterparty_id, Counterparty.deleted_at.is_(None)
        )
    )
    cp = res.scalar_one_or_none()
    if cp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Counterparty not found")
    return cp


async def create_counterparty(
    db: AsyncSession,
    *,
    data: CounterpartyCreate,
    actor: User,
    request: Request | None = None,
) -> Counterparty:
    dup = await db.execute(
        select(Counterparty).where(
            Counterparty.bin_iin == data.bin_iin,
            Counterparty.deleted_at.is_(None),
        )
    )
    if dup.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Counterparty with BIN/IIN {data.bin_iin} already exists",
        )

    cp = Counterparty(**data.model_dump(), created_by=actor.id)
    db.add(cp)
    await db.flush()
    await record_audit(
        db,
        action="COUNTERPARTY_CREATE",
        entity_type="counterparty",
        entity_id=cp.id,
        user_id=actor.id,
        request=request,
        details={"bin_iin": cp.bin_iin, "name": cp.name},
    )
    await db.commit()
    await db.refresh(cp)
    return cp


REQUISITE_FIELDS = {"bank_name", "bik", "iik", "kbe"}


async def update_counterparty(
    db: AsyncSession,
    *,
    counterparty_id: UUID,
    data: CounterpartyUpdate,
    actor: User,
    request: Request | None = None,
) -> Counterparty:
    cp = await get_counterparty(db, counterparty_id)
    updates = data.model_dump(exclude_unset=True)
    perms = set(actor.get_permission_codes())

    requisite_keys = [k for k in updates if k in REQUISITE_FIELDS]
    general_keys = [k for k in updates if k not in REQUISITE_FIELDS]
    if requisite_keys and "crm.counterparties.edit_requisites" not in perms:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing permission crm.counterparties.edit_requisites to update bank requisites",
        )
    if general_keys and "crm.counterparties.write" not in perms:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing permission crm.counterparties.write to update counterparty profile fields",
        )

    for k, v in updates.items():
        setattr(cp, k, v)
    await db.flush()
    await record_audit(
        db,
        action="COUNTERPARTY_UPDATE",
        entity_type="counterparty",
        entity_id=cp.id,
        user_id=actor.id,
        request=request,
        details={"fields": list(updates.keys())},
    )
    await db.commit()
    await db.refresh(cp)
    return cp


async def add_counterparty_contact(
    db: AsyncSession,
    *,
    counterparty_id: UUID,
    data: ContactCreate,
) -> CounterpartyContact:
    await get_counterparty(db, counterparty_id)
    contact = CounterpartyContact(counterparty_id=counterparty_id, **data.model_dump())
    db.add(contact)
    await db.commit()
    await db.refresh(contact)
    return contact


async def import_counterparties_excel(
    db: AsyncSession,
    *,
    content: bytes,
    dry_run: bool,
    actor: User,
    request: Request | None = None,
) -> ExcelImportResult:
    try:
        wb = load_workbook(filename=BytesIO(content), read_only=True, data_only=True)
        try:
            ws = wb.active
            all_rows = list(ws.iter_rows(values_only=True))
        finally:
            wb.close()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to parse Excel workbook",
        ) from exc
    if not all_rows:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty Excel file")
    rows_iter = iter(all_rows[1:])

    existing_bins_res = await db.execute(
        select(Counterparty.bin_iin).where(Counterparty.deleted_at.is_(None))
    )
    existing_bins = set(existing_bins_res.scalars().all())
    seen_in_file: set[str] = set()

    results: list[ExcelImportRowResult] = []
    imported = 0
    duplicates = 0
    invalid = 0

    for idx, row in enumerate(rows_iter, start=2):
        if not row or all(cell is None or str(cell).strip() == "" for cell in row):
            continue
        name = str(row[0]).strip() if len(row) > 0 and row[0] is not None else ""
        bin_raw = str(row[1]).strip() if len(row) > 1 and row[1] is not None else ""
        cp_type = str(row[2]).strip().upper() if len(row) > 2 and row[2] is not None else "LEGAL"
        phone = str(row[3]).strip() if len(row) > 3 and row[3] is not None else None
        email = str(row[4]).strip() if len(row) > 4 and row[4] is not None else None
        address = str(row[5]).strip() if len(row) > 5 and row[5] is not None else None

        if cp_type not in {"LEGAL", "INDIVIDUAL", "IE"}:
            cp_type = "LEGAL"

        if not name or len(bin_raw) != 12 or not bin_raw.isdigit():
            invalid += 1
            results.append(
                ExcelImportRowResult(
                    row_number=idx,
                    bin_iin=bin_raw,
                    name=name,
                    status="INVALID",
                    error="Missing name or invalid 12-digit BIN/IIN",
                )
            )
            continue

        if bin_raw in existing_bins or bin_raw in seen_in_file:
            duplicates += 1
            results.append(
                ExcelImportRowResult(
                    row_number=idx,
                    bin_iin=bin_raw,
                    name=name,
                    status="DUPLICATE",
                )
            )
            continue

        seen_in_file.add(bin_raw)
        if not dry_run:
            db.add(
                Counterparty(
                    type=cp_type,
                    name=name,
                    bin_iin=bin_raw,
                    phone=phone,
                    email=email,
                    legal_address=address,
                    created_by=actor.id,
                )
            )
            imported += 1
            results.append(
                ExcelImportRowResult(
                    row_number=idx,
                    bin_iin=bin_raw,
                    name=name,
                    status="IMPORTED",
                )
            )
        else:
            imported += 1
            results.append(
                ExcelImportRowResult(
                    row_number=idx,
                    bin_iin=bin_raw,
                    name=name,
                    status="READY",
                )
            )

    if not dry_run and imported > 0:
        await record_audit(
            db,
            action="COUNTERPARTY_IMPORT_EXCEL",
            entity_type="counterparty",
            entity_id="bulk",
            user_id=actor.id,
            request=request,
            details={"imported": imported, "duplicates": duplicates, "invalid": invalid},
        )
        await db.commit()

    return ExcelImportResult(
        dry_run=dry_run,
        total_rows=len(results),
        imported_count=imported,
        duplicate_count=duplicates,
        invalid_count=invalid,
        rows=results,
    )


async def list_objects(
    db: AsyncSession, *, counterparty_id: UUID | None = None
) -> list[TreatmentObject]:
    stmt = select(TreatmentObject).where(TreatmentObject.deleted_at.is_(None))
    if counterparty_id:
        stmt = stmt.where(TreatmentObject.counterparty_id == counterparty_id)
    res = await db.execute(stmt.order_by(TreatmentObject.created_at.desc()))
    return list(res.scalars().all())


async def create_object(
    db: AsyncSession, *, data: TreatmentObjectCreate, actor: User
) -> TreatmentObject:
    await get_counterparty(db, data.counterparty_id)
    obj = TreatmentObject(**data.model_dump())
    db.add(obj)
    await db.flush()
    await record_audit(
        db,
        action="OBJECT_CREATE",
        entity_type="treatment_object",
        entity_id=obj.id,
        user_id=actor.id,
        details={"name": obj.name, "area_sqm": str(obj.area_sqm)},
    )
    await db.commit()
    await db.refresh(obj)
    return obj


async def update_object(
    db: AsyncSession, *, object_id: UUID, data: TreatmentObjectUpdate
) -> TreatmentObject:
    res = await db.execute(
        select(TreatmentObject).where(
            TreatmentObject.id == object_id, TreatmentObject.deleted_at.is_(None)
        )
    )
    obj = res.scalar_one_or_none()
    if obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Object not found")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(obj, k, v)
    await db.commit()
    await db.refresh(obj)
    return obj


async def _generate_deal_number(db: AsyncSession) -> str:
    return await next_sequence_number(db, scope="deal", prefix="AG")


async def list_deals(
    db: AsyncSession, *, stage: str | None = None, manager_id: UUID | None = None
) -> list[Deal]:
    stmt = select(Deal).where(Deal.deleted_at.is_(None))
    if stage:
        stmt = stmt.where(Deal.stage == stage)
    if manager_id:
        stmt = stmt.where(Deal.manager_id == manager_id)
    res = await db.execute(stmt.order_by(Deal.updated_at.desc()))
    return list(res.scalars().all())


async def get_deal(db: AsyncSession, deal_id: UUID) -> Deal:
    res = await db.execute(
        select(Deal).where(Deal.id == deal_id, Deal.deleted_at.is_(None))
    )
    deal = res.scalar_one_or_none()
    if deal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deal not found")
    return deal


async def create_deal(
    db: AsyncSession,
    *,
    data: DealCreate,
    actor: User,
    request: Request | None = None,
) -> Deal:
    await get_counterparty(db, data.counterparty_id)
    deal_number = await _generate_deal_number(db)
    deal = Deal(
        deal_number=deal_number,
        title=data.title,
        counterparty_id=data.counterparty_id,
        manager_id=data.manager_id or actor.id,
        stage="NEW",
        budget_kzt=data.budget_kzt,
        lead_source=data.lead_source,
        expected_close_date=data.expected_close_date,
    )
    db.add(deal)
    await db.flush()

    unique_object_ids = list(dict.fromkeys(data.object_ids))
    if unique_object_ids:
        found_objs = (
            await db.execute(
                select(TreatmentObject.id, TreatmentObject.counterparty_id).where(
                    TreatmentObject.id.in_(unique_object_ids),
                    TreatmentObject.deleted_at.is_(None),
                )
            )
        ).all()
        found_map = {row[0]: row[1] for row in found_objs}
        if len(found_map) != len(unique_object_ids) or any(
            cp_id != data.counterparty_id for cp_id in found_map.values()
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="All deal objects must exist and belong to the deal counterparty",
            )
    for oid in unique_object_ids:
        db.add(DealObject(deal_id=deal.id, object_id=oid))

    db.add(
        DealStageHistory(
            deal_id=deal.id,
            from_stage=None,
            to_stage="NEW",
            changed_by=actor.id,
            comment="Deal created",
        )
    )
    await record_audit(
        db,
        action="DEAL_CREATE",
        entity_type="deal",
        entity_id=deal.id,
        user_id=actor.id,
        request=request,
        details={"deal_number": deal.deal_number, "budget_kzt": str(deal.budget_kzt)},
    )
    deal_id = deal.id
    await db.commit()
    db.expire(deal)
    return await get_deal(db, deal_id)


async def update_deal(db: AsyncSession, *, deal_id: UUID, data: DealUpdate) -> Deal:
    deal = await get_deal(db, deal_id)
    updates = data.model_dump(exclude_unset=True)
    object_ids = updates.pop("object_ids", None)
    for k, v in updates.items():
        setattr(deal, k, v)
    if object_ids is not None:
        await db.execute(delete(DealObject).where(DealObject.deal_id == deal.id))
        for oid in object_ids:
            db.add(DealObject(deal_id=deal.id, object_id=oid))
    deal_id = deal.id
    await db.commit()
    db.expire(deal)
    return await get_deal(db, deal_id)


async def move_deal_stage(
    db: AsyncSession,
    *,
    deal_id: UUID,
    data: DealMoveStage,
    actor: User,
    request: Request | None = None,
) -> Deal:
    deal = await get_deal(db, deal_id)
    if data.to_stage == "LOST" and not (data.loss_reason or data.comment):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="loss_reason is required when moving deal to LOST",
        )

    old_stage = deal.stage
    deal.stage = data.to_stage
    if data.loss_reason:
        deal.loss_reason = data.loss_reason

    db.add(
        DealStageHistory(
            deal_id=deal.id,
            from_stage=old_stage,
            to_stage=data.to_stage,
            changed_by=actor.id,
            comment=data.comment or data.loss_reason,
        )
    )
    await record_audit(
        db,
        action="DEAL_STAGE_CHANGE",
        entity_type="deal",
        entity_id=deal.id,
        user_id=actor.id,
        request=request,
        details={"from_stage": old_stage, "to_stage": data.to_stage},
    )
    deal_id = deal.id
    await db.commit()
    db.expire(deal)
    return await get_deal(db, deal_id)


async def list_schedules(
    db: AsyncSession,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    status_filter: str | None = None,
) -> list[TreatmentSchedule]:
    stmt = select(TreatmentSchedule)
    if date_from:
        stmt = stmt.where(TreatmentSchedule.planned_date >= date_from)
    if date_to:
        stmt = stmt.where(TreatmentSchedule.planned_date <= date_to)
    if status_filter:
        stmt = stmt.where(TreatmentSchedule.status == status_filter)
    res = await db.execute(stmt.order_by(TreatmentSchedule.planned_date.asc()))
    return list(res.scalars().all())


async def create_schedule(
    db: AsyncSession, *, data: TreatmentScheduleCreate, actor: User
) -> TreatmentSchedule:
    schedule = TreatmentSchedule(**data.model_dump(), created_by=actor.id)
    db.add(schedule)
    await db.commit()
    await db.refresh(schedule)
    return schedule


async def update_schedule(
    db: AsyncSession,
    *,
    schedule_id: UUID,
    data: TreatmentScheduleUpdate,
    actor: User,
) -> TreatmentSchedule:
    res = await db.execute(select(TreatmentSchedule).where(TreatmentSchedule.id == schedule_id))
    sched = res.scalar_one_or_none()
    if sched is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Treatment schedule not found"
        )
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(sched, k, v)
    if data.status == "COMPLETED" and sched.completed_at is None:
        sched.completed_at = datetime.now(UTC)
        await record_audit(
            db,
            action="TREATMENT_COMPLETED",
            entity_type="treatment_schedule",
            entity_id=sched.id,
            user_id=actor.id,
            details={"object_id": str(sched.object_id)},
        )
    await db.commit()
    await db.refresh(sched)
    return sched
