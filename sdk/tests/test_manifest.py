from pathlib import Path

import pytest
from fitlab_sdk.manifest import Manifest, load_manifest
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]


def test_strength_vbt_manifest_loads():
    m = load_manifest(ROOT / "modules" / "strength_vbt" / "manifest.yaml")
    assert m.id == "strength_vbt"
    assert m.computed_by == "strength_vbt@0.1.0"
    assert {x.id for x in m.metrics} >= {"mcv", "mpv", "pv", "rom", "velocity_loss", "e1rm"}
    assert m.subscribes == ["clip.uploaded", "trial.closed"]


def test_duplicate_metric_ids_rejected():
    metric = {"id": "a", "name": "A", "unit": "m", "better": "none", "level": "rep"}
    with pytest.raises(ValidationError):
        Manifest.model_validate(
            {"id": "x", "name": "X", "version": "0.1.0", "metrics": [metric, metric]}
        )


def test_unknown_field_and_bad_version_rejected():
    with pytest.raises(ValidationError):
        Manifest.model_validate({"id": "x", "name": "X", "version": "1.0", "oops": 1})
