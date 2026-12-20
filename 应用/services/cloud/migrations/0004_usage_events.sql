CREATE TABLE usage_events (
  event_id TEXT PRIMARY KEY,
  install_key TEXT NOT NULL REFERENCES installations(install_key) ON DELETE CASCADE,
  body_sha256 TEXT NOT NULL,
  day TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('page_view','flash_success','operation_error')),
  page TEXT,
  action TEXT,
  app_version TEXT NOT NULL,
  platform TEXT NOT NULL,
  received_at INTEGER NOT NULL
);
CREATE INDEX usage_window ON usage_events(day,kind,install_key);
CREATE TRIGGER usage_event_limit BEFORE INSERT ON usage_events
WHEN NOT EXISTS(SELECT 1 FROM usage_events WHERE event_id=NEW.event_id)
BEGIN
  SELECT RAISE(ABORT,'budget_exhausted') WHERE
    (SELECT COUNT(*) FROM usage_events WHERE day=NEW.day AND install_key=NEW.install_key)>=2000
    OR (SELECT COUNT(*) FROM usage_events WHERE day=NEW.day)>=100000;
END;
