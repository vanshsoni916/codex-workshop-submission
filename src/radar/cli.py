from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from radar.storage import Settings, database


def eligible(published: int, now: int):
    return now - 86400 < published <= now


def slot(now: datetime):
    if now.tzinfo is None:
        raise ValueError("Timezone required")
    local = now.astimezone(ZoneInfo(Settings().app_timezone))
    return local.replace(hour=local.hour // 2 * 2, minute=0, second=0, microsecond=0)


def main():
    engine = database()
    print(engine.url.database, slot(datetime.now(UTC)).isoformat())
    with engine.connect() as c:
        for query in [
            "SELECT version_num FROM alembic_version",
            "PRAGMA integrity_check",
            "PRAGMA journal_mode",
            "PRAGMA foreign_keys",
            "SELECT count(*) FROM categories",
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name!='alembic_version'",
            "SELECT count(*) FROM articles",
            "SELECT enabled,sends_enabled FROM scheduler_settings",
        ]:
            print(query, c.exec_driver_sql(query).all())
        if c.exec_driver_sql("PRAGMA foreign_key_check").first():
            raise RuntimeError("Broken references")
