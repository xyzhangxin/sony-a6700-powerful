-- No user, device or session key. A random receipt identifies a single submission.
CREATE TABLE IF NOT EXISTS pb_web (
  receipt TEXT PRIMARY KEY, day TEXT NOT NULL, created_at INTEGER NOT NULL,
  kind TEXT NOT NULL, web TEXT NOT NULL, core TEXT NOT NULL,
  action TEXT NOT NULL, result TEXT NOT NULL, code TEXT NOT NULL, detail TEXT
);
CREATE INDEX IF NOT EXISTS pb_web_day ON pb_web(day,kind,web,core,action,result,code);
CREATE INDEX IF NOT EXISTS pb_web_retention ON pb_web(created_at);
