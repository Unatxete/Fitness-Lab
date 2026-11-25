"""Load and validate every modules/*/manifest.yaml at startup (CLAUDE.md §7.2)."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from fitlab_sdk.manifest import Manifest, load_manifest
from sqlalchemy.orm import Session

from app.models import MetricDefinition

log = logging.getLogger(__name__)


class ModuleRegistry:
    def __init__(self) -> None:
        self._modules: dict[str, Manifest] = {}

    def load(self, modules_dir: Path) -> None:
        self._modules.clear()
        modules_dir = Path(modules_dir)
        if not modules_dir.is_dir() or not os.access(modules_dir, os.R_OK | os.X_OK):
            # glob() would silently return nothing (e.g. SELinux denying a bind mount)
            raise PermissionError(f"modules directory {modules_dir} is missing or not readable")
        for path in sorted(modules_dir.glob("*/manifest.yaml")):
            m = load_manifest(path)  # raises on invalid manifest: fail fast at startup
            if m.id in self._modules:
                raise ValueError(f"duplicate module id {m.id!r}")
            self._modules[m.id] = m
            log.info("module registered: %s", m.computed_by)
        self._require_any(modules_dir)

    def _require_any(self, modules_dir: Path) -> None:
        if not self._modules:
            raise RuntimeError(f"no module manifests found in {modules_dir}")

    def all(self) -> list[Manifest]:
        return list(self._modules.values())

    def get(self, module_id: str) -> Manifest | None:
        return self._modules.get(module_id)

    def has_protocol(self, module_id: str, protocol_id: str) -> bool:
        m = self.get(module_id)
        return m is not None and any(p.id == protocol_id for p in m.protocols)

    def subscribers(self, event_name: str) -> list[str]:
        return [m.id for m in self._modules.values() if event_name in m.subscribes]

    def sync_metric_definitions(self, db: Session) -> None:
        """Upsert metric definitions so modules need no new tables."""
        for m in self._modules.values():
            for md in m.metrics:
                key = f"{m.id}.{md.id}"
                row = db.get(MetricDefinition, key) or MetricDefinition(id=key, module_id=m.id)
                row.name, row.unit, row.better = md.name, md.unit, md.better
                row.level, row.description = md.level, md.description
                db.add(row)
        db.commit()
