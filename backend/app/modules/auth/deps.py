from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.redis import get_redis
from app.core.security import decode_access_token
from app.modules.auth.models import User, UserSession

bearer_scheme = HTTPBearer(auto_error=False)


def ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type",
        )

    try:
        user_id = UUID(payload["sub"])
        session_id = UUID(payload["sid"])
    except (KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed token payload",
        )

    session_res = await db.execute(select(UserSession).where(UserSession.id == session_id))
    session = session_res.scalar_one_or_none()
    now = datetime.now(UTC)
    if (
        session is None
        or session.user_id != user_id
        or session.revoked_at is not None
        or ensure_utc(session.expires_at) <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is revoked or expired",
        )

    idle_limit = timedelta(minutes=settings.SESSION_IDLE_TIMEOUT_MINUTES)
    last_activity = ensure_utc(session.last_activity_at)
    if last_activity is not None and (now - last_activity) > idle_limit:
        session.revoked_at = now
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired due to inactivity",
        )

    redis = await get_redis()
    redis_key = f"session:activity:{session_id}"
    await redis.set(redis_key, str(int(now.timestamp())), ex=settings.SESSION_IDLE_TIMEOUT_MINUTES * 60)

    # Throttle DB last_activity_at updates to once per 60 seconds
    db_dirty = False
    if last_activity is None or (now - last_activity) >= timedelta(seconds=60):
        session.last_activity_at = now
        db_dirty = True

    user_res = await db.execute(
        select(User).where(User.id == user_id, User.deleted_at.is_(None))
    )
    user = user_res.scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or not found",
        )

    if db_dirty:
        await db.commit()
    return user


def require_permissions(*required_perms: str) -> Callable[[User], User]:
    async def _checker(current_user: User = Depends(get_current_user)) -> User:
        user_perms = set(current_user.get_permission_codes())
        missing = [p for p in required_perms if p not in user_perms]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permissions: {', '.join(missing)}",
            )
        return current_user

    return _checker


def require_any_permission(*allowed_perms: str) -> Callable[[User], User]:
    async def _checker(current_user: User = Depends(get_current_user)) -> User:
        user_perms = set(current_user.get_permission_codes())
        if not any(p in user_perms for p in allowed_perms):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return current_user

    return _checker
