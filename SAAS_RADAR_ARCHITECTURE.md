# SaaS Radar | Technical implementation plan
27 December 2026 • Proposed design • Personal-use MVP

## 1. Decisions and machine inventory

Build one Python package with three entry points for scheduled work, outbound delivery and a local read/admin API. Use an external clock so closing the dashboard does not stop collection. Run one active installation per database. The production target is an always-on host for all 12 daily IST slots. Local delivery depends on power, connectivity and Windows task settings.

| Component | Observed on laptop | Decision |
|---|---|---|
| Windows 11 Home x64 10.0.26300 | Task Scheduler running | Native local jobs |
| Core i5-1155G7, 8 logical processors | 7.79 GiB usable RAM, 0.86 GiB free at inspection | Four concurrent HTTP requests, one writer, remote AI only |
| C drive | About 266 GiB free | Local SQLite database outside repository |
| Python 3.14.7 x64 | pip, venv, SQLite 3.50.4 and Uvicorn detected | Recreate dependencies in isolated environment |
| Node 24.21.0, npm 11.19.0, Git 2.56.0 | VS Code launcher found | Ready for later Next.js UI |
| Docker client and engine 29.10.1, Compose 5.8.1 | Engine responded, WSL default Ubuntu v2 | Optional for PostgreSQL integration tests |
| PostgreSQL | No psql on PATH, native service or standard Program Files folder detected | No local install needed |

The workspace was empty. No project dependencies or credentials have been configured by this assessment. The default Python environment lacked FastAPI, SQLAlchemy, Alembic, feedparser, HTTPX, pytest, APScheduler and psycopg. APScheduler is unnecessary with the external clock. The CPU firmware virtualization flag read false even though Docker responded. Verify Docker context before relying on local containers.

## 2. Implementation stack and setup

- Python 3.14, synchronous SQLAlchemy 2 transactions, Alembic migrations, SQLite foreign keys enabled per connection, WAL and 5 second busy timeout. Use UTC epoch seconds in both engines. Use tzdata and zoneinfo Asia/Kolkata for display.
- HTTPX async collection, feedparser for RSS/Atom, standard library URL utilities, RapidFuzz for candidate headline comparison. Pydantic for settings and response validation.
- FastAPI and Uvicorn for API, Next.js and TypeScript for the later dashboard. Same-origin reverse proxy when deployed. No web server needed for scheduled collection.
- Jinja2 escaped HTML and plain text digest, Resend HTTPS API. Optional LLM adapter using HTTPX. pytest, respx, Ruff and fixture feeds for tests.
- Hosted target uses PostgreSQL with psycopg, one worker and one API process. No Redis dependency.

Proposed PowerShell bootstrap from the workspace after implementation is authorized

~~~powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install --dry-run sqlalchemy alembic feedparser httpx tzdata jinja2 rapidfuzz pydantic-settings fastapi uvicorn pytest respx ruff
~~~

Verify dependency resolution and tests on Windows before committing a locked dependency set. Install from the reviewed lock file in development and CI. Add psycopg[binary] for PostgreSQL. No global pip installs. These commands are proposed, unexecuted. Configure DATABASE_URL, APP_TIMEZONE, DIGEST_TO, DIGEST_FROM, RESEND_API_KEY, optional LLM_MODEL, LLM_API_KEY and DAILY_AI_BUDGET. Store secrets in the worker account's secret store or deployment secret manager. Keep database, logs and secrets out of Git. Verify sender identity and send one test email before enabling delivery.

## 3. Architecture and module boundaries

~~~text
Windows Task Scheduler / hosted timer
    -> radar tick -> run ledger and lease -> source adapters
       -> normalize -> validate freshness and links -> cluster
       -> rank -> optional AI enrichment -> digest + outbox transaction
    -> radar dispatch -> claim pending delivery -> email API -> receipt ledger
Dashboard -> FastAPI -> read models / settings / queued manual runs
                           |
                    SQLite / PostgreSQL
~~~

Suggested repository

~~~text
src/radar/
  cli.py, settings.py, clock.py
  jobs/          tick, leases, recovery, dispatch
  sources/       rss, atom, API adapters, HTTP policy
  pipeline/      canonicalization, eligibility, clustering, scoring
  enrichment/    summary and opportunity schemas, provider adapter
  delivery/      digest renderer, email client, webhook handling
  storage/       models, repositories, transactions
  api/           routers, authentication, pagination
