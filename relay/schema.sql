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

-- Each revision is unguessable and survives restart. Retired facts keep no copy of the text.
CREATE TABLE IF NOT EXISTS memory_versions(
  revision TEXT PRIMARY KEY, note INTEGER NOT NULL, changed INTEGER NOT NULL,
  expires INTEGER, retired INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS active_memory ON memory_versions(note) WHERE retired IS NULL;
CREATE INDEX IF NOT EXISTS expiring_memory ON memory_versions(expires) WHERE retired IS NULL AND expires IS NOT NULL;
INSERT OR IGNORE INTO memory_versions(revision,note,changed)
  SELECT lower(hex(randomblob(16))),id,created FROM memory;
CREATE TABLE IF NOT EXISTS context_refs(
  event INTEGER REFERENCES inbox(id), kind TEXT NOT NULL, ref INTEGER NOT NULL,
  revision TEXT NOT NULL, destination TEXT NOT NULL,
  PRIMARY KEY(event,kind,ref)
);
CREATE INDEX IF NOT EXISTS context_origin ON context_refs(kind,ref);
CREATE TABLE IF NOT EXISTS invalid_context(event INTEGER PRIMARY KEY, reason TEXT NOT NULL);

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

-- The logical step survives both a new Pi process and a new delivery attempt.
CREATE TABLE IF NOT EXISTS tool_steps (
  id TEXT PRIMARY KEY, ticket INTEGER NOT NULL REFERENCES tickets(id), step INTEGER NOT NULL,
  name TEXT NOT NULL, version TEXT NOT NULL, effect TEXT NOT NULL, target TEXT NOT NULL,
  fingerprint TEXT NOT NULL, state TEXT NOT NULL, created INTEGER NOT NULL, updated INTEGER NOT NULL,
  approval INTEGER REFERENCES inbox(id), evidence TEXT, delivery INTEGER REFERENCES outbox(id),
  UNIQUE(ticket,step)
);
CREATE INDEX IF NOT EXISTS step_progress ON tool_steps(state,ticket);
CREATE TABLE IF NOT EXISTS pending_delivery (
  ticket INTEGER PRIMARY KEY REFERENCES tickets(id), attempt INTEGER NOT NULL, result TEXT NOT NULL,
  created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tool_connections (
  kind TEXT PRIMARY KEY, revision TEXT NOT NULL, data TEXT NOT NULL, created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tool_switches (
  name TEXT PRIMARY KEY, enabled INTEGER NOT NULL, revision INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pending_proofs (
  ticket INTEGER PRIMARY KEY REFERENCES pending_delivery(ticket) ON DELETE CASCADE,
  event INTEGER NOT NULL REFERENCES inbox(id), versions TEXT NOT NULL, readback TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tool_origins (
  event INTEGER NOT NULL REFERENCES inbox(id), kind TEXT NOT NULL, revision TEXT NOT NULL,
  PRIMARY KEY(event,kind)
);
CREATE TABLE IF NOT EXISTS tool_decisions (
  review INTEGER PRIMARY KEY REFERENCES reviews(event), step TEXT NOT NULL UNIQUE REFERENCES tool_steps(id),
  snapshot TEXT NOT NULL, expires INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS skills (
  name TEXT PRIMARY KEY, revision TEXT NOT NULL, manifest TEXT NOT NULL, enabled INTEGER NOT NULL,
  installed INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS child_checks (
  id TEXT PRIMARY KEY, ticket INTEGER REFERENCES tickets(id), step TEXT REFERENCES tool_steps(id),
  skill TEXT NOT NULL, role TEXT NOT NULL, state TEXT NOT NULL, basis TEXT NOT NULL,
  started INTEGER NOT NULL, deadline INTEGER NOT NULL, updated INTEGER, outcome TEXT,
  UNIQUE(step,role)
);

-- Time and coverage are properties of follows. No account or provider secrets in checkpoints.
CREATE TABLE IF NOT EXISTS timer_clock (
  follow INTEGER PRIMARY KEY REFERENCES follows(id), timezone TEXT NOT NULL, local_clock TEXT NOT NULL,
  weekday INTEGER NOT NULL, checked INTEGER, delivered INTEGER, missed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS timer_issues (
  follow INTEGER PRIMARY KEY REFERENCES timer_clock(follow), anchor INTEGER NOT NULL,
  observed INTEGER NOT NULL, recheck INTEGER NOT NULL, problem TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS watch_coverage (
  follow INTEGER PRIMARY KEY REFERENCES follows(id), generation TEXT NOT NULL,
  checked INTEGER, covered_from INTEGER, covered_to INTEGER, next_check INTEGER,
  failures INTEGER NOT NULL DEFAULT 0, gap INTEGER, problem TEXT, count INTEGER DEFAULT 0, cursor TEXT
);
CREATE TABLE IF NOT EXISTS watch_versions (
  follow INTEGER REFERENCES follows(id), identity TEXT, version TEXT NOT NULL,
  stamp INTEGER NOT NULL, state TEXT NOT NULL, serial INTEGER NOT NULL, PRIMARY KEY(follow,identity)
);
CREATE TABLE IF NOT EXISTS weather_rules (
  follow INTEGER PRIMARY KEY REFERENCES follows(id), place TEXT NOT NULL, threshold REAL NOT NULL,
  via TEXT NOT NULL, last_known TEXT, last_alert TEXT, revision TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS weather_readings (
  follow INTEGER PRIMARY KEY REFERENCES weather_rules(follow) ON DELETE CASCADE,
  night TEXT NOT NULL, low REAL NOT NULL, checked INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS missed_checks (
  follow INTEGER NOT NULL REFERENCES follows(id), start INTEGER NOT NULL, end INTEGER NOT NULL,
  reason TEXT NOT NULL, PRIMARY KEY(follow,start)
);
CREATE TABLE IF NOT EXISTS attention_windows (
  notice INTEGER PRIMARY KEY REFERENCES outbox(id), follow INTEGER REFERENCES follows(id),
  version TEXT NOT NULL, deadline INTEGER NOT NULL, exception INTEGER NOT NULL, handled INTEGER
);
CREATE TABLE IF NOT EXISTS suggestion_sources (
  event INTEGER PRIMARY KEY REFERENCES inbox(id), enabled INTEGER NOT NULL, captured INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS suggestions (
  id INTEGER PRIMARY KEY, event INTEGER NOT NULL REFERENCES inbox(id), kind TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending', created INTEGER NOT NULL, expires INTEGER NOT NULL,
  revision TEXT NOT NULL, note INTEGER, follow INTEGER, conflict INTEGER, UNIQUE(event,kind)
);
CREATE TABLE IF NOT EXISTS muted_suggestions(
  kind TEXT PRIMARY KEY, until_at INTEGER NOT NULL
);




-- A re-pair creates a new generation. Old callbacks never target it.
CREATE TABLE IF NOT EXISTS channel_pairs(
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL, account TEXT NOT NULL, owner TEXT NOT NULL,
 created INTEGER NOT NULL, revoked INTEGER, seen INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS channel_live ON channel_pairs(kind,account) WHERE revoked IS NULL;
CREATE TABLE IF NOT EXISTS channel_messages(
 event INTEGER PRIMARY KEY REFERENCES inbox(id), pair INTEGER REFERENCES channel_pairs(id),
 original TEXT UNIQUE NOT NULL, ticket INTEGER UNIQUE REFERENCES tickets(id)
);
CREATE TABLE IF NOT EXISTS channel_routes(
 follow INTEGER PRIMARY KEY REFERENCES follows(id), pair INTEGER REFERENCES channel_pairs(id),
 title TEXT NOT NULL, created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS channel_delivery(
 id INTEGER PRIMARY KEY, pair INTEGER NOT NULL REFERENCES channel_pairs(id), outbox INTEGER UNIQUE REFERENCES outbox(id),
 follow INTEGER REFERENCES follows(id), state TEXT NOT NULL, updated INTEGER NOT NULL, token TEXT, expires INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS channel_outgoing ON channel_delivery(pair,state,id);
CREATE TABLE IF NOT EXISTS channel_proofs(nonce TEXT PRIMARY KEY, expires INTEGER NOT NULL);
