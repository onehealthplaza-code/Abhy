"""Private object storage. Files are stored outside any public web root and are only served
through authorised, short-lived download tokens. The LocalStorage backend implements the same
interface an S3/GCS backend would (put/open/delete by key) so it can be swapped in production."""
from __future__ import annotations

import hashlib
import re
import secrets
from pathlib import Path
from typing import BinaryIO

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


def get_storage() -> LocalStorage:
    return LocalStorage()
