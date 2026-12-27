from sqlalchemy import create_engine

from radar.app_digest import bulletin


def test_app_slots():
    engine = create_engine("sqlite://")
    now = 1800000000
    rows = [
        {
            "aid": str(i),
            "ts": now - 10,
            "score": 90,
            "title": f"Title {i}",
            "related": [],
            "name": "Publisher",
            "summary": "AI summary",
            "url": f"https://example.org/{i}",
            "model": "AI",
        }
        for i in range(12)
    ]
    first = bulletin(engine, rows, now)
    assert first.count("https://") == first.count("AI summary") == 5
    assert bulletin(engine, rows[::-1], now + 1) == first
    second = bulletin(engine, rows, now + 7200)
    assert second.count("https://") == 5 and "Title 0" not in second
    assert bulletin(engine, rows, now + 14400).count("https://") == 2
    assert "No new" in bulletin(engine, rows, now + 21600)
    assert "No new" in bulletin(engine, rows, now + 86400)
