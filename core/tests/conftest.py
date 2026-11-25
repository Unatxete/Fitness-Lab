import pytest
from app.config import Settings
from app.events.bus import LoggingBus, LoggingPublisher
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path):
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:", storage_dir=tmp_path / "media", log_json=False
    )
    bus, pub = LoggingBus(), LoggingPublisher()
    app = create_app(settings, bus=bus, publisher=pub, create_tables=True)
    with TestClient(app) as c:
        c.bus, c.pub = bus, pub
        yield c
