from datetime import UTC, date, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.modules.audit.service import record_audit
from app.modules.auth.deps import require_permissions
from app.modules.auth.models import User, UserSession
from app.modules.documents.models import Document
from app.modules.hr.models import (
    Brigade,
    BrigadeMember,
    Employee,
    EmployeeLeave,
    EmployeeMedicalRecord,
)

router = APIRouter(prefix="/hr", tags=["hr"])


class EmployeeCreate(BaseModel):
    user_id: UUID | None = None
    employee_category: Literal["OFFICE", "FIELD_WORKER"]
    full_name: str = Field(min_length=2, max_length=255)
    iin: str
    phone: str | None = None
    position: str = Field(min_length=2, max_length=150)
    hire_date: date

    @field_validator("iin")
    @classmethod
    def check_iin(cls, v: str) -> str:
        if len(v) != 12 or not v.isdigit():
            raise ValueError("IIN must be 12 digits")
        return v


class EmployeeUpdate(BaseModel):
    phone: str | None = None
    position: str | None = None
    status: Literal["ACTIVE", "ON_LEAVE", "DISMISSED"] | None = None
    dismissal_date: date | None = None


class EmployeeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID | None
    employee_category: str
    full_name: str
    iin: str
    phone: str | None
    position: str
    hire_date: date
    dismissal_date: date | None
    status: str


class BrigadeCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    leader_employee_id: UUID | None = None
    member_employee_ids: list[UUID] = Field(default_factory=list)


class BrigadeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    leader_employee_id: UUID | None
    is_active: bool
    member_ids: list[UUID] = []


class MedicalRecordCreate(BaseModel):
    employee_id: UUID
    record_type: Literal["SANITARY_BOOK", "MEDICAL_EXAM", "CHEMICAL_PERMIT", "SAFETY_BRIEFING"]
    document_number: str | None = None
    issued_date: date
    expiry_date: date
    notes: str | None = None


class MedicalRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    employee_id: UUID
    record_type: str
    document_number: str | None
    issued_date: date
    expiry_date: date
    expiry_status: str = "OK"


class LeaveCreate(BaseModel):
    employee_id: UUID
    leave_type: Literal["VACATION", "SICK_LEAVE", "BUSINESS_TRIP", "UNPAID"]
    start_date: date
    end_date: date
    order_doc_id: UUID | None = None
    notes: str | None = None


class LeaveOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    employee_id: UUID
    leave_type: str
    start_date: date
    end_date: date
    order_doc_id: UUID | None


def _med_traffic_light(expiry_date: date) -> str:
    today = date.today()
    if expiry_date < today:
        return "EXPIRED"
    if expiry_date <= today + timedelta(days=30):
        return "CRITICAL_30D"
    if expiry_date <= today + timedelta(days=60):
        return "WARNING_60D"
    return "OK"


@router.get("/employees", response_model=list[EmployeeOut])
async def list_employees(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("hr.read")),
) -> list[EmployeeOut]:
    rows = (
        await db.execute(
            select(Employee).where(Employee.deleted_at.is_(None)).order_by(Employee.full_name)
        )
    ).scalars().all()
    return [EmployeeOut.model_validate(r) for r in rows]


@router.post("/employees", response_model=EmployeeOut, status_code=status.HTTP_201_CREATED)
async def create_employee(
    body: EmployeeCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("hr.write")),
) -> EmployeeOut:
    dup = await db.execute(
        select(Employee).where(Employee.iin == body.iin, Employee.deleted_at.is_(None))
    )
    if dup.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Employee IIN already exists")
    emp = Employee(**body.model_dump())
    db.add(emp)
    await db.commit()
    await db.refresh(emp)
    return EmployeeOut.model_validate(emp)


@router.patch("/employees/{emp_id}", response_model=EmployeeOut)
async def update_employee(
    emp_id: UUID,
    body: EmployeeUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("hr.write")),
) -> EmployeeOut:
    emp = (
        await db.execute(
            select(Employee).where(Employee.id == emp_id, Employee.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if emp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    updates = body.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(emp, k, v)
    if emp.status == "DISMISSED" and emp.user_id is not None:
        linked_user = (
            await db.execute(select(User).where(User.id == emp.user_id))
        ).scalar_one_or_none()
        if linked_user is not None and linked_user.is_active:
            linked_user.is_active = False
            now = datetime.now(UTC)
            sessions = (
                await db.execute(
                    select(UserSession).where(
                        UserSession.user_id == linked_user.id,
                        UserSession.revoked_at.is_(None),
                    )
                )
            ).scalars().all()
            for sess in sessions:
                sess.revoked_at = now
    await record_audit(
        db,
        action="HR_EMPLOYEE_UPDATE",
        entity_type="employee",
        entity_id=emp.id,
        user_id=actor.id,
        request=request,
        details={"status": emp.status, "fields": sorted(updates.keys())},
    )
    await db.commit()
    await db.refresh(emp)
    return EmployeeOut.model_validate(emp)


async def _validate_employee_ids(db: AsyncSession, emp_ids: list[UUID]) -> list[UUID]:
    unique_ids = list(dict.fromkeys(emp_ids))
    if not unique_ids:
        return []
    found = (
        await db.execute(
            select(Employee.id).where(Employee.id.in_(unique_ids), Employee.deleted_at.is_(None))
        )
    ).scalars().all()
    if len(found) != len(unique_ids):
        missing = [str(eid) for eid in unique_ids if eid not in set(found)]
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown employee_ids: {', '.join(missing)}",
        )
    return unique_ids


@router.get("/brigades", response_model=list[BrigadeOut])
async def list_brigades(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("hr.read")),
) -> list[BrigadeOut]:
    brigades = (await db.execute(select(Brigade).order_by(Brigade.name))).scalars().all()
    members_rows = (await db.execute(select(BrigadeMember))).all()
    members_map: dict[UUID, list[UUID]] = {}
    for (bm,) in members_rows:
        members_map.setdefault(bm.brigade_id, []).append(bm.employee_id)

    out: list[BrigadeOut] = []
    for b in brigades:
        item = BrigadeOut.model_validate(b)
        item.member_ids = members_map.get(b.id, [])
        out.append(item)
    return out


@router.post("/brigades", response_model=BrigadeOut, status_code=status.HTTP_201_CREATED)
async def create_brigade(
    body: BrigadeCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("hr.write")),
) -> BrigadeOut:
    if body.leader_employee_id:
        await _validate_employee_ids(db, [body.leader_employee_id])
    member_ids = await _validate_employee_ids(db, body.member_employee_ids)

    brigade = Brigade(name=body.name, leader_employee_id=body.leader_employee_id)
    db.add(brigade)
    await db.flush()
    for emp_id in member_ids:
        db.add(BrigadeMember(brigade_id=brigade.id, employee_id=emp_id))
    await db.commit()
    await db.refresh(brigade)
    out = BrigadeOut.model_validate(brigade)
    out.member_ids = member_ids
    return out


