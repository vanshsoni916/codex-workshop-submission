import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, create_engine, event


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    radar_db: Path = (
        Path(os.getenv("LOCALAPPDATA", Path.home())) / "SaaSRadar" / "radar.sqlite3"
    )
    app_timezone: str = "Asia/Kolkata"


def database():
    path = Settings().radar_db.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(URL.create("sqlite", database=str(path)))

    @event.listens_for(engine, "connect")
    def configure(db, record):
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")

    return engine
