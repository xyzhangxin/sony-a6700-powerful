PRAGMA foreign_keys = ON;
CREATE TABLE budgets (
  day TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('feedback','install')),
  max_count INTEGER NOT NULL CHECK(max_count>=0), max_bytes INTEGER NOT NULL CHECK(max_bytes>=0),
  used_count INTEGER NOT NULL DEFAULT 0, used_bytes INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(day,kind)
);
CREATE TABLE installations (
  install_key TEXT PRIMARY KEY, delete_hash TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('active','deleted')),
  first_at INTEGER NOT NULL, last_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
  app_version TEXT, platform TEXT, arch TEXT, channel TEXT, consent_version TEXT
);
CREATE TABLE installation_days (
  day TEXT NOT NULL, install_key TEXT NOT NULL REFERENCES installations(install_key) ON DELETE CASCADE,
  app_version TEXT NOT NULL, platform TEXT NOT NULL, arch TEXT NOT NULL, channel TEXT NOT NULL,
  last_at INTEGER NOT NULL, PRIMARY KEY(day,install_key)
);
CREATE TABLE daily_metrics (
  day TEXT NOT NULL, platform TEXT NOT NULL, channel TEXT NOT NULL,
  new_instances INTEGER NOT NULL, definition_version INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY(day,platform,channel)
);
CREATE TABLE feedback (
  feedback_id TEXT PRIMARY KEY, body_sha256 TEXT NOT NULL, delete_hash TEXT NOT NULL, object_key TEXT NOT NULL,
  bytes INTEGER NOT NULL CHECK(bytes BETWEEN 1 AND 1048576),
  state TEXT NOT NULL CHECK(state IN ('pending','ready','deleting','deleted','failed')),
  triage TEXT NOT NULL DEFAULT 'new' CHECK(triage IN ('new','triaged','resolved')),
  schema_version INTEGER NOT NULL, app_version TEXT NOT NULL, core_version TEXT NOT NULL,
  platform TEXT NOT NULL, arch TEXT NOT NULL, channel TEXT NOT NULL, error_code TEXT NOT NULL, stage_id TEXT NOT NULL,
  created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL
);
CREATE INDEX feedback_expiry ON feedback(state,expires_at);
CREATE INDEX feedback_created ON feedback(created_at,feedback_id);
CREATE INDEX days_window ON installation_days(day,platform,channel);
CREATE TABLE admin_audit (
  id TEXT PRIMARY KEY, actor_hash TEXT NOT NULL, action TEXT NOT NULL, feedback_id TEXT, at INTEGER NOT NULL
);
-- A request cannot reserve beyond the global persisted budget, including races.
-- Triggers and insertion commit or roll back together. Retries never INSERT twice.
CREATE TRIGGER feedback_budget BEFORE INSERT ON feedback BEGIN
  SELECT RAISE(ABORT,'budget_exhausted') WHERE NOT EXISTS (
    SELECT 1 FROM budgets WHERE day=date(NEW.created_at,'unixepoch') AND kind='feedback'
      AND used_count<max_count AND used_bytes+NEW.bytes<=max_bytes);
  UPDATE budgets SET used_count=used_count+1,used_bytes=used_bytes+NEW.bytes
    WHERE day=date(NEW.created_at,'unixepoch') AND kind='feedback';
END;
CREATE TRIGGER installation_budget BEFORE INSERT ON installations BEGIN
  SELECT RAISE(ABORT,'budget_exhausted') WHERE NOT EXISTS (
    SELECT 1 FROM budgets WHERE day=date(NEW.first_at,'unixepoch') AND kind='install' AND used_count<max_count);
  UPDATE budgets SET used_count=used_count+1 WHERE day=date(NEW.first_at,'unixepoch') AND kind='install';
END;
CREATE TRIGGER installation_metric AFTER INSERT ON installations WHEN NEW.state='active' BEGIN
  INSERT INTO daily_metrics(day,platform,channel,new_instances)
    VALUES(date(NEW.first_at,'unixepoch'),NEW.platform,NEW.channel,1)
    ON CONFLICT(day,platform,channel) DO UPDATE SET new_instances=new_instances+1;
END;
