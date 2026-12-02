"""File storage behind an interface; local FS now, S3-compatible later (CLAUDE.md §5)."""

from __future__ import annotations

import hashlib
import re
import shutil
from pathlib import Path
from typing import BinaryIO, Protocol

_SAFE = re.compile(r"[^A-Za-z0-9._-]")


class UploadTooLarge(Exception):
    """The stream exceeded max_bytes; the partial file has been removed."""


class Storage(Protocol):
    def save(self, key: str, fileobj: BinaryIO, max_bytes: int | None = None) -> tuple[str, str]:
        """Store the stream under key; return (uri, sha256). Raise UploadTooLarge past max_bytes."""

    def open(self, uri: str) -> BinaryIO: ...

    def delete_prefix(self, key: str) -> None: ...

    def local_path(self, uri: str) -> Path:
        """A readable local file for the uri (an S3 backend would download to a cache)."""

    def exists(self, key: str) -> bool: ...


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        parts = [_SAFE.sub("_", p) for p in key.split("/") if p not in ("", ".", "..")]
        if not parts:
            raise ValueError("empty storage key")
        path = (self.root.joinpath(*parts)).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("path escapes storage root")
        return path

    def save(self, key: str, fileobj: BinaryIO, max_bytes: int | None = None) -> tuple[str, str]:
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        h, total = hashlib.sha256(), 0
        try:
            with open(path, "wb") as out:
                while chunk := fileobj.read(1 << 20):
                    total += len(chunk)
                    if max_bytes is not None and total > max_bytes:
                        raise UploadTooLarge
                    h.update(chunk)
                    out.write(chunk)
        except UploadTooLarge:
            path.unlink(missing_ok=True)
            raise
        return f"file://{path.relative_to(self.root).as_posix()}", h.hexdigest()

    def open(self, uri: str) -> BinaryIO:
        return open(self._resolve(uri.removeprefix("file://")), "rb")  # noqa: SIM115

    def delete_prefix(self, key: str) -> None:
        path = self._resolve(key)
        if path != self.root:
            shutil.rmtree(path, ignore_errors=True)

    def local_path(self, uri: str) -> Path:
        return self._resolve(uri.removeprefix("file://"))

    def exists(self, key: str) -> bool:
        return self._resolve(key).exists()
