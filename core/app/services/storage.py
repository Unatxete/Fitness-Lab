"""File storage behind an interface; local FS now, S3-compatible later (CLAUDE.md §5)."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import BinaryIO, Protocol

_SAFE = re.compile(r"[^A-Za-z0-9._-]")


class Storage(Protocol):
    def save(self, key: str, fileobj: BinaryIO) -> tuple[str, str]:
        """Store the stream under key; return (uri, sha256)."""

    def open(self, uri: str) -> BinaryIO: ...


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

    def save(self, key: str, fileobj: BinaryIO) -> tuple[str, str]:
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        h = hashlib.sha256()
        with open(path, "wb") as out:
            while chunk := fileobj.read(1 << 20):
                h.update(chunk)
                out.write(chunk)
        return f"file://{path.relative_to(self.root).as_posix()}", h.hexdigest()

    def open(self, uri: str) -> BinaryIO:
        return open(self._resolve(uri.removeprefix("file://")), "rb")  # noqa: SIM115
