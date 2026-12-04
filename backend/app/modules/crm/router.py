from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.uploads import MAX_EXCEL_BYTES, read_upload_limited, validate_excel_upload
from app.modules.auth.deps import require_any_permission, require_permissions
from app.modules.auth.models import User
from app.modules.crm.models import DealStageHistory
from app.modules.crm.schemas import (
    ContactCreate,
    ContactOut,
    CounterpartyCreate,
    CounterpartyOut,
    CounterpartyUpdate,
    DealCreate,
    DealMoveStage,
    DealOut,
    DealStageHistoryOut,
    DealUpdate,
    ExcelImportResult,
    TreatmentObjectCreate,
    TreatmentObjectOut,
    TreatmentObjectUpdate,
    TreatmentScheduleCreate,
    TreatmentScheduleOut,
    TreatmentScheduleUpdate,
)
from app.modules.crm.service import (
    add_counterparty_contact,
    create_counterparty,
    create_deal,
    create_object,
    create_schedule,
    get_counterparty,
    get_deal,
    import_counterparties_excel,
    list_counterparties,
    list_deals,
    list_objects,
    list_schedules,
    move_deal_stage,
    update_counterparty,
    update_deal,
    update_object,
    update_schedule,
)

router = APIRouter(tags=["crm"])


@router.get("/counterparties", response_model=dict)
async def get_counterparties_endpoint(
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("crm.counterparties.read")),
) -> dict:
    items, total = await list_counterparties(db, q=q, limit=limit, offset=offset)
    return {
        "items": [CounterpartyOut.model_validate(i) for i in items],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.post("/counterparties", response_model=CounterpartyOut, status_code=status.HTTP_201_CREATED)
async def create_counterparty_endpoint(
    body: CounterpartyCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("crm.counterparties.write")),
) -> CounterpartyOut:
    cp = await create_counterparty(db, data=body, actor=actor, request=request)
    return CounterpartyOut.model_validate(cp)


@router.get("/counterparties/{counterparty_id}", response_model=CounterpartyOut)
async def get_counterparty_endpoint(
    counterparty_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("crm.counterparties.read")),
) -> CounterpartyOut:
    cp = await get_counterparty(db, counterparty_id)
    return CounterpartyOut.model_validate(cp)


@router.patch("/counterparties/{counterparty_id}", response_model=CounterpartyOut)
async def update_counterparty_endpoint(
    counterparty_id: UUID,
    body: CounterpartyUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(
        require_any_permission(
            "crm.counterparties.write", "crm.counterparties.edit_requisites"
        )
    ),
) -> CounterpartyOut:
    cp = await update_counterparty(
        db, counterparty_id=counterparty_id, data=body, actor=actor, request=request
    )
    return CounterpartyOut.model_validate(cp)


@router.post(
    "/counterparties/{counterparty_id}/contacts",
    response_model=ContactOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_contact_endpoint(
    counterparty_id: UUID,
    body: ContactCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("crm.counterparties.write")),
) -> ContactOut:
    contact = await add_counterparty_contact(db, counterparty_id=counterparty_id, data=body)
    return ContactOut.model_validate(contact)


@router.post("/counterparties/import-excel", response_model=ExcelImportResult)
async def import_excel_endpoint(
    request: Request,
    file: UploadFile = File(...),
    dry_run: bool = Query(default=True),
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("crm.counterparties.write")),
) -> ExcelImportResult:
    content = await read_upload_limited(file, MAX_EXCEL_BYTES)
    validate_excel_upload(content, file.filename)
    return await import_counterparties_excel(
        db, content=content, dry_run=dry_run, actor=actor, request=request
    )


@router.get("/objects", response_model=list[TreatmentObjectOut])
async def get_objects_endpoint(
    counterparty_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("crm.counterparties.read")),
) -> list[TreatmentObjectOut]:
    objs = await list_objects(db, counterparty_id=counterparty_id)
    return [TreatmentObjectOut.model_validate(o) for o in objs]


