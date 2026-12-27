"""Run with python -m radar.collect. Only bundled publishers are contacted."""

import asyncio
import hashlib
import html
import json
import re
import time
from collections import Counter
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

import feedparser
import httpx

from radar.cli import eligible
from radar.storage import database

FEEDS = {
    "The Verge": "https://www.theverge.com/rss/index.xml",
    "Ars Technica": "https://arstechnica.com/feed/",
    "BleepingComputer": "https://www.bleepingcomputer.com/feed/",
    "TechRadar": "https://www.techradar.com/rss",
    "Windows Central": "https://www.windowscentral.com/rss",
    "Neowin": "https://www.neowin.net/news/rss/",
    "9to5Google": "https://9to5google.com/feed/",
    "Android Authority": "https://www.androidauthority.com/feed/",
    "Android Police": "https://www.androidpolice.com/feed/",
    "Microsoft DevBlogs": "https://devblogs.microsoft.com/feed/",
    "AWS": "https://aws.amazon.com/blogs/aws/feed/",
    "Phoronix": "https://www.phoronix.com/rss.php",
    "OMG Ubuntu": "https://www.omgubuntu.co.uk/feed",
    "Indian Express": "https://indianexpress.com/section/technology/feed/",
    "Inc42": "https://inc42.com/feed/",
    "SiliconANGLE": "https://siliconangle.com/feed/",
    "GeekWire": "https://www.geekwire.com/feed/",
    "ZDNET": "https://www.zdnet.com/news/rss.xml",
    "Computerworld": "https://www.computerworld.com/feed/",
    "InfoWorld": "https://www.infoworld.com/feed/",
    "CIO": "https://www.cio.com/feed/",
    "SaaStr": "https://www.saastr.com/feed/",
    "Thurrott": "https://www.thurrott.com/feed",
    "XDA": "https://www.xda-developers.com/feed/",
    "TechSpot": "https://www.techspot.com/backend.xml",
    "Engadget": "https://www.engadget.com/rss.xml",
}
TOPIC = re.compile(
    r"\b(saas|software|ai|apps?|chatgpt|openai|claude|gemini|copilot|startup[s]?|cloud|developers?|coding|code|automation|github|linux|windows|android|ios|macos|browser|chrome|firefox|whatsapp|security|ransomware|cyber\w*|database|enterprise|api[s]?|microsoft|salesforce|oracle|funding|fintech|acquires|acquisition|aws|azure|platform|open.source|programming|llms?|chatbot[s]?|agents?|google (?:drive|docs|maps|search|messages|workspace))\b",
    re.IGNORECASE,
)
NOISE = re.compile(
    r"\b(deals?|coupon|discount|gift guide|best laptops|earbuds|smartphones?|smartwatch|wallpapers?|gaming pc|best phones|wordle|quordle|nyt connections|today.s answers)\b",
    re.IGNORECASE,
)


EXCLUDE = re.compile(
    r"quote of the day|save [$]|smart plugs|pope leo|d&d monsters|ai agent wedding|estate agents|superyacht|vinyl record|a handheld really|qr code iphone|discuss:|road trip|android settings|how to block apps|your phone.s web browser|windows 11 settings i changed|probably doesn.t need more ram",
    re.IGNORECASE,
)


def publication(raw):
    raw = raw.strip()
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        dt = parsedate_to_datetime(raw)
    if dt.tzinfo is None or not re.search(r"\d{1,2}:\d{2}", raw):
        raise ValueError("Missing time or offset")
    return int(dt.timestamp())


def clean(value):
    return " ".join(html.unescape(re.sub("<[^>]*>", " ", value)).split())


def link(url, domain):
    u = urlsplit(url)
    if (
        u.scheme != "https"
        or u.username is not None
        or u.port not in (443, None)
        or u.hostname not in {domain, "www." + domain}
        or "\\" in url
        or not u.path.strip("/")
    ):
        raise ValueError("Outside publisher or empty path")
    query = "&".join(
        x
        for x in u.query.split("&")
        if not unquote(x.split("=")[0]).lower().startswith(("utm_", "fbclid", "gclid"))
    )
    return urlunsplit(("https", u.hostname, u.path, query, ""))


async def request(client, url, domain, feed=False):
    for hop in range(5):
        url = link(url, domain)
        async with client.stream("GET", url) as r:
            if r.is_redirect:
                url = urljoin(url, r.headers["location"])
                continue
            r.raise_for_status()
            if not feed:
                if (
                    r.status_code != 200
                    or "html" not in r.headers.get("content-type", "").lower()
                ):
                    raise ValueError("Not an article page")
                return url
            buf = bytearray()
            async for chunk in r.aiter_bytes(65536):
                buf.extend(chunk)
                if len(buf) > 5000000:
                    raise ValueError("Oversized feed")
            return bytes(buf)
    raise ValueError("Redirect limit")