@router.patch("/brigades/{brigade_id}/members", response_model=BrigadeOut)
async def set_brigade_members(
    brigade_id: UUID,
    member_employee_ids: list[UUID],
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("hr.write")),
) -> BrigadeOut:
    brigade = (await db.execute(select(Brigade).where(Brigade.id == brigade_id))).scalar_one_or_none()
    if brigade is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Brigade not found")
    member_ids = await _validate_employee_ids(db, member_employee_ids)
    await db.execute(delete(BrigadeMember).where(BrigadeMember.brigade_id == brigade_id))
    for emp_id in member_ids:
        db.add(BrigadeMember(brigade_id=brigade_id, employee_id=emp_id))
    await db.commit()
    out = BrigadeOut.model_validate(brigade)
    out.member_ids = member_ids
    return out


@router.get("/medical-records", response_model=list[MedicalRecordOut])
async def list_medical_records(
    employee_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("hr.read")),
) -> list[MedicalRecordOut]:
    stmt = select(EmployeeMedicalRecord).order_by(EmployeeMedicalRecord.expiry_date.asc())
    if employee_id:
        stmt = stmt.where(EmployeeMedicalRecord.employee_id == employee_id)
    rows = (await db.execute(stmt)).scalars().all()
    result = []
    for r in rows:
        item = MedicalRecordOut.model_validate(r)
        item.expiry_status = _med_traffic_light(r.expiry_date)
        result.append(item)
    return result


@router.post("/medical-records", response_model=MedicalRecordOut, status_code=status.HTTP_201_CREATED)
async def create_medical_record(
    body: MedicalRecordCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("hr.write")),
) -> MedicalRecordOut:
    rec = EmployeeMedicalRecord(**body.model_dump())
    db.add(rec)
    await db.commit()
    await db.refresh(rec)
    item = MedicalRecordOut.model_validate(rec)
    item.expiry_status = _med_traffic_light(rec.expiry_date)
    return item


@router.get("/leaves", response_model=list[LeaveOut])
async def list_leaves(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("hr.read")),
) -> list[LeaveOut]:
    rows = (await db.execute(select(EmployeeLeave).order_by(EmployeeLeave.start_date.desc()))).scalars().all()
    return [LeaveOut.model_validate(r) for r in rows]


@router.post("/leaves", response_model=LeaveOut, status_code=status.HTTP_201_CREATED)
async def create_leave(
    body: LeaveCreate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("hr.write")),
) -> LeaveOut:
    if body.end_date < body.start_date:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="end_date < start_date")
    await _validate_employee_ids(db, [body.employee_id])
    leave = EmployeeLeave(**body.model_dump(), created_by=actor.id)
    db.add(leave)
    await db.commit()
    await db.refresh(leave)
    return LeaveOut.model_validate(leave)


@router.post("/leaves/{leave_id}/attach-order", response_model=LeaveOut)
async def attach_leave_order(
    leave_id: UUID,
    order_doc_id: UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("hr.orders.sign")),
) -> LeaveOut:
    leave = (
        await db.execute(select(EmployeeLeave).where(EmployeeLeave.id == leave_id))
    ).scalar_one_or_none()
    if leave is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Leave not found")
    doc = (
        await db.execute(
            select(Document).where(Document.id == order_doc_id, Document.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order document not found")
    if doc.doc_type != "HR_ORDER":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Attached document must have doc_type HR_ORDER",
        )
    leave.order_doc_id = order_doc_id
    await record_audit(
        db,
        action="HR_LEAVE_ORDER_ATTACHED",
        entity_type="employee_leave",
        entity_id=leave.id,
        user_id=actor.id,
        request=request,
        details={"order_doc_id": str(order_doc_id)},
    )
    await db.commit()
    await db.refresh(leave)
    return LeaveOut.model_validate(leave)
