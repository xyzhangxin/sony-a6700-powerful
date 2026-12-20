PRAGMA foreign_keys = ON;
CREATE TABLE feedback_images (
  image_id TEXT PRIMARY KEY,
  feedback_id TEXT NOT NULL REFERENCES feedback(feedback_id) ON DELETE CASCADE,
  object_key TEXT NOT NULL, filename TEXT NOT NULL, content_type TEXT NOT NULL,
  bytes INTEGER NOT NULL CHECK(bytes BETWEEN 1 AND 209715200),
  sha256 TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE INDEX feedback_images_report ON feedback_images(feedback_id,created_at,image_id);
-- Each image is charged once to the same daily feedback byte budget.
CREATE TRIGGER feedback_image_budget BEFORE INSERT ON feedback_images BEGIN
  SELECT RAISE(ABORT,'budget_exhausted') WHERE NOT EXISTS (
    SELECT 1 FROM budgets WHERE day=date(NEW.created_at,'unixepoch') AND kind='feedback'
      AND used_bytes+NEW.bytes<=max_bytes);
  UPDATE budgets SET used_bytes=used_bytes+NEW.bytes
    WHERE day=date(NEW.created_at,'unixepoch') AND kind='feedback';
END;