migrations/      Alembic revisions
tests/           fixtures, unit, integration, end-to-end
web/             later dashboard
ops/             task definitions, deployment and restore instructions
~~~

## 4. Scheduling contract

1. Configure a repeating trigger anchored to midnight IST every two hours. On this laptop use the absolute virtual environment python.exe path, arguments -m radar tick and an explicit project working directory. Enable StartWhenAvailable and IgnoreNew. Use the same account that owns configuration. On a UTC host schedule 30 0-22/2 * * * to cover 00:00, 02:00 ... 22:00 IST. UTC day boundaries differ from IST.
2. Calculate the latest even-hour IST slot, convert to UTC and claim a unique scheduled run key. A manual run uses a separate request key. Acquire a database lease shared by both paths with 15 minute expiry, heartbeat every minute and owner check before commit. Never hold a database transaction during network calls.
3. On resume coalesce missed slots into one current scan. Search all eligible material in the preceding 24 hours. Log missed slots. Older missed news expires. Recheck stored eligible undelivered articles even on HTTP 304. Do not advance source cursors until ingestion commits.
4. Use actual UTC time for eligibility. Require now - 86400 < published_at <= now at selection and immediately before submission. An update timestamp cannot replace the original publication time. Reject ambiguous timestamps and date-only records. If an item expires before its first send, rebuild the unsent digest. Inbox arrival time is outside application control.
5. Rank up to 25 unique eligible stories per digest. Mark empty runs successful without sending email. Distinguish total source failure from zero news. Show partial coverage when some sources fail.
6. Persist digest, immutable article versions and pending delivery in one transaction. Dispatch immediately and run a separate retry sweep every five minutes. This sweep can also process manual requests. Pause blocks new scans. Provide a separate switch to suspend sends.
7. Retry transient fetch errors twice with jitter, honor Retry-After within a 10 minute run budget. Bound per-source concurrency to one. For mail use a stable Idempotency-Key per immutable delivery, retry after 5, 15 and 60 minutes within article freshness. If acceptance is uncertain and content has expired, stop retries and reconcile. Never resend a changed payload under an existing key. Alert on permanent errors.
8. Keep pending items reserved until submission, release on confirmed failure or expiry. Provider acceptance suppresses repeat sends. Record bounces separately. A provider timeout cannot guarantee exactly-once inbox delivery.

