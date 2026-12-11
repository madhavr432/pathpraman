CREATE TABLE IF NOT EXISTS runs (
 run_id TEXT PRIMARY KEY, project_name TEXT NOT NULL, contract_mode TEXT NOT NULL,
 status TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
 run_id TEXT NOT NULL REFERENCES runs(run_id), task_id TEXT NOT NULL,
 agent TEXT NOT NULL, status TEXT NOT NULL, error TEXT, updated_at TEXT NOT NULL,
 PRIMARY KEY(run_id,task_id)
);
CREATE TABLE IF NOT EXISTS review_events (
 event_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES runs(run_id),
 finding_id TEXT NOT NULL, reviewer TEXT NOT NULL, decision TEXT NOT NULL,
 note TEXT, corrected_value TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS review_lookup ON review_events(run_id,finding_id,event_id);

CREATE TABLE IF NOT EXISTS run_telemetry (
 run_id TEXT PRIMARY KEY REFERENCES runs(run_id), stage TEXT NOT NULL,
 completed_units INTEGER, total_units INTEGER, ram_mb REAL, vram_mb REAL,
 model TEXT, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS completeness_events (
 event_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES runs(run_id),
 category TEXT NOT NULL, reviewer TEXT NOT NULL, decision TEXT NOT NULL,
 note TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS judgement_items (
 run_id TEXT NOT NULL REFERENCES runs(run_id), item_id TEXT NOT NULL,
 title TEXT NOT NULL, source_ref TEXT, PRIMARY KEY(run_id,item_id)
);
CREATE TABLE IF NOT EXISTS judgement_events (
 event_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, item_id TEXT NOT NULL,
 reviewer TEXT NOT NULL, decision TEXT NOT NULL, note TEXT, created_at TEXT NOT NULL,
 FOREIGN KEY(run_id,item_id) REFERENCES judgement_items(run_id,item_id)
);
CREATE TABLE IF NOT EXISTS revalidation_queue (
 event_id INTEGER PRIMARY KEY REFERENCES review_events(event_id),
 run_id TEXT NOT NULL REFERENCES runs(run_id), finding_id TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('pending','running','completed','failed')),
 result_finding_id TEXT, note TEXT, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS revalidation_lookup ON revalidation_queue(run_id,status);

CREATE TABLE IF NOT EXISTS revision_links (
 link_id INTEGER PRIMARY KEY AUTOINCREMENT,
 run_id TEXT NOT NULL REFERENCES runs(run_id), finding_id TEXT NOT NULL,
 prior_run_id TEXT NOT NULL REFERENCES runs(run_id), prior_finding_id TEXT NOT NULL,
 reviewer TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(run_id,finding_id,prior_run_id,prior_finding_id),
 CHECK(run_id<>prior_run_id)
);
