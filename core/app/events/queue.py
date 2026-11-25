"""EventBus on Dramatiq: one queue per module, routed by manifest `subscribes`."""

from __future__ import annotations

import logging

import dramatiq
from fitlab_sdk.events import LabEvent

from app.modules.registry import ModuleRegistry

log = logging.getLogger(__name__)
ACTOR_NAME = "module_event"


class DramatiqBus:
    def __init__(self, broker: dramatiq.Broker, registry: ModuleRegistry) -> None:
        self._broker, self._registry = broker, registry

    def emit(self, event: LabEvent) -> None:
        for module_id in self._registry.subscribers(event.name):
            self._broker.declare_queue(module_id)
            msg = dramatiq.Message(
                queue_name=module_id,  # worker-<module> consumes only its own queue
                actor_name=ACTOR_NAME,
                args=(),
                kwargs={"module_id": module_id, "event": event.model_dump(mode="json")},
                options={},
            )
            self._broker.enqueue(msg)
            log.info("queued %s for %s", event.name, module_id)
