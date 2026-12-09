"""Settings from environment variables (CLAUDE.md §18)."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite+pysqlite:///./dev.db"
    redis_url: str = "redis://localhost:6379/0"
    api_key: str | None = None
    auth_disabled: bool = False  # explicit opt-out for local dev only
    max_upload_mb: int = 512
    mqtt_enabled: bool = False
    queue_enabled: bool = False
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_user: str | None = None
    mqtt_password: str | None = None
    storage_dir: Path = Path("./data/media")
    modules_dir: Path = REPO_ROOT / "modules"
    log_json: bool = True
    dashboard_dir: Path = REPO_ROOT / "dashboard"  # static web UI, served at / when present


def get_settings() -> Settings:
    return Settings()
