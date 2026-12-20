from __future__ import annotations

import asyncio
import secrets
import shutil
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.core.db import get_sessionmaker
from app.models import StoredFile


@dataclass
class StoredObject:
    key: str
    data: bytes
    mime: str
    user_id: str | None = None


class Storage(ABC):
    @abstractmethod
    async def put(self, key: str, data: bytes, mime: str, user_id: str | None = None) -> None: ...

    @abstractmethod
    async def get(self, key: str) -> StoredObject | None: ...

    @abstractmethod
    async def delete(self, key: str) -> None: ...

    @abstractmethod
    async def delete_user(self, user_id: str) -> None: ...


def new_storage_key(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in {".pdf", ".docx", ".zip", ".html", ".mhtml", ".csv", ".json", ".txt"}:
        suffix = ""
    return f"files/{secrets.token_hex(16)}{suffix}"


class LocalStorage(Storage):
    """Dev-only filesystem storage. Refused when ENV=production."""

    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not str(p).startswith(str(self.root)):
            raise ValueError("invalid storage key")
        return p

    async def put(self, key: str, data: bytes, mime: str, user_id: str | None = None) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(p.write_bytes, data)

    async def get(self, key: str) -> StoredObject | None:
        p = self._path(key)
        if not p.exists():
            return None
        data = await asyncio.to_thread(p.read_bytes)
        return StoredObject(key=key, data=data, mime="application/octet-stream", user_id=None)

    async def delete(self, key: str) -> None:
        p = self._path(key)
        if p.exists():
            await asyncio.to_thread(p.unlink)

    async def delete_user(self, user_id: str) -> None:
        return None


class PostgresStorage(Storage):
    """MVP production storage: bytes live in the `stored_files` table (TOAST-compressed)."""

    def __init__(self, session_factory=None):
        self._session_factory = session_factory or get_sessionmaker()

    async def put(self, key: str, data: bytes, mime: str, user_id: str | None = None) -> None:
        import hashlib
        import uuid

        async with self._session_factory() as session:
            row = await session.get(StoredFile, key)
            digest = hashlib.sha256(data).hexdigest()
            uid = uuid.UUID(user_id) if user_id else None
            if row is None:
                session.add(
                    StoredFile(key=key, user_id=uid, mime=mime, size=len(data), sha256=digest, data=data)
                )
            else:
                row.user_id = uid
                row.mime = mime
                row.size = len(data)
                row.sha256 = digest
                row.data = data
            await session.commit()

    async def get(self, key: str) -> StoredObject | None:
        async with self._session_factory() as session:
            row = await session.get(StoredFile, key)
            if row is None:
                return None
            return StoredObject(
                key=row.key,
                data=bytes(row.data),
                mime=row.mime,
                user_id=str(row.user_id) if row.user_id else None,
            )

    async def delete(self, key: str) -> None:
        async with self._session_factory() as session:
            row = await session.get(StoredFile, key)
            if row is not None:
                await session.delete(row)
                await session.commit()

    async def delete_user(self, user_id: str) -> None:
        import uuid

        async with self._session_factory() as session:
            rows = (
                await session.execute(
                    select(StoredFile).where(StoredFile.user_id == uuid.UUID(user_id))
                )
            ).scalars().all()
            for row in rows:
                await session.delete(row)
            await session.commit()


class S3Storage(Storage):
    """S3-compatible object storage (R2/S3) - upgrade path; requires boto3 + bucket config."""

    def __init__(self, client=None):
        if client is None:
            try:
                import boto3  # type: ignore
            except ImportError as exc:  # pragma: no cover
                raise RuntimeError("STORAGE_BACKEND=s3 requires the 's3' extra (boto3)") from exc
            if not settings.S3_BUCKET:
                raise RuntimeError("S3_BUCKET is required for STORAGE_BACKEND=s3")
            client = boto3.client(
                "s3",
                endpoint_url=settings.S3_ENDPOINT or None,
                aws_access_key_id=settings.S3_ACCESS_KEY_ID or None,
                aws_secret_access_key=settings.S3_SECRET_ACCESS_KEY or None,
            )
        self.client = client
        self.bucket = settings.S3_BUCKET or "jobpilot"

    async def put(self, key: str, data: bytes, mime: str, user_id: str | None = None) -> None:
        await asyncio.to_thread(
            self.client.put_object,
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=mime,
            Metadata={"user-id": user_id or ""},
        )

    async def get(self, key: str) -> StoredObject | None:
        try:
            obj = await asyncio.to_thread(self.client.get_object, Bucket=self.bucket, Key=key)
        except Exception:
            return None
        body = obj["Body"]
        data = await asyncio.to_thread(body.read)
        meta = obj.get("Metadata") or {}
        return StoredObject(
            key=key,
            data=data,
            mime=obj.get("ContentType", "application/octet-stream"),
            user_id=meta.get("user-id") or None,
        )

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self.client.delete_object, Bucket=self.bucket, Key=key)

    async def delete_user(self, user_id: str) -> None:
        prefix = "files/"
        resp = await asyncio.to_thread(self.client.list_objects_v2, Bucket=self.bucket, Prefix=prefix)
        for item in resp.get("Contents", []):
            obj = await self.get(item["Key"])
            if obj and obj.user_id == user_id:
                await self.delete(item["Key"])


_storage: Storage | None = None


def build_storage() -> Storage:
    backend = settings.STORAGE_BACKEND.lower()
    if backend == "local":
        if settings.is_production:
            raise RuntimeError("STORAGE_BACKEND=local is refused when ENV=production")
        return LocalStorage(settings.STORAGE_LOCAL_DIR)
    if backend == "postgres":
        return PostgresStorage()
    if backend == "s3":
        return S3Storage()
    raise RuntimeError(f"Unknown STORAGE_BACKEND={backend!r}")


def get_storage() -> Storage:
    global _storage
    if _storage is None:
        _storage = build_storage()
    return _storage


def reset_storage_cache() -> None:
    global _storage
    _storage = None


def clear_local_dir(path: str) -> None:  # pragma: no cover - dev helper
    shutil.rmtree(path, ignore_errors=True)
