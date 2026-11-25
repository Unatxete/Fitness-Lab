import pytest
from app.modules.registry import ModuleRegistry


def test_missing_modules_dir_fails_loudly(tmp_path):
    with pytest.raises(PermissionError):
        ModuleRegistry().load(tmp_path / "nope")


def test_empty_modules_dir_fails_loudly(tmp_path):
    with pytest.raises(RuntimeError, match="no module manifests"):
        ModuleRegistry().load(tmp_path)


def test_invalid_manifest_fails_startup(tmp_path):
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "manifest.yaml").write_text("id: Bad Id\nname: x\nversion: nope\n")
    with pytest.raises(ValueError):
        ModuleRegistry().load(tmp_path)


def test_duplicate_module_ids_rejected(tmp_path):
    for d in ("a", "b"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "manifest.yaml").write_text("id: same\nname: x\nversion: 0.1.0\n")
    with pytest.raises(ValueError, match="duplicate"):
        ModuleRegistry().load(tmp_path)
