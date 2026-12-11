from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.redis import get_redis
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.modules.audit.service import get_client_ip, get_user_agent, record_audit
from app.modules.auth.deps import ensure_utc
from app.modules.auth.models import (
    Permission,
    Role,
    User,
    UserPermissionOverride,
    UserRole,
    UserSession,
)
from app.modules.auth.schemas import UserCreate, UserPermissionsUpdate, UserUpdate


async def _check_login_rate_limit(email: str, ip: str | None) -> None:
    redis = await get_redis()
    key = f"auth:rl:{(ip or 'unknown')}:{email.lower()}"
    count_raw = await redis.get(key)
    if count_raw is not None and int(count_raw) >= settings.MAX_FAILED_LOGIN_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
        )


async def _increment_login_rate_limit(email: str, ip: str | None) -> None:
    redis = await get_redis()
    key = f"auth:rl:{(ip or 'unknown')}:{email.lower()}"
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, settings.LOGIN_LOCKOUT_MINUTES * 60)


async def _clear_login_rate_limit(email: str, ip: str | None) -> None:
    redis = await get_redis()
    key = f"auth:rl:{(ip or 'unknown')}:{email.lower()}"
    await redis.delete(key)


async def authenticate_user(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    request: Request | None = None,
) -> tuple[str, str, User]:
    ip = get_client_ip(request)
    await _check_login_rate_limit(email, ip)

    res = await db.execute(
        select(User).where(
            func.lower(User.email) == email.lower(),
            User.deleted_at.is_(None),
        )
    )
    user = res.scalar_one_or_none()
    now = datetime.now(UTC)

    if user is None:
        await _increment_login_rate_limit(email, ip)
        await record_audit(
            db,
            action="LOGIN_FAILED",
            entity_type="auth",
            entity_id=email.lower(),
            actor_type="USER",
            request=request,
            details={"reason": "user_not_found"},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled",
        )

    locked_until = ensure_utc(user.locked_until)
    if locked_until is not None and locked_until > now:
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Account is temporarily locked due to failed login attempts",
        )

    if not verify_password(password, user.password_hash):
        user.failed_login_count = (user.failed_login_count or 0) + 1
        if user.failed_login_count >= settings.MAX_FAILED_LOGIN_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
        await _increment_login_rate_limit(email, ip)
        await record_audit(
            db,
            action="LOGIN_FAILED",
            entity_type="user",
            entity_id=user.id,
            user_id=user.id,
            request=request,
            details={"failed_login_count": user.failed_login_count},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    # Successful login
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    await _clear_login_rate_limit(email, ip)

    raw_refresh = generate_opaque_token(48)
    session = UserSession(
        user_id=user.id,
        refresh_token_hash=hash_token(raw_refresh),
        ip_address=ip,
        user_agent=get_user_agent(request),
        last_activity_at=now,
        expires_at=now + timedelta(days=settings.JWT_REFRESH_TTL_DAYS),
    )
    db.add(session)
    await db.flush()

    redis = await get_redis()
    await redis.set(
        f"session:activity:{session.id}",
        str(int(now.timestamp())),
        ex=settings.SESSION_IDLE_TIMEOUT_MINUTES * 60,
    )

    access_token = create_access_token(
        user_id=user.id,
        session_id=session.id,
        roles=user.get_role_codes(),
        permissions=user.get_permission_codes(),
    )

    await record_audit(
        db,
        action="LOGIN",
        entity_type="user",
        entity_id=user.id,
        user_id=user.id,
        request=request,
        details={"session_id": str(session.id)},
    )
    await db.commit()
    return access_token, raw_refresh, user


async def refresh_user_session(
    db: AsyncSession,
    *,
    raw_refresh_token: str | None,
    request: Request | None = None,
) -> tuple[str, str, User]:
    if not raw_refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token missing",
        )

    token_digest = hash_token(raw_refresh_token)
    res = await db.execute(
        select(UserSession).where(UserSession.refresh_token_hash == token_digest).with_for_update()
    )
    session = res.scalar_one_or_none()
    now = datetime.now(UTC)

    if (
        session is None
        or session.revoked_at is not None
        or ensure_utc(session.expires_at) <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    idle_limit = timedelta(minutes=settings.SESSION_IDLE_TIMEOUT_MINUTES)
    last_activity = ensure_utc(session.last_activity_at)
    if last_activity is not None and (now - last_activity) > idle_limit:
        session.revoked_at = now
        await record_audit(
            db,
            action="SESSION_IDLE_EXPIRED",
            entity_type="user_session",
            entity_id=session.id,
            user_id=session.user_id,
            request=request,
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired due to inactivity",
        )

    user_res = await db.execute(
        select(User).where(User.id == session.user_id, User.deleted_at.is_(None))
    )
    user = user_res.scalar_one_or_none()
    if user is None or not user.is_active:
        session.revoked_at = now
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive",
        )

    new_raw_refresh = generate_opaque_token(48)
    session.refresh_token_hash = hash_token(new_raw_refresh)
    session.last_activity_at = now

    redis = await get_redis()
    await redis.set(
        f"session:activity:{session.id}",
        str(int(now.timestamp())),
        ex=settings.SESSION_IDLE_TIMEOUT_MINUTES * 60,
    )

    access_token = create_access_token(
        user_id=user.id,
        session_id=session.id,
        roles=user.get_role_codes(),
        permissions=user.get_permission_codes(),
    )
    await db.commit()
    return access_token, new_raw_refresh, user


