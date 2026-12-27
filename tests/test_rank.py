import time
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config

from radar import rank
from radar.storage import database


@pytest.mark.parametrize(
    "left,right,match",
    [
        ("Acme raises $50M", "Acme secures $50 million", True),
        ("Acme launches AI CRM", "Acme unveils new AI CRM", True),
        ("Acme raises $50M", "Acme raises $60M", False),
        ("Acme launches AI CRM", "Beta launches AI CRM", False),
        ("Linux 7.5 introduces drivers", "Linux 7.6 introduces drivers", False),
        (
            "Linux 7.5 adds support for NTFS",
            "Linux 7.5 adds support for headsets",
            False,
        ),
        ("Beta buys Acme", "Acme buys Beta", False),
    ],
)
def test_story(left, right, match):
    assert rank.same(left, right) == match


def test_scoring():
    title = "Indian SaaS startup raises $10M"
    score, parts, tags = rank.rank(title, 0)
    assert 100 >= score == sum(parts.values())
    assert {"funding", "saas", "startups"} <= set(tags)
    assert score > rank.rank(title, 86000)[0] > rank.rank("my browser tips", 0)[0]
    assert rank.rank("Sponsored SaaS CRM discount", 0)[0] == 0


@pytest.mark.parametrize(
    "reply,expected",
    [
        ("Example CRM added calendar support.", rank.MODEL),
        ("Example CRM added 900 users.", "source"),
        ("See https://example.org for details", "source"),
        ("", "source"),
    ],
)
def test_ai(monkeypatch, reply, expected):
    def mock(*args, **kwargs):
        return httpx.Response(
            200,
            request=httpx.Request("POST", args[0]),
            json={"response": reply, "done_reason": "stop"},
        )

    monkeypatch.setattr(httpx, "post", mock)
    assert rank.summarize("Example CRM", "Calendar support added")[0] == expected


def test_offline(monkeypatch):
    def offline(*a, **kw):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "post", offline)
    assert rank.summarize("Example", "excerpt") == ("source", "excerpt")


def test_database(tmp_path, monkeypatch):
    monkeypatch.setenv("RADAR_DB", str(tmp_path / "test.db"))
    monkeypatch.chdir(tmp_path)
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")
    engine = database()
    now = int(time.time())
    with engine.begin() as c:
        c.exec_driver_sql(
            "INSERT INTO sources(id,name,kind,feed_url) VALUES ('s','Example','rss','https://example.org/rss')"
        )
        for i, (title, age) in enumerate(
            [
                ("Acme launches AI CRM", 0),
                ("Acme unveils AI CRM", 300),
                ("Old CRM", 86400),
                ("Future CRM", -3600),
            ]
        ):
            c.exec_driver_sql(
                "INSERT INTO articles(id,source_id,title,original_url,canonical_url,published_at,validated_at,discovered_at,status) VALUES (?,'s',?,'x',?,?,?,?,'new')",
                (str(i), title, "https://example.org/" + str(i), now - age, now, now),
            )
            c.exec_driver_sql(
                "INSERT INTO revisions(id,article_id,title,content_hash) VALUES (?,?,?,?)",
                (str(i), str(i), title, str(i)),
            )
    monkeypatch.setattr(
        rank, "summarize", lambda t, e: (rank.MODEL, "Example sentence.")
    )
    groups = rank.process(engine)
    assert len(groups) == 1 and len(groups[0]["related"]) == 1
    monkeypatch.setattr(rank, "summarize", lambda *a: pytest.fail("cache miss"))
    assert rank.process(engine) == groups
    rank.report(groups)
    assert "Also covered" in Path("RANKED_NEWS.md").read_text()
    with engine.connect() as c:
        assert c.exec_driver_sql("select count(*) from analyses").scalar() == 2
        assert c.exec_driver_sql("select count(*) from stories").scalar() == 1
        assert (
            c.exec_driver_sql("select count(*) from article_categories").scalar() >= 4
        )
    engine.dispose()
