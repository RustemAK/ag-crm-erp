from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.modules.auth.deps import get_current_user, require_permissions
from app.modules.auth.models import Permission, Role, User
from app.modules.auth.schemas import (
    LoginRequest,
    PermissionOut,
    RoleOut,
    TelegramLinkResponse,
    TokenResponse,
    UserCreate,
    UserListResponse,
    UserOut,
    UserPermissionsUpdate,
    UserPreferencesUpdate,
    UserUpdate,
)
from app.modules.auth.service import (
    authenticate_user,
    create_telegram_link_code,
    create_user,
    get_user_by_id,
    list_users,
    logout_user_session,
    refresh_user_session,
    update_user,
    update_user_permissions,
)

REFRESH_COOKIE_NAME = "ag_refresh_token"

auth_router = APIRouter(prefix="/auth", tags=["auth"])
users_router = APIRouter(tags=["users"])


def _set_refresh_cookie(response: Response, raw_refresh: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh,
        httponly=True,
        secure=settings.COOKIE_SECURE or settings.is_production,
        samesite=settings.COOKIE_SAMESITE,
        max_age=settings.JWT_REFRESH_TTL_DAYS * 86400,
        path="/api/v1/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/api/v1/auth")


@auth_router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    access_token, raw_refresh, user = await authenticate_user(
        db,
        email=body.email,
        password=body.password,
        request=request,
    )
    _set_refresh_cookie(response, raw_refresh)
    return TokenResponse(
        access_token=access_token,
        expires_in=settings.JWT_ACCESS_TTL_MINUTES * 60,
        user=UserOut.from_orm_user(user),
    )


@auth_router.post("/refresh", response_model=TokenResponse)
async def refresh(
    request: Request,
    response: Response,
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    access_token, new_refresh, user = await refresh_user_session(
        db,
        raw_refresh_token=refresh_cookie,
        request=request,
    )
    _set_refresh_cookie(response, new_refresh)
    return TokenResponse(
        access_token=access_token,
        expires_in=settings.JWT_ACCESS_TTL_MINUTES * 60,
        user=UserOut.from_orm_user(user),
    )


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    db: AsyncSession = Depends(get_db),
) -> None:
    await logout_user_session(db, raw_refresh_token=refresh_cookie, request=request)
    _clear_refresh_cookie(response)


@auth_router.get("/me", response_model=UserOut)
async def me(current_user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.from_orm_user(current_user)


@auth_router.patch("/me/preferences", response_model=UserOut)
async def update_my_preferences(
    body: UserPreferencesUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    current_user.preferred_lang = body.preferred_lang
    await db.commit()
    await db.refresh(current_user)
    return UserOut.from_orm_user(current_user)


@auth_router.post("/telegram-link", response_model=TelegramLinkResponse)
async def telegram_link(
    current_user: User = Depends(get_current_user),
) -> TelegramLinkResponse:
    code, ttl = await create_telegram_link_code(current_user)
    return TelegramLinkResponse(code=code, expires_in_seconds=ttl)


@users_router.get("/roles", response_model=list[RoleOut])
async def get_roles(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("users.read")),
) -> list[RoleOut]:
    res = await db.execute(select(Role).order_by(Role.code))
    return [RoleOut.from_orm_role(r) for r in res.scalars().all()]


@users_router.get("/permissions", response_model=list[PermissionOut])
async def get_permissions(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("users.read")),
) -> list[PermissionOut]:
    res = await db.execute(select(Permission).order_by(Permission.module, Permission.code))
    return [PermissionOut.model_validate(p) for p in res.scalars().all()]


@users_router.get("/users", response_model=UserListResponse)
async def get_users(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("users.read")),
) -> UserListResponse:
    users = await list_users(db)
    return UserListResponse(
        items=[UserOut.from_orm_user(u) for u in users],
        total=len(users),
    )


@users_router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user_endpoint(
    body: UserCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("users.write")),
) -> UserOut:
    user = await create_user(db, data=body, actor=actor, request=request)
    return UserOut.from_orm_user(user)


@users_router.get("/users/{user_id}", response_model=UserOut)
async def get_user_endpoint(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("users.read")),
) -> UserOut:
    user = await get_user_by_id(db, user_id)
    return UserOut.from_orm_user(user)


@users_router.patch("/users/{user_id}", response_model=UserOut)
async def update_user_endpoint(
    user_id: UUID,
    body: UserUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("users.write")),
) -> UserOut:
    user = await update_user(db, user_id=user_id, data=body, actor=actor, request=request)
    return UserOut.from_orm_user(user)


@users_router.put("/users/{user_id}/permissions", response_model=UserOut)
async def update_user_permissions_endpoint(
    user_id: UUID,
    body: UserPermissionsUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("users.write")),
) -> UserOut:
    user = await update_user_permissions(
        db, user_id=user_id, data=body, actor=actor, request=request
    )
    return UserOut.from_orm_user(user)
