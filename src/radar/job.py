"""Local, two-hour news worker."""

import asyncio
import hashlib
import json
import logging
import os
import smtplib
import ssl
import time
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path

import httpx

from radar.cli import eligible, slot
from radar.collect import collect
from radar.rank import display, process, report
from radar.storage import database


def select(groups, seen, now):
    return [
        g
        for g in groups
        if g["score"] >= 50
        and g["model"] != "source"
        and eligible(g["ts"], now)
        and g["url"].startswith("https://")
        and not any(a["aid"] in seen for a in [g, *g["related"]])
    ][:5]


def render(items):
    parts = ["SaaS Radar | " + display(int(time.time())), "New stories ranked for you"]
    for i, d in enumerate(items, 1):
        parts.append(
            f"{i}. {d['title']}\n{d['name']} | {display(d['ts'])} | {d['score']}/100\n{d['summary']}\n{d['url']}"
        )
    return "\n\n".join(parts) + "\n"


def send(cfg, subject, body, key):
    if cfg["provider"] == "resend":
        response = httpx.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": "Bearer " + cfg["secret"],
                "Idempotency-Key": key,
            },
            json={
                "from": cfg["sender"],
                "to": [cfg["recipient"]],
                "subject": subject,
                "text": body,
            },
            timeout=30,
        )
        response.raise_for_status()
        return response.json()["id"]
    msg = EmailMessage()
    msg["From"] = cfg["sender"]
    msg["To"] = cfg["recipient"]
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP_SSL(
        cfg["host"], 465, context=ssl.create_default_context(), timeout=30
    ) as smtp:
        smtp.login(cfg["sender"], cfg["secret"])
        smtp.send_message(msg)
    return "smtp-accepted"


def deliver(engine, groups, cfg):
    now = int(time.time())
    recipient = cfg.get("recipient", "")
    owner = hashlib.sha256(recipient.lower().encode()).hexdigest()
    key = owner + "-" + str(int(slot(datetime.now(UTC)).timestamp()))
    with engine.begin() as c:
        c.exec_driver_sql("BEGIN IMMEDIATE")
        c.exec_driver_sql("""CREATE TABLE IF NOT EXISTS mail_runs(
            slot_key TEXT PRIMARY KEY,owner TEXT,articles TEXT,state TEXT,receipt TEXT,created INTEGER)""")
        seen = set()
        for (ids,) in c.exec_driver_sql(
            "SELECT articles FROM mail_runs WHERE owner=? AND state IN ('sending','accepted','unknown') AND created>?",
            (owner, now - 86400),
        ):
            seen.update(json.loads(ids))
        if c.exec_driver_sql(
            "SELECT 1 FROM mail_runs WHERE slot_key=?", (key,)
        ).first():
            return "slot already handled"
        items = select(groups, seen, now)
        body = render(items)
        Path("TOP5.txt").write_text(body, encoding="utf-8")
        if not recipient or not cfg.get("secret") or not cfg.get("sender"):
            return "preview only - mail unconfigured"
        if not items:
            return "no fresh unsent AI stories"
        ids = [a["aid"] for g in items for a in [g, *g["related"]]]
        c.exec_driver_sql(
            "INSERT INTO mail_runs VALUES (?,?,?,'sending',NULL,?)",
            (key, owner, json.dumps(ids), now),
        )
    try:
        receipt = send(
            cfg, f"SaaS Radar | {len(items)} new stories | {display(now)}", body, key
        )
    except Exception:
        with engine.begin() as c:
            c.exec_driver_sql(
                "UPDATE mail_runs SET state='unknown' WHERE slot_key=?", (key,)
            )
        raise
    with engine.begin() as c:
        c.exec_driver_sql(
            "UPDATE mail_runs SET state='accepted',receipt=? WHERE slot_key=?",
            (receipt, key),
        )
    return f"accepted {len(items)}"


async def run():
    engine = database()
    async with httpx.AsyncClient(
        timeout=15, headers={"User-Agent": "SaaSRadar/0.1 (personal RSS reader)"}
    ) as client:
        result = await collect(engine, client)
    logging.getLogger(__name__).info("collection %s", dict(result))
    groups = process(engine)
    report(groups)
    from radar.app_digest import publish

    count = publish(groups)
    logging.getLogger(__name__).info("app digest written: %s stories",count)
    cfg = {
        k: os.getenv("RADAR_MAIL_" + k.upper(), "")
        for k in ("provider", "sender", "recipient", "host", "secret")
    }
    status = deliver(engine, groups, cfg)
    logging.getLogger(__name__).info("delivery %s", status)
    print(status)
    if not result["ok"]:
        raise RuntimeError("all feeds failed")


if __name__ == "__main__":
    logging.basicConfig(
        filename="scheduler.log", level=logging.INFO, format="%(asctime)s %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        asyncio.run(run())
    except Exception as exc:
        logging.getLogger(__name__).error("job failed %s", type(exc).__name__)
        raise