async def logout_user_session(
    db: AsyncSession,
    *,
    raw_refresh_token: str | None,
    current_user: User | None = None,
    request: Request | None = None,
) -> None:
    if not raw_refresh_token:
        return
    token_digest = hash_token(raw_refresh_token)
    res = await db.execute(
        select(UserSession).where(UserSession.refresh_token_hash == token_digest).with_for_update()
    )
    session = res.scalar_one_or_none()
    if session is not None and session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        redis = await get_redis()
        await redis.delete(f"session:activity:{session.id}")
        await record_audit(
            db,
            action="LOGOUT",
            entity_type="user",
            entity_id=session.user_id,
            user_id=current_user.id if current_user else session.user_id,
            request=request,
            details={"session_id": str(session.id)},
        )
        await db.commit()


async def create_telegram_link_code(user: User) -> tuple[str, int]:
    code = generate_opaque_token(16)
    ttl = 600
    redis = await get_redis()
    await redis.set(f"tg:link:{code}", str(user.id), ex=ttl)
    return code, ttl


async def _resolve_roles(db: AsyncSession, role_codes: list[str]) -> list[Role]:
    unique_codes = list(dict.fromkeys(role_codes))
    res = await db.execute(select(Role).where(Role.code.in_(unique_codes)))
    roles = list(res.scalars().all())
    found_codes = {r.code for r in roles}
    missing = [c for c in unique_codes if c not in found_codes]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown role codes: {', '.join(missing)}",
        )
    return roles


async def list_users(db: AsyncSession) -> list[User]:
    res = await db.execute(
        select(User)
        .where(User.deleted_at.is_(None))
        .order_by(User.created_at.desc())
    )
    return list(res.scalars().all())


async def get_user_by_id(db: AsyncSession, user_id: UUID) -> User:
    res = await db.execute(
        select(User).where(User.id == user_id, User.deleted_at.is_(None))
    )
    user = res.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


async def create_user(
    db: AsyncSession,
    *,
    data: UserCreate,
    actor: User,
    request: Request | None = None,
) -> User:
    existing = await db.execute(
        select(User).where(
            func.lower(User.email) == data.email.lower(),
            User.deleted_at.is_(None),
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User with this email already exists",
        )

    if data.iin:
        existing_iin = await db.execute(
            select(User).where(User.iin == data.iin, User.deleted_at.is_(None))
        )
        if existing_iin.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="User with this IIN already exists",
            )

    if "ADMIN" in data.role_codes and "ADMIN" not in actor.get_role_codes():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only ADMIN can assign ADMIN role",
        )
    roles = await _resolve_roles(db, data.role_codes)

    user = User(
        email=data.email.lower(),
        password_hash=hash_password(data.password),
        full_name=data.full_name,
        iin=data.iin,
        phone=data.phone,
        preferred_lang=data.preferred_lang,
        is_active=data.is_active,
    )
    db.add(user)
    await db.flush()

    for role in roles:
        db.add(UserRole(user_id=user.id, role_id=role.id, assigned_by=actor.id))
    await db.flush()

    await db.refresh(user)
    await record_audit(
        db,
        action="USER_CREATE",
        entity_type="user",
        entity_id=user.id,
        user_id=actor.id,
        request=request,
        details={"email": user.email, "roles": [r.code for r in roles]},
    )
    await db.commit()
    await db.refresh(user)
    return user


