import pytest
from app.config import Settings
from app.events.bus import LoggingBus, LoggingPublisher
from app.main import create_app
from fastapi.testclient import TestClient

API_KEY = "test-key"


@pytest.fixture
def client(tmp_path):
    settings = Settings(
        database_url="sqlite+pysqlite:///:memory:",
        storage_dir=tmp_path / "media",
        log_json=False,
        api_key=API_KEY,
    )
    bus, pub = LoggingBus(), LoggingPublisher()
    app = create_app(settings, bus=bus, publisher=pub, create_tables=True)
    with TestClient(app, headers={"X-API-Key": API_KEY}) as c:
        c.bus, c.pub = bus, pub
        yield c
