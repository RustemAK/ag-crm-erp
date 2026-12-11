from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.modules.auth.deps import require_permissions
from app.modules.auth.models import User
from app.modules.tasks.models import Task, TaskChecklistItem


class ChecklistItemIn(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    is_done: bool = False
    sort_order: int = 0


class ChecklistItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    is_done: bool
    sort_order: int


class TaskCreate(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    description: str | None = None
    priority: Literal["LOW", "MEDIUM", "HIGH", "URGENT"] = "MEDIUM"
    assignee_id: UUID | None = None
    due_at: datetime | None = None
    counterparty_id: UUID | None = None
    deal_id: UUID | None = None
    document_id: UUID | None = None
    checklist: list[ChecklistItemIn] = Field(default_factory=list)


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=300)
    description: str | None = None
    priority: Literal["LOW", "MEDIUM", "HIGH", "URGENT"] | None = None
    status: Literal["TODO", "IN_PROGRESS", "DONE", "CANCELLED"] | None = None
    assignee_id: UUID | None = None
    due_at: datetime | None = None


class ChecklistToggleRequest(BaseModel):
    item_id: UUID | None = None
    title: str | None = None
    is_done: bool | None = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    description: str | None
    priority: str
    status: str
    assignee_id: UUID
    creator_id: UUID
    due_at: datetime | None
    completed_at: datetime | None
    counterparty_id: UUID | None
    deal_id: UUID | None
    document_id: UUID | None
    checklist: list[ChecklistItemOut] = []
    created_at: datetime


router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_model=list[TaskOut])
async def list_tasks(
    status_filter: str | None = None,
    assignee_id: UUID | None = None,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("tasks.read")),
) -> list[TaskOut]:
    stmt = select(Task).where(Task.deleted_at.is_(None)).order_by(Task.created_at.desc())
    if "tasks.manage_all" not in actor.get_permission_codes():
        stmt = stmt.where((Task.assignee_id == actor.id) | (Task.creator_id == actor.id))
    elif assignee_id:
        stmt = stmt.where(Task.assignee_id == assignee_id)
    if status_filter:
        stmt = stmt.where(Task.status == status_filter)
    rows = (await db.execute(stmt)).scalars().all()
    return [TaskOut.model_validate(r) for r in rows]


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(
    body: TaskCreate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("tasks.write")),
) -> TaskOut:
    if (
        body.assignee_id is not None
        and body.assignee_id != actor.id
        and "tasks.manage_all" not in actor.get_permission_codes()
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only users with tasks.manage_all can assign tasks to other users",
        )
    task = Task(
        title=body.title,
        description=body.description,
        priority=body.priority,
        assignee_id=body.assignee_id or actor.id,
        creator_id=actor.id,
        due_at=body.due_at,
        counterparty_id=body.counterparty_id,
        deal_id=body.deal_id,
        document_id=body.document_id,
    )
    db.add(task)
    await db.flush()
    for idx, item in enumerate(body.checklist):
        db.add(
            TaskChecklistItem(
                task_id=task.id,
                title=item.title,
                is_done=item.is_done,
                sort_order=item.sort_order or idx,
            )
        )
    task_id = task.id
    await db.commit()
    res = await db.execute(select(Task).where(Task.id == task_id))
    return TaskOut.model_validate(res.scalar_one())


def _ensure_task_access(task: Task, actor: User) -> None:
    if "tasks.manage_all" in actor.get_permission_codes():
        return
    if task.assignee_id != actor.id and task.creator_id != actor.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only modify your own tasks",
        )


@router.patch("/{task_id}", response_model=TaskOut)
async def update_task(
    task_id: UUID,
    body: TaskUpdate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("tasks.write")),
) -> TaskOut:
    res = await db.execute(select(Task).where(Task.id == task_id, Task.deleted_at.is_(None)))
    task = res.scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    _ensure_task_access(task, actor)
    updates = body.model_dump(exclude_unset=True)
    if (
        "assignee_id" in updates
        and updates["assignee_id"] != task.assignee_id
        and updates["assignee_id"] != actor.id
        and "tasks.manage_all" not in actor.get_permission_codes()
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only users with tasks.manage_all can reassign tasks to other users",
        )
    for k, v in updates.items():
        setattr(task, k, v)
    if body.status == "DONE" and task.completed_at is None:
        task.completed_at = datetime.now(UTC)
    await db.commit()
    res2 = await db.execute(select(Task).where(Task.id == task_id))
    return TaskOut.model_validate(res2.scalar_one())


@router.post("/{task_id}/checklist", response_model=TaskOut)
async def update_task_checklist(
    task_id: UUID,
    body: ChecklistToggleRequest,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("tasks.write")),
) -> TaskOut:
    res = await db.execute(select(Task).where(Task.id == task_id, Task.deleted_at.is_(None)))
    task = res.scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    _ensure_task_access(task, actor)

    if body.item_id:
        item_res = await db.execute(
            select(TaskChecklistItem).where(
                TaskChecklistItem.id == body.item_id, TaskChecklistItem.task_id == task_id
            )
        )
        item = item_res.scalar_one_or_none()
        if item is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Checklist item not found")
        if body.is_done is not None:
            item.is_done = body.is_done
        if body.title is not None:
            item.title = body.title
    elif body.title:
        db.add(
            TaskChecklistItem(
                task_id=task.id,
                title=body.title,
                is_done=bool(body.is_done),
                sort_order=len(task.checklist),
            )
        )

    await db.commit()
    db.expire(task)
    res2 = await db.execute(select(Task).where(Task.id == task_id))
    return TaskOut.model_validate(res2.scalar_one())
