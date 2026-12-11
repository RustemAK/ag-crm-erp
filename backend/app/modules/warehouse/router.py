from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.sequences import next_sequence_number
from app.modules.audit.service import record_audit
from app.modules.auth.deps import require_permissions
from app.modules.auth.models import User
from app.modules.warehouse.models import (
    Nomenclature,
    PurchaseRequest,
    PurchaseRequestItem,
    StockMovement,
    WarehouseBatch,
)
from app.modules.warehouse.schemas import (
    BatchCreate,
    BatchOut,
    NomenclatureCreate,
    NomenclatureOut,
    NomenclatureUpdate,
    PurchaseRequestCreate,
    PurchaseRequestOut,
    StockIssueRequest,
    StockMovementOut,
    StockWriteOffRequest,
)

router = APIRouter(tags=["warehouse"])


def _expiry_traffic_light(expiry_date: date | None) -> str:
    if expiry_date is None:
        return "OK"
    today = date.today()
    if expiry_date < today:
        return "EXPIRED"
    if expiry_date <= today + timedelta(days=30):
        return "CRITICAL_30D"
    if expiry_date <= today + timedelta(days=60):
        return "WARNING_60D"
    return "OK"


async def _deduct_fefo(
    db: AsyncSession,
    *,
    nomenclature_id: UUID,
    qty_base: Decimal,
    movement_type: str,
    actor: User,
    brigade_id: UUID | None = None,
    employee_id: UUID | None = None,
    treatment_schedule_id: UUID | None = None,
    comment: str | None = None,
) -> list[StockMovement]:
    stmt = select(WarehouseBatch).where(
        WarehouseBatch.nomenclature_id == nomenclature_id,
        WarehouseBatch.current_qty_base > 0,
    )
    if movement_type == "WRITE_OFF_EXPIRED":
        stmt = stmt.where(
            WarehouseBatch.expiry_date.is_not(None),
            WarehouseBatch.expiry_date < date.today(),
        )
    else:
        stmt = stmt.where(
            WarehouseBatch.expiry_date.is_(None) | (WarehouseBatch.expiry_date >= date.today())
        )
    batches_res = await db.execute(
        stmt.order_by(
            WarehouseBatch.expiry_date.asc().nulls_last(), WarehouseBatch.received_at.asc()
        ).with_for_update()
    )
    batches = list(batches_res.scalars().all())
    available = sum((Decimal(b.current_qty_base) for b in batches), Decimal("0"))
    if available < qty_base:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Insufficient non-expired stock: available {available}, requested {qty_base}",
        )

    remaining = qty_base
    movements: list[StockMovement] = []
    for batch in batches:
        if remaining <= 0:
            break
        take = min(Decimal(batch.current_qty_base), remaining)
        batch.current_qty_base = Decimal(batch.current_qty_base) - take
        remaining -= take
        mv = StockMovement(
            movement_type=movement_type,
            nomenclature_id=nomenclature_id,
            batch_id=batch.id,
            qty_base=-take,
            brigade_id=brigade_id,
            employee_id=employee_id,
            treatment_schedule_id=treatment_schedule_id,
            comment=comment,
            created_by=actor.id,
        )
        db.add(mv)
        movements.append(mv)

    # Auto-trigger purchase request if below min_stock_base (skip if an open request already exists)
    nom = (
        await db.execute(select(Nomenclature).where(Nomenclature.id == nomenclature_id))
    ).scalar_one()
    new_total = available - qty_base
    if movement_type != "WRITE_OFF_EXPIRED" and nom.min_stock_base > 0 and new_total < nom.min_stock_base:
        existing_open_pr = (
            await db.execute(
                select(PurchaseRequest.id)
                .join(PurchaseRequestItem, PurchaseRequestItem.purchase_request_id == PurchaseRequest.id)
                .where(
                    PurchaseRequestItem.nomenclature_id == nom.id,
                    PurchaseRequest.status.in_(["DRAFT", "ON_APPROVAL"]),
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if existing_open_pr is None:
            pr_number = await next_sequence_number(db, scope="purchase_request", prefix="PR")
            pr = PurchaseRequest(
                request_number=pr_number,
                status="ON_APPROVAL",
                total_budget_kzt=Decimal("0"),
                trigger_type="AUTO_MIN_STOCK",
                justification=f"Автосигнал: остаток {nom.name} ({new_total} {nom.base_unit}) ниже минимума ({nom.min_stock_base})",
                created_by=actor.id,
            )
            db.add(pr)
            await db.flush()
            db.add(
                PurchaseRequestItem(
                    purchase_request_id=pr.id,
                    nomenclature_id=nom.id,
                    qty_base=max(nom.min_stock_base * 2 - new_total, nom.pack_to_base_ratio),
                )
            )

    await db.flush()
    return movements


@router.get("/warehouse/nomenclature", response_model=list[NomenclatureOut])
async def list_nomenclature(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("warehouse.read")),
) -> list[NomenclatureOut]:
    rows = (await db.execute(select(Nomenclature).order_by(Nomenclature.name))).scalars().all()
    return [NomenclatureOut.model_validate(r) for r in rows]


@router.post("/warehouse/nomenclature", response_model=NomenclatureOut, status_code=status.HTTP_201_CREATED)
async def create_nomenclature(
    body: NomenclatureCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("warehouse.write")),
) -> NomenclatureOut:
    dup = await db.execute(select(Nomenclature).where(Nomenclature.sku == body.sku))
    if dup.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="SKU already exists")
    nom = Nomenclature(**body.model_dump())
    db.add(nom)
    await db.commit()
    await db.refresh(nom)
    return NomenclatureOut.model_validate(nom)


