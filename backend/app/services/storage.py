"""Private object storage. Files are stored outside any public web root and are only served
through authorised, short-lived download tokens.

Backends (STORAGE_BACKEND):
- local: files under STORAGE_DIR, streamed by the API.
- s3:    a private S3 (or S3-compatible) bucket; after the API has authorised a request it answers with a
         redirect to a presigned URL valid for 60 seconds. The bucket itself must block public access.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import tempfile
from pathlib import Path
from typing import BinaryIO
from urllib.parse import quote

from fastapi.responses import FileResponse, RedirectResponse, Response

from ..config import get_settings

SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")

ALLOWED_EXTENSIONS = {
    ".pdf": "application/pdf",
    ".epub": "application/epub+zip",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".csv": "text/csv",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".zip": "application/zip",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".json": "application/json",
}


class StorageError(Exception):
    pass


def safe_filename(name: str) -> str:
    name = Path(name).name
    cleaned = SAFE_NAME.sub("_", name).strip("._") or "file"
    return cleaned[:150]


def mime_for(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise StorageError(f"File type {ext or '(none)'} is not allowed")
    return ALLOWED_EXTENSIONS[ext]


class LocalStorage:
    def __init__(self, root: Path | None = None):
        self.root = (root or get_settings().storage_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise StorageError("Invalid storage key")
        return path

    def put(self, prefix: str, filename: str, stream: BinaryIO, max_bytes: int) -> tuple[str, int, str]:
        key = f"{prefix}/{secrets.token_hex(8)}-{safe_filename(filename)}"
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        size = 0
        try:
            with path.open("wb") as out:
                while chunk := stream.read(1024 * 1024):
                    size += len(chunk)
                    if size > max_bytes:
                        raise StorageError("File exceeds the maximum upload size")
                    digest.update(chunk)
                    out.write(chunk)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        if size == 0:
            path.unlink(missing_ok=True)
            raise StorageError("File is empty")
        return key, size, digest.hexdigest()

    def path_for(self, key: str) -> Path:
        path = self._path(key)
        if not path.is_file():
            raise StorageError("File not found in storage")
        return path

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def response(self, key: str, media_type: str, filename: str | None = None, inline: bool = False,
                 headers: dict | None = None) -> Response:
        return FileResponse(self.path_for(key), media_type=media_type, filename=filename, headers=headers,
                            content_disposition_type="inline" if inline else "attachment")


def _validate_key(key: str) -> str:
    if not key or key.startswith("/") or ".." in key.split("/"):
        raise StorageError("Invalid storage key")
    return key


class S3Storage:
    PRESIGN_SECONDS = 60

    def __init__(self, client=None):
        s = get_settings()
        if not s.s3_bucket:
            raise StorageError("S3 storage selected but S3_BUCKET is not set")
        self.bucket = s.s3_bucket
        if client is None:
            import boto3  # credentials come from the standard AWS chain (env, instance/task role)

            client = boto3.client("s3", region_name=s.s3_region, endpoint_url=s.s3_endpoint_url)
        self.client = client

    def put(self, prefix: str, filename: str, stream: BinaryIO, max_bytes: int) -> tuple[str, int, str]:
        key = f"{prefix}/{secrets.token_hex(8)}-{safe_filename(filename)}"
        digest = hashlib.sha256()
        size = 0
        with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as buf:  # enforce the cap before uploading
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise StorageError("File exceeds the maximum upload size")
                digest.update(chunk)
                buf.write(chunk)
            if size == 0:
                raise StorageError("File is empty")
            buf.seek(0)
            self.client.upload_fileobj(buf, self.bucket, key, ExtraArgs={
                "ServerSideEncryption": "AES256", "ContentType": mime_for(filename),
                "Metadata": {"sha256": digest.hexdigest()}})
        return key, size, digest.hexdigest()

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=_validate_key(key))
            return True
        except Exception:  # botocore ClientError 404/403
            return False

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=_validate_key(key))

    def presigned_url(self, key: str, media_type: str, filename: str | None = None, inline: bool = False) -> str:
        if not self.exists(key):
            raise StorageError("File not found in storage")
        params = {"Bucket": self.bucket, "Key": key, "ResponseContentType": media_type}
        if filename:
            disp = "inline" if inline else "attachment"
            params["ResponseContentDisposition"] = f"{disp}; filename*=UTF-8''{quote(safe_filename(filename))}"
        return self.client.generate_presigned_url("get_object", Params=params, ExpiresIn=self.PRESIGN_SECONDS)

    def response(self, key: str, media_type: str, filename: str | None = None, inline: bool = False,
                 headers: dict | None = None) -> Response:
        url = self.presigned_url(key, media_type, filename, inline)
        return RedirectResponse(url, status_code=302, headers={"Cache-Control": "private, no-store", **(headers or {})})


_s3_singleton: S3Storage | None = None


def get_storage() -> LocalStorage | S3Storage:
    global _s3_singleton
    if get_settings().storage_backend == "s3":
        if _s3_singleton is None or _s3_singleton.bucket != get_settings().s3_bucket:
            _s3_singleton = S3Storage()
        return _s3_singleton
    return LocalStorage()


def reset_storage() -> None:
    global _s3_singleton
    _s3_singleton = None
