PRAGMA foreign_keys = ON;
CREATE TABLE feedback_artifacts (
  feedback_id TEXT PRIMARY KEY REFERENCES feedback(feedback_id) ON DELETE CASCADE,
  object_key TEXT NOT NULL, sha256 TEXT NOT NULL,
  bytes INTEGER NOT NULL CHECK(bytes BETWEEN 1 AND 5242880),
  created_at INTEGER NOT NULL
);
-- ZIP attachments use the same daily feedback byte budget, charged once per ID.
CREATE TRIGGER feedback_artifact_budget BEFORE INSERT ON feedback_artifacts BEGIN
  SELECT RAISE(ABORT,'budget_exhausted') WHERE NOT EXISTS (
    SELECT 1 FROM budgets WHERE day=date(NEW.created_at,'unixepoch') AND kind='feedback'
      AND used_bytes+NEW.bytes<=max_bytes);
  UPDATE budgets SET used_bytes=used_bytes+NEW.bytes
    WHERE day=date(NEW.created_at,'unixepoch') AND kind='feedback';
END;
