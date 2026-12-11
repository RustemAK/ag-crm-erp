import asyncio
import hashlib
from io import BytesIO
from pathlib import Path
from typing import Protocol

from minio import Minio

from app.core.config import settings


class StorageBackend(Protocol):
    async def put_bytes(self, key: str, data: bytes, content_type: str = "application/pdf") -> str: ...
    async def get_bytes(self, key: str) -> bytes: ...


class LocalStorageBackend:
    """Local filesystem storage for development and automated tests."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or (Path(__file__).resolve().parents[2] / ".local_storage")
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str, *, create_parents: bool = False) -> Path:
        if "\\" in key or ":" in key or key.startswith("/"):
            normalized = key.lstrip("/").replace("\\", "/")
            if ":" in normalized or ".." in Path(normalized).parts:
                raise ValueError(f"Invalid storage key: {key}")
        else:
            normalized = key
        if ".." in Path(normalized).parts:
            raise ValueError(f"Invalid storage key: {key}")
        base_resolved = self.base_dir.resolve()
        target = (base_resolved / normalized).resolve()
        if not target.is_relative_to(base_resolved):
            raise ValueError(f"Storage path traversal blocked: {key}")
        if create_parents:
            target.parent.mkdir(parents=True, exist_ok=True)
        return target

    async def put_bytes(self, key: str, data: bytes, content_type: str = "application/pdf") -> str:
        target = self._resolve(key, create_parents=True)
        await asyncio.to_thread(target.write_bytes, data)
        return key

    async def get_bytes(self, key: str) -> bytes:
        target = self._resolve(key, create_parents=False)
        if not target.exists():
            raise FileNotFoundError(f"Object not found in local storage: {key}")
        return await asyncio.to_thread(target.read_bytes)


class MinioStorageBackend:
    def __init__(self) -> None:
        endpoint = settings.MINIO_ENDPOINT.replace("http://", "").replace("https://", "")
        secure = settings.MINIO_ENDPOINT.startswith("https://")
        self.bucket = settings.MINIO_BUCKET_DOCS
        self.client = Minio(
            endpoint,
            access_key=settings.MINIO_ROOT_USER,
            secret_key=settings.MINIO_ROOT_PASSWORD,
            secure=secure,
        )
        self._bucket_checked = False

    def _ensure_bucket_sync(self) -> None:
        if not self._bucket_checked:
            if not self.client.bucket_exists(self.bucket):
                self.client.make_bucket(self.bucket)
            self._bucket_checked = True

    def _put_sync(self, key: str, data: bytes, content_type: str) -> str:
        self._ensure_bucket_sync()
        self.client.put_object(
            self.bucket,
            key,
            BytesIO(data),
            length=len(data),
            content_type=content_type,
        )
        return key

    def _get_sync(self, key: str) -> bytes:
        self._ensure_bucket_sync()
        resp = self.client.get_object(self.bucket, key)
        try:
            return resp.read()
        finally:
            resp.close()
            resp.release_conn()

    async def put_bytes(self, key: str, data: bytes, content_type: str = "application/pdf") -> str:
        return await asyncio.to_thread(self._put_sync, key, data, content_type)

    async def get_bytes(self, key: str) -> bytes:
        return await asyncio.to_thread(self._get_sync, key)


_storage_instance: StorageBackend | None = None


def get_storage() -> StorageBackend:
    global _storage_instance
    if _storage_instance is not None:
        return _storage_instance

    if settings.MINIO_ENDPOINT.startswith("local://"):
        if not settings.is_dev_or_test:
            raise RuntimeError("local:// storage is forbidden outside development/test")
        _storage_instance = LocalStorageBackend()
        return _storage_instance

    try:
        backend = MinioStorageBackend()
        backend._ensure_bucket_sync()
        _storage_instance = backend
    except Exception:
        if not settings.is_dev_or_test:
            raise
        _storage_instance = LocalStorageBackend()
    return _storage_instance


def set_storage(storage: StorageBackend) -> None:
    global _storage_instance
    _storage_instance = storage


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
