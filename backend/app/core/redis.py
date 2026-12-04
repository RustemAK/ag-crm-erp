import time
from typing import Any

from redis.asyncio import Redis

from app.core.config import settings


class InMemoryCache:
    """Fallback cache when Redis is unavailable (e.g., local tests)."""

    def __init__(self) -> None:
        self._store: dict[str, tuple[str, float | None]] = {}

    async def get(self, key: str) -> str | None:
        item = self._store.get(key)
        if not item:
            return None
        val, expires_at = item
        if expires_at is not None and time.time() > expires_at:
            self._store.pop(key, None)
            return None
        return val

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        expires_at = time.time() + ex if ex is not None else None
        self._store[key] = (value, expires_at)

    async def delete(self, key: str) -> None:
        self._store.pop(key, None)

    async def incr(self, key: str) -> int:
        cur = await self.get(key)
        new_val = (int(cur) if cur is not None else 0) + 1
        existing = self._store.get(key)
        expires_at = existing[1] if existing else None
        self._store[key] = (str(new_val), expires_at)
        return new_val

    async def expire(self, key: str, seconds: int) -> None:
        existing = self._store.get(key)
        if existing:
            self._store[key] = (existing[0], time.time() + seconds)

    async def ping(self) -> bool:
        return True

    async def aclose(self) -> None:
        self._store.clear()


_redis_client: Redis | InMemoryCache | None = None


async def get_redis() -> Any:
    global _redis_client
    if _redis_client is not None:
        return _redis_client

    if settings.REDIS_URL.startswith("memory://"):
        if not settings.is_dev_or_test:
            raise RuntimeError("memory:// Redis fallback is forbidden outside development/test")
        _redis_client = InMemoryCache()
        return _redis_client

    client = Redis.from_url(settings.REDIS_URL, decode_responses=True)
    try:
        await client.ping()
        _redis_client = client
    except Exception:
        await client.aclose()
        if not settings.is_dev_or_test:
            raise
        _redis_client = InMemoryCache()
    return _redis_client


def set_redis_client(client: Any) -> None:
    global _redis_client
    _redis_client = client
