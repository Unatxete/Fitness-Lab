import pytest
from fitlab_sdk.manifest import Manifest
from fitlab_sdk.worker import ModuleContext


class FakeBackend:
    def __init__(self):
        self.metrics = []

    def write_metric(self, **kw):
        self.metrics.append(kw)


@pytest.fixture
def manifest():
    return Manifest.model_validate(
        {
            "id": "demo",
            "name": "Demo",
            "version": "0.2.0",
            "metrics": [
                {"id": "mcv", "name": "MCV", "unit": "m/s", "better": "higher", "level": "rep"}
            ],
        }
    )


def test_write_metric_stamps_computed_by(manifest):
    b = FakeBackend()
    ModuleContext(manifest, b).write_metric("s1", "mcv", 0.52, provisional=True)
    assert b.metrics[0]["computed_by"] == "demo@0.2.0"
    assert b.metrics[0]["provisional"] is True


def test_undeclared_metric_rejected(manifest):
    with pytest.raises(ValueError):
        ModuleContext(manifest, FakeBackend()).write_metric("s1", "nope", 1.0)
