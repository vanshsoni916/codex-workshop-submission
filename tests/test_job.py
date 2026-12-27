import time
from unittest.mock import MagicMock

import httpx
import pytest
from sqlalchemy import create_engine

from radar import job


def articles():
    return [
        {
            "aid": str(i),
            "ts": int(time.time()) - 100,
            "score": 90 - i,
            "model": "AI",
            "title": f"Story {i}",
            "summary": "Test summary",
            "url": f"https://example.org/{i}",
            "name": "Example",
            "related": [],
        }
        for i in range(8)
    ]


def config():
    return {
        "sender": "from@example.org",
        "recipient": "to@example.org",
        "provider": "resend",
        "secret": "dummy",
        "host": "smtp.gmail.com",
    }


def test_filters():
    rows = articles()
    now = int(time.time())
    rows[0]["ts"] = now - 86400
    rows[1]["ts"] = now + 1
    rows[2]["score"] = 49
    rows[3]["model"] = "source"
    rows[4]["related"] = [{"aid": "seen"}]
    assert job.select(rows, {"seen"}, now) == rows[5:]


def test_delivery(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    engine = create_engine("sqlite://")
    post = MagicMock(
        return_value=httpx.Response(
            200, request=httpx.Request("POST", "https://example.org"), json={"id": "ok"}
        )
    )
    monkeypatch.setattr(httpx, "post", post)
    assert "preview" in job.deliver(engine, articles(), {})
    post.assert_not_called()
    assert job.deliver(engine, articles(), config()) == "accepted 5"
    assert "already" in job.deliver(engine, articles(), config())
    post.assert_called_once()
    text = post.call_args.kwargs["json"]["text"]
    assert text.count("Test summary") == 5 and text.count("https://") == 5
    with engine.begin() as c:
        c.exec_driver_sql("UPDATE mail_runs SET slot_key='previous'")
    assert job.deliver(engine, articles(), config()) == "accepted 3"


def test_smtp(monkeypatch):
    smtp = MagicMock()
    monkeypatch.setattr(job.smtplib, "SMTP_SSL", smtp)
    cfg = config()
    cfg["provider"] = "gmail"
    job.send(cfg, "Subject", "Body", "key")
    msg = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
    assert msg["To"] == cfg["recipient"] and "Body" in msg.get_content()


def test_failure(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    engine = create_engine("sqlite://")
    monkeypatch.setattr(
        job, "send", MagicMock(side_effect=httpx.ReadTimeout("timeout"))
    )
    with pytest.raises(httpx.ReadTimeout):
        job.deliver(engine, articles(), config())
    assert "already" in job.deliver(engine, articles(), config())
    with engine.connect() as c:
        assert c.exec_driver_sql("SELECT state FROM mail_runs").scalar() == "unknown"
