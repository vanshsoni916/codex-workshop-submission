from datetime import datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from radar.cli import eligible, slot
from radar.storage import database


@pytest.mark.parametrize(
    "age,expected",
    [(-1, False), (0, True), (86399, True), (86400, False), (90000, False)],
)
def test_age(age, expected):
    assert eligible(100000 - age, 100000) is expected


@pytest.mark.parametrize(
    "utc,expected",
    [
        ("2026-12-26T18:29Z", "2026-12-26T22:00"),
        ("2026-12-26T18:30Z", "2026-12-27T00:00"),
        ("2026-12-27T05:53Z", "2026-12-27T10:00"),
    ],
)
def test_schedule(utc, expected, monkeypatch):
    monkeypatch.setenv("APP_TIMEZONE", "Asia/Kolkata")
    assert (
        slot(datetime.fromisoformat(utc)).isoformat(timespec="minutes")
        == expected + "+05:30"
    )


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("RADAR_DB", str(tmp_path / "test.sqlite3"))
    cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(cfg, "head")
    engine = database()
    yield engine, cfg
    engine.dispose()


def test_cycle(db):
    engine, cfg = db
    command.upgrade(cfg, "head")
    assert len(inspect(engine).get_table_names()) == 23
    command.downgrade(cfg, "base")
    assert inspect(engine).get_table_names() == ["alembic_version"]
    command.upgrade(cfg, "head")
    with engine.connect() as c:
        assert c.exec_driver_sql("SELECT count(*) FROM categories").scalar() == 15
        assert c.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
        assert c.exec_driver_sql(
            "SELECT enabled,sends_enabled FROM scheduler_settings"
        ).one() == (0, 0)


def test_unique_run(db):
    with db[0].begin() as c:
        c.exec_driver_sql(
            "INSERT INTO runs(id,run_key,status) VALUES ('a','slot','queued')"
        )
        with pytest.raises(IntegrityError, match="UNIQUE"):
            c.exec_driver_sql(
                "INSERT INTO runs(id,run_key,status) VALUES ('b','slot','queued')"
            )


def test_articles(db):
    with db[0].begin() as c:
        add = "INSERT INTO articles(id,source_id,title,original_url,canonical_url,published_at,discovered_at,status) VALUES (?,'s','Example','https://example.org','https://example.org',1,2,'new')"
        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            c.exec_driver_sql(add, ("a",))
        c.exec_driver_sql(
            "INSERT INTO sources(id,name,kind,feed_url) VALUES ('s','Example','rss','https://example.org/feed')"
        )
        c.exec_driver_sql(add, ("a",))
        with pytest.raises(IntegrityError, match="UNIQUE"):
            c.exec_driver_sql(add, ("b",))