async def update_user(
    db: AsyncSession,
    *,
    user_id: UUID,
    data: UserUpdate,
    actor: User,
    request: Request | None = None,
) -> User:
    user = await get_user_by_id(db, user_id)
    changes: dict[str, object] = {}

    if data.full_name is not None:
        user.full_name = data.full_name
        changes["full_name"] = data.full_name
    if data.iin is not None:
        if data.iin:
            existing_iin = await db.execute(
                select(User).where(
                    User.iin == data.iin,
                    User.id != user.id,
                    User.deleted_at.is_(None),
                )
            )
            if existing_iin.scalar_one_or_none() is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="User with this IIN already exists",
                )
        user.iin = data.iin or None
        changes["iin"] = user.iin
    if data.phone is not None:
        user.phone = data.phone
        changes["phone"] = data.phone
    if data.preferred_lang is not None:
        user.preferred_lang = data.preferred_lang
        changes["preferred_lang"] = data.preferred_lang
    if data.is_active is not None:
        if user.id == actor.id and data.is_active is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot deactivate your own account",
            )
        user.is_active = data.is_active
        changes["is_active"] = data.is_active
    if data.password is not None:
        user.password_hash = hash_password(data.password)
        changes["password_changed"] = True

    if data.role_codes is not None:
        actor_roles = set(actor.get_role_codes())
        target_roles = set(user.get_role_codes())
        if ("ADMIN" in data.role_codes or "ADMIN" in target_roles) and "ADMIN" not in actor_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only ADMIN can assign or modify ADMIN role",
            )
        if user.id == actor.id and "ADMIN" not in data.role_codes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot remove ADMIN role from your own account",
            )
        roles = await _resolve_roles(db, data.role_codes)
        await db.execute(delete(UserRole).where(UserRole.user_id == user.id))
        await db.flush()
        for role in roles:
            db.add(UserRole(user_id=user.id, role_id=role.id, assigned_by=actor.id))
        changes["roles"] = [r.code for r in roles]

    if data.password is not None or data.role_codes is not None or data.is_active is False:
        now = datetime.now(UTC)
        sessions_res = await db.execute(
            select(UserSession).where(
                UserSession.user_id == user.id, UserSession.revoked_at.is_(None)
            )
        )
        redis = await get_redis()
        for active_sess in sessions_res.scalars().all():
            active_sess.revoked_at = now
            await redis.delete(f"session:activity:{active_sess.id}")

    await db.flush()
    await record_audit(
        db,
        action="USER_UPDATE",
        entity_type="user",
        entity_id=user.id,
        user_id=actor.id,
        request=request,
        details=changes,
    )
    await db.commit()
    db.expire(user)
    return await get_user_by_id(db, user_id)


async def update_user_permissions(
    db: AsyncSession,
    *,
    user_id: UUID,
    data: UserPermissionsUpdate,
    actor: User,
    request: Request | None = None,
) -> User:
    user = await get_user_by_id(db, user_id)
    if user.id == actor.id and any(
        ov.permission_code in {"users.read", "users.write"} and ov.effect == "DENY"
        for ov in data.overrides
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot deny users.read or users.write for your own account",
        )

    codes = list({ov.permission_code for ov in data.overrides})
    perms_by_code: dict[str, Permission] = {}
    if codes:
        res = await db.execute(select(Permission).where(Permission.code.in_(codes)))
        perms = list(res.scalars().all())
        perms_by_code = {p.code: p for p in perms}
        missing = [c for c in codes if c not in perms_by_code]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown permission codes: {', '.join(missing)}",
            )

    await db.execute(
        delete(UserPermissionOverride).where(UserPermissionOverride.user_id == user.id)
    )
    await db.flush()

    seen: set[str] = set()
    for ov in data.overrides:
        if ov.permission_code in seen:
            continue
        seen.add(ov.permission_code)
        perm = perms_by_code[ov.permission_code]
        db.add(
            UserPermissionOverride(
                user_id=user.id,
                permission_id=perm.id,
                effect=ov.effect,
                assigned_by=actor.id,
            )
        )

    if user.id != actor.id:
        now = datetime.now(UTC)
        sessions_res = await db.execute(
            select(UserSession).where(
                UserSession.user_id == user.id, UserSession.revoked_at.is_(None)
            )
        )
        redis = await get_redis()
        for active_sess in sessions_res.scalars().all():
            active_sess.revoked_at = now
            await redis.delete(f"session:activity:{active_sess.id}")

    await db.flush()
    await record_audit(
        db,
        action="USER_PERMISSIONS_UPDATE",
        entity_type="user",
        entity_id=user.id,
        user_id=actor.id,
        request=request,
        details={
            "overrides": [
                {"permission_code": ov.permission_code, "effect": ov.effect}
                for ov in data.overrides
            ]
        },
    )
    await db.commit()
    db.expire(user)
    return await get_user_by_id(db, user_id)