References for missed runs and provider deduplication
- [Windows StartWhenAvailable](https://learn.microsoft.com/en-us/windows/win32/taskschd/tasksettings-startwhenavailable)
- [Resend idempotency keys](https://resend.com/docs/dashboard/emails/idempotency-keys) are retained for 24 hours. Keep independent local history.

## 5. Collection and intelligence

Start with 3 fixture-backed adapters or feeds and expand to 15 verified sources before MVP sign-off. Candidate groups include company changelogs, engineering blogs, Indian startup publications, SaaS news and product launch feeds. Validate access rights, timestamps, rate limits and sample content individually. No paid search API required for RSS. Add licensed search for coverage gaps. A feed cannot guarantee discovery of every story.

- Request conditional feeds using ETag and Last-Modified. Limit feed size, redirects and timeout. Allow only configured public HTTPS hosts. Check redirects and resolved addresses against private and reserved networks. Block internal network access at deployment. Validate article links with HEAD or bounded GET where permitted. Quarantine invalid or unverifiable links.
- Preserve original publisher link and canonical URL. Strip known tracking parameters only. Preserve meaningful query parameters. Deduplicate exact URLs first, then compare normalized headlines within a company, event type and time window. Start with a 92/100 similarity threshold, tune using labeled examples. Distinct funding amounts or event dates require review. Choose official or credible primary coverage. Keep secondary links.
- Material updates require a new confirmed fact and eligible original publication timestamp. Never reissue a story based solely on rewritten headlines. Suppress uncertain updates.
- Score components from 0 to 100. Weighted sum of relevance 30%, opportunity 20%, freshness 15%, credibility 15%, impact 10%, novelty 10%. Freshness falls linearly to zero at 24 hours. Store component values and scoring version. Default threshold 50. Prioritize 85+ then 70+. Break ties by publication time then ID.
- Enrich shortlisted items only. Provide permitted text as data, disable tools, require structured summary, evidence snippets, impact and optional opportunity with problem, target customer and validation step. Render URLs exclusively from stored metadata. Label AI hypotheses separately. Cache by content and prompt version. Fall back to attributed excerpts when disabled, over budget or invalid. No full article archive by default.

## 6. Logical relational schema

All id fields are UUIDs represented as text locally. FK denotes a foreign key, UQ a unique constraint. Times are UTC BIGINT seconds. JSON uses SQLAlchemy JSON. Default creation timestamps and primary id omitted for brevity. Use migrations for every change.

| Table | Main fields | Constraints and access paths |
|---|---|---|
| users | email, timezone, active, created_at | UQ email |
| preferences | user_id FK users, channels JSON, min_score, max_items, quiet_hours JSON | PK user_id, score 0–100, max_items 1–25 |
| categories | slug, name, priority | UQ slug |
| subscriptions | user_id FK users, category_id FK categories | composite PK |
| sources | name, kind, feed_url, enabled, credibility, etag, last_modified, cursor, last_success_at | UQ feed_url |
| runs | run_key, trigger_type, slot_at, started_at, finished_at, status, counts JSON, error | UQ run_key, index status and slot_at |
| leases | name, owner_token, expires_at | PK name |
| fetches | run_id FK runs, source_id FK sources, status, http_code, attempts, counts JSON, error | UQ run_id + source_id |
| stories | entity, event_type, normalized_headline, first_seen_at | index entity + event_type + first_seen_at |
| articles | source_id FK sources, story_id FK stories, original_url, canonical_url, title, published_at, discovered_at, validated_at, status | UQ canonical_url, index status + published_at |
| revisions | article_id FK articles, content_hash, title, excerpt, observed_at, event_version | UQ article_id + content_hash |
| article_categories | article_id FK articles, category_id FK categories | composite PK |
| analyses | revision_id FK revisions, model, prompt_version, summary, impact, evidence JSON, score, components JSON, scoring_version | UQ revision_id + model + prompt_version + scoring_version |
| opportunities | analysis_id FK analyses, problem, audience, solution, validation | index analysis_id |
| digests | run_id FK runs, user_id FK users, status, generated_at | UQ run_id + user_id |
| digest_items | digest_id FK digests, revision_id FK revisions, analysis_id FK analyses nullable, rank, score | PK digest_id + revision_id, UQ digest_id + rank |
| deliveries | digest_id FK digests, channel, idempotency_key, payload_hash, payload, state, attempts, next_attempt_at, lease_until, provider_id, accepted_at | UQ digest_id + channel, UQ idempotency_key, index state + next_attempt_at |
| story_receipts | user_id FK users, story_id FK stories, event_version, channel, delivery_id FK deliveries, state | UQ user_id + story_id + event_version + channel |
| user_articles | user_id FK users, article_id FK articles, read_at, bookmarked_at | composite PK |
| usage | run_id FK runs, provider, units, estimated_cost_micros, currency | index run_id + provider |

Use a stable event_version across syndicated articles. Acquire receipt uniqueness in the digest transaction. SQLite uses short BEGIN IMMEDIATE claims and PostgreSQL uses row locks for queued work. Keep sent history and article metadata 90 days, preserve bookmarks and referenced rows, purge rendered payloads after reconciliation. Back up daily with SQLite backup API or managed PostgreSQL snapshots. Test restore before launch.

## 7. Internal REST API

Base path /api/v1. JSON, ISO 8601 timestamps with offset, stable cursor pagination, default 25 items and maximum 100. Local API binds to loopback. Protect private routes with authenticated sessions, CSRF checks for mutations and admin authorization for operations. No public trigger URL required.

| Method and route | Input | Response |
|---|---|---|
| GET /health/live | none | 200 process status |
| GET /health/ready | none | 200 or 503 database and migration status |
| GET /articles | q, category, source_id, from, to, min_score, cursor, limit | article cards and next_cursor |
| GET /articles/{id} | article id | source URL, timestamps, summary, evidence, impact and related coverage |
| PUT /articles/{id}/state | read, bookmarked | current user flags |
| GET /categories | none | available categories |
| GET /opportunities | category, cursor | hypotheses with source links |
| GET /digests | date, cursor | digest history |
| GET /digests/{id} | digest id | ordered items and channel status |
| GET /runs | status, cursor | timing, totals, next slot |
| GET /runs/{id} | run id | per-source results and sanitized errors |
| POST /runs | Idempotency-Key header, mode scan or dry_run | 202 queued run ID, dry_run never sends |
| POST /runs/{id}/retry | Idempotency-Key header | 202 linked recovery run, reuse delivery checks |
| GET /scheduler | none | enabled, sends_enabled, last and next run |
| PATCH /scheduler | enabled or sends_enabled | updated settings |
| GET /sources | none | source health and configuration |
| POST /sources | name, kind, feed_url | 201 validated source |
| PATCH /sources/{id} | enabled, credibility | updated source |
| GET /preferences | none | current filters and channels |
| PATCH /preferences | categories, min_score, quiet_hours, max_items | validated preferences |
| POST /webhooks/email | optional signed provider event | 204 after deduplicating event ID |

Add scheduler_settings singleton for enabled and sends_enabled flags, and webhook_events with unique provider_event_id, received_at and delivery_id if webhooks are enabled. Manual job request keys map to runs.run_key. Return 401 for missing authentication, 403 for denied access, 404 for unknown IDs, 409 for conflicting request keys, 422 for invalid inputs and 429 for throttling. Log request IDs. Generate OpenAPI schema from FastAPI.

Example article response using illustrative values

~~~json
{
  "id": "be801f1c-5acc-4189-9e85-73254baa83a5",
  "title": "Example product release",
  "source": "Example company",
  "url": "https://example.com/news/release",
  "published_at": "2026-12-27T03:45:00Z",
  "categories": ["saas"],
  "score": 87,
  "summary": "The publisher announced a product release.",
  "summary_kind": "source_excerpt",
  "opportunity": null
}
~~~

## 8. External integrations

| Integration | Contract | Setup |
|---|---|---|
| RSS/Atom | GET configured feed, conditional headers, 200 or 304 | Verify each source |
| Article URL | HEAD or bounded GET | Public publisher URL only |
| Email | POST https://api.resend.com/emails with bearer token, Idempotency-Key, from, to, subject, html, text | Verified sender, recipient and API key |
| AI | Optional provider adapter summarize(revision) returning validated JSON | Provider account, key, model, budget |
| News search | Optional search(query, published_after, cursor) | Licensed provider and quotas |
| Alerts | Hosted monitor checks last successful run age | Separate alert channel for mail failure |

[Email API reference](https://resend.com/docs/api-reference/emails/send-email). Verify provider contracts in staging. Keep recipient addresses, credentials and article bodies out of logs.

## 9. Delivery sequence and acceptance gates

| Stage | Engineering tasks | Exit test |
|---|---|---|
| A1 Foundation | Lock packages, create migrations, fixtures, CLI, fake clock | Clean Windows installation and rollback test |
| A2 Collector | Implement feeds, timestamps, URL validation, clustering | Three pilot feeds, then 15 validated sources, reject exactly 24h and future timestamps |
| A3 Automation | Add leases, tick, retries, email outbox | Replay same slot, simulate crash and laptop sleep, one accepted test digest |
| B Intelligence | Add scoring, summaries, opportunity analysis, budget guard | Compare with labeled dataset, no invented links, fallback works |
| C Dashboard | Add API, authentication, feed, bookmarks and admin controls | Owner sees correct links, settings and run history |
| D Production | Move to hosted PostgreSQL, migrate data, disable local schedule before cutover | Verify counts and receipts, restore backup, observe 24 consecutive slots over 48 hours |

Test DST-independent IST midnight rollover, missing dates, delayed feeds, 304 responses, 429 backoff, source outages, overlapping workers, database lock expiry, provider timeout after acceptance, expiring queued messages and disabled sending. Track total fetched, eligible, rejected by reason, duplicates, sent, failed, latency and spend. Alert after a missed slot plus 15 minutes, complete source failure, repeated mail errors or budget exhaustion. Target p95 under 10 minutes per scan and fewer than 5% repeated stories on reviewed digests.

This plan does not install packages, register Windows jobs, create cloud accounts or send messages.