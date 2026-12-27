import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config

from radar.collect import collect, link, publication, recent
from radar.storage import database


@pytest.mark.parametrize("value", ["2026-12-27", "2026-12-27T10:00:00", "invalid", ""])
def test_reject_date(value):
    with pytest.raises(ValueError):
        publication(value)


def test_zone():
    assert publication("Sun, 27 Dec 2026 05:30:00 +0530") == publication(
        "2026-12-27T00:00:00Z"
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://other.example/story",
        "http://example.org/story",
        "https://example.org/",
        "https://user@example.org/story",
        "https://example.org:99/test",
    ],
)
def test_publisher_only(url):
    with pytest.raises(ValueError):
        link(url, "example.org")


def test_pipeline(tmp_path, monkeypatch):
    monkeypatch.setenv("RADAR_DB", str(tmp_path / "test.db"))
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")
    engine = database()
    now = datetime.now(UTC)
    stamp = now.isoformat()

    def item(path, age=0):
        when = (now - timedelta(hours=age)).isoformat()
        return f"<item><title>Software release</title><link>https://example.org/{path}</link><pubDate>{when}</pubDate><description>Notes</description></item>"

    rss = (
        "<rss version='2.0'><channel>"
        + item("story?utm_source=x")
        + item("story")
        + item("old", 25)
        + item("later", -1)
        + item("broken")
        + item("jump")
        + "</channel></rss>"
    )
    atom = f"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Cloud software</title><published>{stamp}</published><link href="https://example.org/atom-news"/></entry><entry><title>AI software</title><updated>{stamp}</updated><link href="https://example.org/updated"/></entry></feed>"""

    def handler(req):
        assert req.url.host == "example.org"
        path = req.url.path
        if path in ("/rss", "/atom"):
            return httpx.Response(200, text=rss if path == "/rss" else atom)
        if path in ("/broken", "/dead"):
            return httpx.Response(404)
        if path == "/jump":
            return httpx.Response(
                302, headers={"Location": "https://other.example/test"}
            )
        assert path in ("/story", "/atom-news")
        return httpx.Response(
            200, headers={"Content-Type": "text/html"}, text="<html>Article</html>"
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await collect(
                engine,
                client,
                {k: "https://example.org/" + k for k in ["rss", "atom", "dead"]},
            )

    totals = asyncio.run(run())
    assert totals["ok"] == 2 and totals["failed"] == 1
    assert totals["inserted"] == 2 and totals["duplicate"] == 1
    assert (
        totals["invalid_link"] == 2
        and totals["undated"] == 1
        and totals["outside_window"] == 2
    )
    assert asyncio.run(run())["inserted"] == 0
    assert {r.canonical_url for r in recent(engine)} == {
        "https://example.org/story",
        "https://example.org/atom-news",
    }
    with engine.connect() as c:
        assert c.exec_driver_sql("SELECT count(*) FROM revisions").scalar() == 2
        assert c.exec_driver_sql("SELECT count(*) FROM fetches").scalar() == 6
        assert not c.exec_driver_sql("PRAGMA foreign_key_check").all()
    engine.dispose()