@router.post("/objects", response_model=TreatmentObjectOut, status_code=status.HTTP_201_CREATED)
async def create_object_endpoint(
    body: TreatmentObjectCreate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("crm.counterparties.write")),
) -> TreatmentObjectOut:
    obj = await create_object(db, data=body, actor=actor)
    return TreatmentObjectOut.model_validate(obj)


@router.patch("/objects/{object_id}", response_model=TreatmentObjectOut)
async def update_object_endpoint(
    object_id: UUID,
    body: TreatmentObjectUpdate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("crm.counterparties.write")),
) -> TreatmentObjectOut:
    obj = await update_object(db, object_id=object_id, data=body)
    return TreatmentObjectOut.model_validate(obj)


@router.get("/deals", response_model=list[DealOut])
async def get_deals_endpoint(
    stage: str | None = Query(default=None),
    manager_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("crm.deals.read")),
) -> list[DealOut]:
    deals = await list_deals(db, stage=stage, manager_id=manager_id)
    return [DealOut.model_validate(d) for d in deals]


@router.post("/deals", response_model=DealOut, status_code=status.HTTP_201_CREATED)
async def create_deal_endpoint(
    body: DealCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("crm.deals.write")),
) -> DealOut:
    deal = await create_deal(db, data=body, actor=actor, request=request)
    return DealOut.model_validate(deal)


@router.get("/deals/{deal_id}", response_model=DealOut)
async def get_deal_endpoint(
    deal_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("crm.deals.read")),
) -> DealOut:
    deal = await get_deal(db, deal_id)
    return DealOut.model_validate(deal)


@router.patch("/deals/{deal_id}", response_model=DealOut)
async def update_deal_endpoint(
    deal_id: UUID,
    body: DealUpdate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("crm.deals.write")),
) -> DealOut:
    deal = await update_deal(db, deal_id=deal_id, data=body)
    return DealOut.model_validate(deal)


@router.post("/deals/{deal_id}/move-stage", response_model=DealOut)
async def move_deal_stage_endpoint(
    deal_id: UUID,
    body: DealMoveStage,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("crm.deals.write")),
) -> DealOut:
    deal = await move_deal_stage(db, deal_id=deal_id, data=body, actor=actor, request=request)
    return DealOut.model_validate(deal)


@router.get("/deals/{deal_id}/history", response_model=list[DealStageHistoryOut])
async def get_deal_history_endpoint(
    deal_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("crm.deals.read")),
) -> list[DealStageHistoryOut]:
    res = await db.execute(
        select(DealStageHistory)
        .where(DealStageHistory.deal_id == deal_id)
        .order_by(DealStageHistory.changed_at.desc(), DealStageHistory.id.desc())
    )
    return [DealStageHistoryOut.model_validate(h) for h in res.scalars().all()]


@router.get("/treatments/schedule", response_model=list[TreatmentScheduleOut])
async def get_schedules_endpoint(
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("crm.deals.read")),
) -> list[TreatmentScheduleOut]:
    rows = await list_schedules(db, date_from=date_from, date_to=date_to, status_filter=status_filter)
    return [TreatmentScheduleOut.model_validate(r) for r in rows]


@router.post(
    "/treatments/schedule",
    response_model=TreatmentScheduleOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_schedule_endpoint(
    body: TreatmentScheduleCreate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("crm.deals.write")),
) -> TreatmentScheduleOut:
    sched = await create_schedule(db, data=body, actor=actor)
    return TreatmentScheduleOut.model_validate(sched)


@router.patch("/treatments/schedule/{schedule_id}", response_model=TreatmentScheduleOut)
async def update_schedule_endpoint(
    schedule_id: UUID,
    body: TreatmentScheduleUpdate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("crm.deals.write")),
) -> TreatmentScheduleOut:
    sched = await update_schedule(db, schedule_id=schedule_id, data=body, actor=actor)
    return TreatmentScheduleOut.model_validate(sched)
