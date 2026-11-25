"""Module worker interface (CLAUDE.md §7.2)."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from fitlab_sdk.events import LabEvent
from fitlab_sdk.manifest import Manifest


class ModuleContext:
    """The only way a module reads/writes lab data.

    Concrete storage is injected (`backend`) so the SDK never imports the core.
    Every write is stamped with ``computed_by = "<id>@<version>"``.
    """

    def __init__(self, manifest: Manifest, backend: Any) -> None:
        self.manifest = manifest
        self._backend = backend

    @property
    def computed_by(self) -> str:
        return self.manifest.computed_by

    def write_metric(
        self,
        session_id: str,
        metric_id: str,
        value: float,
        *,
        trial_id: str | None = None,
        rep_id: str | None = None,
        provisional: bool = False,
    ) -> None:
        if metric_id not in {m.id for m in self.manifest.metrics}:
            raise ValueError(f"metric {metric_id!r} not declared in manifest {self.manifest.id}")
        self._backend.write_metric(
            session_id=session_id,
            trial_id=trial_id,
            rep_id=rep_id,
            module_id=self.manifest.id,
            metric_id=metric_id,
            value=value,
            provisional=provisional,
            computed_by=self.computed_by,
        )

    def write_timeseries(
        self, session_id: str, device_id: str, channel: str, ts_ns: list[int], values: list[float]
    ) -> None:
        self._backend.write_timeseries(session_id, device_id, channel, ts_ns, values)

    def save_artifact(self, session_id: str, kind: str, path: str, **meta: Any) -> str:
        return self._backend.save_artifact(
            session_id, kind, path, computed_by=self.computed_by, **meta
        )

    def get_media(self, media_id: str) -> Any:
        return self._backend.get_media(media_id)

    def get_calibration(self, device_id: str, kind: str) -> Any:
        return self._backend.get_calibration(device_id, kind)


@runtime_checkable
class ModuleWorker(Protocol):
    manifest: Manifest

    def handle(self, event: LabEvent, ctx: ModuleContext) -> None:
        """Process an event the module subscribed to."""
