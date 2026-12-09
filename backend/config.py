"""Application configuration via Pydantic Settings with localhost-safe defaults."""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    host: str = "127.0.0.1"
    port: int = 8000
    demo_mode: bool = True
    db_path: Path = Path("data/db/pricewatch.db")
    export_dir: Path = Path("data/exports")
    scheduler_poll_seconds: int = 15
    default_concurrency: int = 4
    http_timeout_seconds: float = 12.0
    allow_local_test_urls: bool = False

    model_config = SettingsConfigDict(
        env_prefix="PRICEWATCH_",
        env_file=".env",
        extra="ignore",
    )


settings = Settings()
