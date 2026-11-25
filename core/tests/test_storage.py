import io

import pytest
from app.services.storage import LocalStorage


def test_roundtrip_and_hash(tmp_path):
    st = LocalStorage(tmp_path)
    uri, sha = st.save("a/b/c.bin", io.BytesIO(b"hello"))
    assert st.open(uri).read() == b"hello"
    assert len(sha) == 64


def test_path_traversal_is_neutralised(tmp_path):
    st = LocalStorage(tmp_path / "root")
    uri, _ = st.save("../../evil.txt", io.BytesIO(b"x"))
    assert (tmp_path / "root" / "evil.txt").exists()
    assert not (tmp_path / "evil.txt").exists()
    assert ".." not in uri


def test_empty_key_rejected(tmp_path):
    with pytest.raises(ValueError):
        LocalStorage(tmp_path).save("../", io.BytesIO(b"x"))