@router.patch("/warehouse/nomenclature/{nom_id}", response_model=NomenclatureOut)
async def update_nomenclature(
    nom_id: UUID,
    body: NomenclatureUpdate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("warehouse.write")),
) -> NomenclatureOut:
    nom = (await db.execute(select(Nomenclature).where(Nomenclature.id == nom_id))).scalar_one_or_none()
    if nom is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nomenclature not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(nom, k, v)
    await db.commit()
    await db.refresh(nom)
    return NomenclatureOut.model_validate(nom)


@router.get("/warehouse/batches", response_model=list[BatchOut])
async def list_batches(
    nomenclature_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("warehouse.read")),
) -> list[BatchOut]:
    stmt = select(WarehouseBatch).order_by(WarehouseBatch.expiry_date.asc().nulls_last())
    if nomenclature_id:
        stmt = stmt.where(WarehouseBatch.nomenclature_id == nomenclature_id)
    rows = (await db.execute(stmt)).scalars().all()
    result = []
    for b in rows:
        out = BatchOut.model_validate(b)
        out.expiry_status = _expiry_traffic_light(b.expiry_date)
        result.append(out)
    return result


@router.post("/warehouse/batches", response_model=BatchOut, status_code=status.HTTP_201_CREATED)
async def receive_batch(
    body: BatchCreate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("warehouse.write")),
) -> BatchOut:
    nom = (
        await db.execute(select(Nomenclature).where(Nomenclature.id == body.nomenclature_id))
    ).scalar_one_or_none()
    if nom is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Nomenclature not found")

    if body.qty_base is not None:
        total_base = body.qty_base
    elif body.pack_qty is not None:
        total_base = body.pack_qty * Decimal(nom.pack_to_base_ratio)
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provide pack_qty or qty_base")

    batch = WarehouseBatch(
        nomenclature_id=nom.id,
        batch_number=body.batch_number,
        manufactured_date=body.manufactured_date,
        expiry_date=body.expiry_date,
        initial_qty_base=total_base,
        current_qty_base=total_base,
        unit_cost_kzt=body.unit_cost_kzt,
        supplier_id=body.supplier_id,
        created_by=actor.id,
    )
    db.add(batch)
    await db.flush()
    db.add(
        StockMovement(
            movement_type="RECEIPT",
            nomenclature_id=nom.id,
            batch_id=batch.id,
            qty_base=total_base,
            comment=f"Приход партии {body.batch_number}",
            created_by=actor.id,
        )
    )
    await db.commit()
    await db.refresh(batch)
    out = BatchOut.model_validate(batch)
    out.expiry_status = _expiry_traffic_light(batch.expiry_date)
    return out


@router.get("/warehouse/movements", response_model=list[StockMovementOut])
async def list_stock_movements(
    nomenclature_id: UUID | None = None,
    movement_type: str | None = None,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("warehouse.read")),
) -> list[StockMovementOut]:
    stmt = select(StockMovement).order_by(StockMovement.created_at.desc()).limit(200)
    if nomenclature_id:
        stmt = stmt.where(StockMovement.nomenclature_id == nomenclature_id)
    if movement_type:
        stmt = stmt.where(StockMovement.movement_type == movement_type)
    rows = (await db.execute(stmt)).scalars().all()
    return [StockMovementOut.model_validate(r) for r in rows]


