PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tickets (
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, agent TEXT NOT NULL, horizon TEXT NOT NULL,
 stage TEXT NOT NULL, prompt TEXT NOT NULL, created INTEGER NOT NULL, ended INTEGER,
 result TEXT NOT NULL DEFAULT '', parent INTEGER REFERENCES tickets(id), attempt INTEGER NOT NULL DEFAULT 0
);
-- A Pi grant/checkpoint is memory-only. Never reinterpret its ticket as
-- a plain local request when a different process opens the database.
CREATE TABLE IF NOT EXISTS pi_tickets (
 ticket INTEGER PRIMARY KEY REFERENCES tickets(id)
);
CREATE TABLE IF NOT EXISTS follows (
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, due INTEGER NOT NULL,
 cadence TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'active', created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS inbox (
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL, source TEXT NOT NULL, thread TEXT NOT NULL,
 dedup TEXT NOT NULL, body TEXT NOT NULL, created INTEGER NOT NULL, due INTEGER,
 lane TEXT NOT NULL, weight INTEGER NOT NULL, status TEXT NOT NULL, outcome TEXT NOT NULL,
 reason TEXT NOT NULL DEFAULT '', feedback TEXT NOT NULL DEFAULT '', learned INTEGER NOT NULL DEFAULT 0,
 ticket INTEGER REFERENCES tickets(id), follow INTEGER REFERENCES follows(id), UNIQUE(source,dedup)
);
CREATE INDEX IF NOT EXISTS pending ON inbox(status,thread);
CREATE TABLE IF NOT EXISTS outbox (
 id INTEGER PRIMARY KEY, event INTEGER NOT NULL REFERENCES inbox(id), ticket INTEGER REFERENCES tickets(id),
 promise INTEGER REFERENCES follows(id), purpose TEXT NOT NULL, body TEXT NOT NULL,
 exit TEXT NOT NULL, reason TEXT NOT NULL, active INTEGER NOT NULL, created INTEGER NOT NULL,
 published INTEGER, displayed INTEGER, digest INTEGER REFERENCES outbox(id)
);
CREATE INDEX IF NOT EXISTS sent ON outbox(published,active);
CREATE TABLE IF NOT EXISTS outbox_refs (
 outbox INTEGER NOT NULL REFERENCES outbox(id), event INTEGER NOT NULL REFERENCES inbox(id),
 PRIMARY KEY(outbox,event)
);
CREATE TABLE IF NOT EXISTS memory (
 id INTEGER PRIMARY KEY, body TEXT NOT NULL, created INTEGER NOT NULL, source TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS policies (
 id INTEGER PRIMARY KEY, source TEXT NOT NULL, kind TEXT NOT NULL, choice TEXT NOT NULL,
 mode TEXT NOT NULL DEFAULT 'observe', seen INTEGER NOT NULL DEFAULT 0, UNIQUE(source,kind)
);
CREATE TABLE IF NOT EXISTS ideas (
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, reason TEXT NOT NULL, policy INTEGER REFERENCES policies(id),
 status TEXT NOT NULL DEFAULT 'open', UNIQUE(policy)
);
CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY, action TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS evals (
 event INTEGER PRIMARY KEY REFERENCES inbox(id), horizon TEXT NOT NULL, reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS inputs (
 event INTEGER PRIMARY KEY REFERENCES inbox(id), ticket INTEGER NOT NULL REFERENCES tickets(id),
 body TEXT NOT NULL, applied INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS attachments (
 event INTEGER PRIMARY KEY REFERENCES inbox(id), name TEXT NOT NULL, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
 first_event INTEGER PRIMARY KEY REFERENCES inbox(id), last_event INTEGER NOT NULL REFERENCES inbox(id),
 ticket INTEGER REFERENCES tickets(id), summary TEXT NOT NULL, created INTEGER NOT NULL
);

-- Each question keeps the exact handoff even when its ticket is continued.
CREATE TABLE IF NOT EXISTS reviews (
 event INTEGER PRIMARY KEY REFERENCES inbox(id),
 ticket INTEGER NOT NULL REFERENCES tickets(id),
 agent TEXT NOT NULL, prompt TEXT NOT NULL, target TEXT NOT NULL,
 approved_by INTEGER UNIQUE REFERENCES inbox(id), attempt INTEGER,
 UNIQUE(ticket,attempt)
);

-- A topic is the user's goal. Events, work and calendar occurrences keep
-- independent lifetimes, including when the result arrives before a reminder.
CREATE TABLE IF NOT EXISTS turns (
 event INTEGER PRIMARY KEY REFERENCES inbox(id), topic TEXT NOT NULL, deliverable INTEGER NOT NULL,
 note INTEGER, source TEXT NOT NULL DEFAULT '', label TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS topic_events ON turns(topic,event);
CREATE TABLE IF NOT EXISTS appointments (
 follow INTEGER PRIMARY KEY REFERENCES follows(id), topic TEXT, anchor INTEGER, job TEXT
);
CREATE TABLE IF NOT EXISTS pending_material (
 topic TEXT PRIMARY KEY, goal TEXT NOT NULL, choices TEXT NOT NULL, created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS connections (
 app TEXT PRIMARY KEY, account TEXT, label TEXT, expires INTEGER, synced INTEGER, error TEXT,
 generation TEXT, observe INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS subscription (
 follow INTEGER PRIMARY KEY REFERENCES follows(id), app TEXT, last INTEGER, previous TEXT, error TEXT
);
CREATE TABLE IF NOT EXISTS attention (
 signature TEXT PRIMARY KEY, muted_until INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS excluded_memory (event INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS separate_topics (topic TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS watch_facts (
 follow INTEGER PRIMARY KEY REFERENCES follows(id), fingerprint TEXT NOT NULL,
 stamp INTEGER NOT NULL, event INTEGER NOT NULL REFERENCES inbox(id)
);
CREATE TABLE IF NOT EXISTS watch_epochs (
 follow INTEGER PRIMARY KEY REFERENCES follows(id), revision INTEGER NOT NULL
);

-- No calendar bodies, raw event identifiers or account credentials in a reminder.
CREATE TABLE IF NOT EXISTS calendar_follows (
 follow INTEGER PRIMARY KEY REFERENCES follows(id), ref TEXT NOT NULL UNIQUE,
 baseline INTEGER NOT NULL, seen INTEGER NOT NULL, minutes INTEGER NOT NULL,
 note INTEGER, rule TEXT, revision TEXT NOT NULL, notice INTEGER REFERENCES outbox(id),
 choice TEXT, old_due INTEGER, old_start INTEGER
);
CREATE TABLE IF NOT EXISTS desktop_receipts (
 delivery INTEGER PRIMARY KEY REFERENCES outbox(id), details TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS delivery_reviews (
 event INTEGER PRIMARY KEY REFERENCES inbox(id), delivery INTEGER NOT NULL REFERENCES outbox(id)
);
