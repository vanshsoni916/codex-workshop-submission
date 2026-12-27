"""Generate one stable in-app bulletin per two-hour IST slot."""

import json
import time
from datetime import UTC, datetime
from pathlib import Path

from radar.cli import slot
from radar.job import select
from radar.rank import display, safe
from radar.storage import database


def bulletin(engine, groups, now):
    key = int(slot(datetime.fromtimestamp(now, UTC)).timestamp())
    with engine.begin() as c:
        c.exec_driver_sql("BEGIN IMMEDIATE")
        c.exec_driver_sql("""CREATE TABLE IF NOT EXISTS app_bulletins(
        slot INTEGER PRIMARY KEY,created INTEGER NOT NULL,ids TEXT NOT NULL,body TEXT NOT NULL)""")
        existing = c.exec_driver_sql(
            "SELECT body FROM app_bulletins WHERE slot=?", (key,)
        ).scalar()
        if existing:
            return existing
        seen = set()
        for (ids,) in c.exec_driver_sql(
            "SELECT ids FROM app_bulletins WHERE created>?", (now - 86400,)
        ):
            seen.update(json.loads(ids))
        items = select(groups, seen, now)
        ids = [a["aid"] for g in items for a in [g, *g["related"]]]
        lines = ["# SaaS Radar | " + display(now)]
        if not items:
            lines.append("No new qualifying stories in this scan.")
        for i, d in enumerate(items, 1):
            lines.extend(
                [
                    f"### {i}. [{safe(d['title'])}](<{d['url']}>)",
                    f"{safe(d['name'])} | {display(d['ts'])} | {d['score']}/100",
                    safe(d["summary"]),
                ]
            )
        body = "\n\n".join(lines) + "\n"
        if items:
            c.exec_driver_sql(
                "INSERT INTO app_bulletins VALUES (?,?,?,?)",
                (key, now, json.dumps(ids), body),
            )
        return body


def publish(groups):
    path = Path("APP_DIGEST.md")
    body = bulletin(database(), groups, int(time.time()))
    temp = path.with_suffix(".tmp")
    temp.write_text(body, encoding="utf-8")
    temp.replace(path)
    return body.count("\n### ")