@router.post("/warehouse/movements/issue", response_model=list[StockMovementOut])
async def issue_to_brigade(
    body: StockIssueRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("warehouse.write")),
) -> list[StockMovementOut]:
    mvs = await _deduct_fefo(
        db,
        nomenclature_id=body.nomenclature_id,
        qty_base=body.qty_base,
        movement_type="ISSUE_TO_BRIGADE",
        actor=actor,
        brigade_id=body.brigade_id,
        employee_id=body.employee_id,
        comment=body.comment,
    )
    await record_audit(
        db,
        action="STOCK_ISSUE",
        entity_type="nomenclature",
        entity_id=body.nomenclature_id,
        user_id=actor.id,
        request=request,
        details={"qty_base": str(body.qty_base), "brigade_id": str(body.brigade_id)},
    )
    await db.commit()
    return [StockMovementOut.model_validate(m) for m in mvs]


@router.post("/warehouse/movements/write-off", response_model=list[StockMovementOut])
async def write_off_stock(
    body: StockWriteOffRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("warehouse.write")),
) -> list[StockMovementOut]:
    mvs = await _deduct_fefo(
        db,
        nomenclature_id=body.nomenclature_id,
        qty_base=body.qty_base,
        movement_type=body.movement_type,
        actor=actor,
        treatment_schedule_id=body.treatment_schedule_id,
        comment=body.comment,
    )
    await record_audit(
        db,
        action="STOCK_WRITE_OFF",
        entity_type="nomenclature",
        entity_id=body.nomenclature_id,
        user_id=actor.id,
        request=request,
        details={"qty_base": str(body.qty_base), "movement_type": body.movement_type},
    )
    await db.commit()
    return [StockMovementOut.model_validate(m) for m in mvs]


@router.get("/purchase-requests", response_model=list[PurchaseRequestOut])
async def list_purchase_requests(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("warehouse.read")),
) -> list[PurchaseRequestOut]:
    rows = (
        await db.execute(select(PurchaseRequest).order_by(PurchaseRequest.created_at.desc()))
    ).scalars().all()
    return [PurchaseRequestOut.model_validate(r) for r in rows]


@router.post("/purchase-requests", response_model=PurchaseRequestOut, status_code=status.HTTP_201_CREATED)
async def create_purchase_request(
    body: PurchaseRequestCreate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("warehouse.purchase.create")),
) -> PurchaseRequestOut:
    pr_number = await next_sequence_number(db, scope="purchase_request", prefix="PR")
    budget = sum((i.estimated_price_kzt or Decimal("0") for i in body.items), Decimal("0"))
    pr = PurchaseRequest(
        request_number=pr_number,
        status="ON_APPROVAL",
        total_budget_kzt=budget,
        trigger_type="MANUAL",
        justification=body.justification,
        created_by=actor.id,
    )
    db.add(pr)
    await db.flush()
    for item in body.items:
        db.add(
            PurchaseRequestItem(
                purchase_request_id=pr.id,
                nomenclature_id=item.nomenclature_id,
                qty_base=item.qty_base,
                estimated_price_kzt=item.estimated_price_kzt,
            )
        )
    pr_id = pr.id
    await db.commit()
    res = await db.execute(select(PurchaseRequest).where(PurchaseRequest.id == pr_id))
    return PurchaseRequestOut.model_validate(res.scalar_one())


@router.post("/purchase-requests/{pr_id}/approve", response_model=PurchaseRequestOut)
async def approve_purchase_request(
    pr_id: UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("warehouse.purchase.approve")),
) -> PurchaseRequestOut:
    res = await db.execute(
        select(PurchaseRequest).where(PurchaseRequest.id == pr_id).with_for_update()
    )
    pr = res.scalar_one_or_none()
    if pr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase request not found")
    if pr.status != "ON_APPROVAL":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Purchase request must be ON_APPROVAL (current: {pr.status})",
        )
    pr.status = "APPROVED"
    pr.approved_by = actor.id
    pr.approved_at = datetime.now(UTC)
    await record_audit(
        db,
        action="PURCHASE_REQUEST_APPROVED",
        entity_type="purchase_request",
        entity_id=pr.id,
        user_id=actor.id,
        request=request,
        details={"request_number": pr.request_number},
    )
    await db.commit()
    res2 = await db.execute(select(PurchaseRequest).where(PurchaseRequest.id == pr_id))
    return PurchaseRequestOut.model_validate(res2.scalar_one())
