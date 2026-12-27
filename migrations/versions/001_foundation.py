from alembic import op

revision = "001"
down_revision = None
tables = {
    "users": "email TEXT NOT NULL UNIQUE, timezone TEXT DEFAULT 'Asia/Kolkata', active INTEGER DEFAULT 1, created_at INTEGER",
    "preferences": "user_id TEXT UNIQUE NOT NULL REFERENCES users, channels JSON, min_score INTEGER DEFAULT 50 CHECK(min_score BETWEEN 0 AND 100), max_items INTEGER DEFAULT 25 CHECK(max_items BETWEEN 1 AND 25), quiet_hours JSON",
    "categories": "slug TEXT UNIQUE NOT NULL, name TEXT NOT NULL, priority TEXT NOT NULL",
    "subscriptions": "user_id TEXT NOT NULL REFERENCES users, category_id TEXT NOT NULL REFERENCES categories, UNIQUE(user_id,category_id)",
    "sources": "name TEXT NOT NULL, kind TEXT NOT NULL, feed_url TEXT NOT NULL UNIQUE, enabled INTEGER DEFAULT 1, credibility INTEGER, etag TEXT, last_modified TEXT, cursor TEXT, last_success_at INTEGER",
    "runs": "run_key TEXT UNIQUE NOT NULL, trigger_type TEXT, slot_at INTEGER, started_at INTEGER, finished_at INTEGER, status TEXT NOT NULL, counts JSON, error TEXT",
    "leases": "name TEXT UNIQUE NOT NULL, owner_token TEXT NOT NULL, expires_at INTEGER NOT NULL",
    "fetches": "run_id TEXT NOT NULL REFERENCES runs, source_id TEXT NOT NULL REFERENCES sources, status TEXT, http_code INTEGER, attempts INTEGER, counts JSON, error TEXT, UNIQUE(run_id,source_id)",
    "stories": "entity TEXT, event_type TEXT, normalized_headline TEXT, first_seen_at INTEGER",
    "articles": "source_id TEXT NOT NULL REFERENCES sources, story_id TEXT REFERENCES stories, original_url TEXT NOT NULL, canonical_url TEXT NOT NULL UNIQUE, title TEXT NOT NULL, published_at INTEGER NOT NULL, discovered_at INTEGER NOT NULL, validated_at INTEGER, status TEXT NOT NULL",
    "revisions": "article_id TEXT NOT NULL REFERENCES articles, content_hash TEXT NOT NULL, title TEXT, excerpt TEXT, observed_at INTEGER, event_version TEXT, UNIQUE(article_id,content_hash)",
    "article_categories": "article_id TEXT NOT NULL REFERENCES articles, category_id TEXT NOT NULL REFERENCES categories, UNIQUE(article_id,category_id)",
    "analyses": "revision_id TEXT NOT NULL REFERENCES revisions, model TEXT, prompt_version TEXT, summary TEXT, impact TEXT, evidence JSON, score INTEGER CHECK(score BETWEEN 0 AND 100), components JSON, scoring_version TEXT, UNIQUE(revision_id,model,prompt_version,scoring_version)",
    "opportunities": "analysis_id TEXT NOT NULL REFERENCES analyses, problem TEXT, audience TEXT, solution TEXT, validation TEXT",
    "digests": "run_id TEXT NOT NULL REFERENCES runs, user_id TEXT NOT NULL REFERENCES users, status TEXT, generated_at INTEGER, UNIQUE(run_id,user_id)",
    "digest_items": "digest_id TEXT NOT NULL REFERENCES digests, revision_id TEXT NOT NULL REFERENCES revisions, analysis_id TEXT REFERENCES analyses, rank INTEGER NOT NULL, score INTEGER, UNIQUE(digest_id,revision_id), UNIQUE(digest_id,rank)",
    "deliveries": "digest_id TEXT NOT NULL REFERENCES digests, channel TEXT NOT NULL, idempotency_key TEXT NOT NULL UNIQUE, payload_hash TEXT, payload TEXT, state TEXT NOT NULL, attempts INTEGER DEFAULT 0, next_attempt_at INTEGER, lease_until INTEGER, provider_id TEXT, accepted_at INTEGER, UNIQUE(digest_id,channel)",
    "story_receipts": "user_id TEXT NOT NULL REFERENCES users, story_id TEXT NOT NULL REFERENCES stories, event_version TEXT NOT NULL, channel TEXT NOT NULL, delivery_id TEXT NOT NULL REFERENCES deliveries, state TEXT, UNIQUE(user_id,story_id,event_version,channel)",
    "user_articles": "user_id TEXT NOT NULL REFERENCES users, article_id TEXT NOT NULL REFERENCES articles, read_at INTEGER, bookmarked_at INTEGER, UNIQUE(user_id,article_id)",
    "usage": "run_id TEXT NOT NULL REFERENCES runs, provider TEXT, units INTEGER, estimated_cost_micros INTEGER, currency TEXT",
    "scheduler_settings": "enabled INTEGER DEFAULT 0, sends_enabled INTEGER DEFAULT 0, CHECK(id='default')",
    "webhook_events": "provider_event_id TEXT NOT NULL UNIQUE, received_at INTEGER, delivery_id TEXT REFERENCES deliveries",
}


def upgrade():
    for name, columns in tables.items():
        op.execute(f"CREATE TABLE {name} (id TEXT NOT NULL PRIMARY KEY, {columns})")
    for table, columns in {
        "articles": "status,published_at",
        "runs": "status,slot_at",
        "stories": "entity,event_type,first_seen_at",
        "opportunities": "analysis_id",
        "deliveries": "state,next_attempt_at",
        "usage": "run_id,provider",
    }.items():
        op.execute(f"CREATE INDEX ix_{table} ON {table} ({columns})")
    op.execute("INSERT INTO scheduler_settings(id) VALUES ('default')")
    op.execute("""INSERT INTO categories(id,slug,name,priority) VALUES
('saas','saas','SaaS','P0'),
('ai','ai','AI','P0'),
('developer-tools','developer-tools','Developer tools','P0'),
('startups','startups','Startups','P0'),
('funding','funding','Funding','P0'),
('acquisitions','acquisitions','Acquisitions','P0'),
('launches','launches','Launches','P0'),
('india','india','India','P0'),
('opportunities','opportunities','Opportunities','P0'),
('cloud','cloud','Cloud','P1'),
('cybersecurity','cybersecurity','Cybersecurity','P1'),
('open-source','open-source','Open source','P1'),
('enterprise','enterprise','Enterprise','P1'),
('fintech','fintech','Fintech','P1'),
('trends','trends','Trends','P1')""")


def downgrade():
    for name in reversed(tables):
        op.drop_table(name)