async def scan(client, feed_url, known):
    domain = urlsplit(feed_url).hostname.removeprefix("www.")
    counts = Counter()
    rows = []
    code = None
    for attempt in range(1, 4):
        try:
            endpoint = (
                feed_url.replace("/rss", "/feeds.xml")
                if domain in {"techradar.com", "windowscentral.com"}
                else feed_url
            )
            data = await request(client, endpoint, domain, True)
            code = 200
            parsed = await asyncio.to_thread(feedparser.parse, data)
            if not parsed.version or (parsed.bozo and not parsed.entries):
                raise ValueError("Invalid feed")
            break
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            code = (
                exc.response.status_code
                if isinstance(exc, httpx.HTTPStatusError)
                else None
            )
            if attempt == 3 or isinstance(exc, ValueError) or (code and code < 500):
                counts["error"] = str(exc)[:160] or type(exc).__name__
                return rows, dict(counts), code, attempt
            await asyncio.sleep(attempt)
    counts["entries"] = len(parsed.entries)
    for item in parsed.entries:
        try:
            published = publication(item.get("published", ""))
        except ValueError, TypeError, OverflowError, AttributeError, OSError:
            counts["undated"] += 1
            continue
        if not eligible(published, int(time.time())):
            counts["outside_window"] += 1
            continue
        title = clean(item.get("title", ""))
        excerpt = clean(item.get("summary", ""))[:500]
        if (
            not title
            or EXCLUDE.search(title)
            or NOISE.search(title)
            or (domain != "saastr.com" and not TOPIC.search(title))
        ):
            counts["off_topic"] += 1
            continue
        try:
            original = item.get("link", "")
            candidate = link(original, domain)
            if candidate in known:
                counts["existing"] += 1
                continue
            canonical = await request(client, candidate, domain)
        except ValueError, httpx.HTTPError, KeyError:
            counts["invalid_link"] += 1
            continue
        rows.append((original, canonical, title, published, int(time.time()), excerpt))
    return rows, dict(counts), code, attempt


def save(c, source, run, result):
    rows, counts, code, attempts = result
    now = int(time.time())
    counts["inserted"] = 0
    for original, url, title, published, checked, excerpt in rows:
        if not eligible(published, now):
            counts["expired"] = counts.get("expired", 0) + 1
            continue
        aid = str(uuid4())
        inserted = c.exec_driver_sql(
            "INSERT INTO articles(id,source_id,original_url,canonical_url,title,published_at,discovered_at,validated_at,status) VALUES (?,?,?,?,?,?,?,?,'new') ON CONFLICT(canonical_url) DO NOTHING",
            (aid, source, original, url, title, published, now, checked),
        )
        if not inserted.rowcount:
            counts["duplicate"] = counts.get("duplicate", 0) + 1
            continue
        digest = hashlib.sha256((title + "\n" + excerpt).encode()).hexdigest()
        c.exec_driver_sql(
            "INSERT INTO revisions(id,article_id,content_hash,title,excerpt,observed_at) VALUES (?,?,?,?,?,?)",
            (str(uuid4()), aid, digest, title, excerpt, now),
        )
        counts["inserted"] += 1
    error = counts.pop("error", None)
    if not error:
        c.exec_driver_sql(
            "UPDATE sources SET last_success_at=? WHERE id=?", (now, source)
        )
    c.exec_driver_sql(
        "INSERT INTO fetches(id,run_id,source_id,status,http_code,attempts,counts,error) VALUES (?,?,?,?,?,?,?,?)",
        (
            str(uuid4()),
            run,
            source,
            "failed" if error else "ok",
            code,
            attempts,
            json.dumps(counts),
            error,
        ),
    )
    return counts, error


async def collect(engine, client, feeds=FEEDS):
    run = str(uuid4())
    now = int(time.time())
    active = {}
    with engine.begin() as c:
        for name, url in feeds.items():
            kind = "atom" if name == "The Verge" else "rss"
            c.exec_driver_sql(
                "INSERT INTO sources(id,name,kind,feed_url) VALUES (?,?,?,?) ON CONFLICT(feed_url) DO NOTHING",
                (str(uuid4()), name, kind, url),
            )
            sid, enabled = c.exec_driver_sql(
                "SELECT id,enabled FROM sources WHERE feed_url=?", (url,)
            ).one()
            if enabled:
                active[url] = sid
        known = set(c.exec_driver_sql("SELECT canonical_url FROM articles").scalars())
        c.exec_driver_sql(
            "INSERT INTO runs(id,run_key,trigger_type,started_at,status) VALUES (?,?,'manual',?,'running')",
            (run, run, now),
        )
    limit = asyncio.Semaphore(4)

    async def worker(url):
        async with limit:
            try:
                return url, await asyncio.wait_for(scan(client, url, known), 150)
            except Exception as exc:  # noqa: BLE001 - isolate malformed feeds
                return url, ([], {"error": type(exc).__name__}, None, 1)

    totals = Counter()
    tasks = [asyncio.create_task(worker(url)) for url in active]
    status = "failed"
    try:
        for task in asyncio.as_completed(tasks):
            url, result = await task
            with engine.begin() as c:
                counts, error = save(c, active[url], run, result)
            totals.update(counts)
            totals["failed" if error else "ok"] += 1
            print(url, counts, error or "", flush=True)
        if totals["ok"]:
            status = "partial" if totals["failed"] else "success"
    finally:
        with engine.begin() as c:
            c.exec_driver_sql(
                "UPDATE runs SET status=?,finished_at=?,counts=? WHERE id=?",
                (status, int(time.time()), json.dumps(totals), run),
            )
    print(run, status, dict(totals))
    return totals


def recent(engine):
    now = int(time.time())
    with engine.connect() as c:
        return c.exec_driver_sql(
            """SELECT published_at,title,canonical_url FROM articles
        WHERE published_at>? AND published_at<=? AND validated_at IS NOT NULL AND status!='excluded' ORDER BY published_at DESC""",
            (now - 86400, now),
        ).all()


async def main():
    import argparse
    import sys

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--list", action="store_true", help="Only list current articles"
    )
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")
    engine = database()
    if not args.list:
        async with httpx.AsyncClient(
            timeout=15, headers={"User-Agent": "SaaSRadar/0.1 (personal RSS reader)"}
        ) as client:
            if not (await collect(engine, client))["ok"]:
                raise SystemExit("No feeds succeeded")
    for ts, title, url in recent(engine):
        print(
            datetime.fromtimestamp(ts, UTC)
            .astimezone(ZoneInfo("Asia/Kolkata"))
            .isoformat(),
            title,
            url,
        )


if __name__ == "__main__":
    asyncio.run(main())
