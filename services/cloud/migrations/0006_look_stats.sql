CREATE TABLE look_stats (
  look_id TEXT PRIMARY KEY,
  install_count INTEGER NOT NULL DEFAULT 0 CHECK(install_count>=0),
  favorite_count INTEGER NOT NULL DEFAULT 0 CHECK(favorite_count>=0),
  updated_at INTEGER NOT NULL
);
CREATE TABLE look_favorites (
  look_id TEXT NOT NULL,
  install_key TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  PRIMARY KEY(look_id,install_key)
);
CREATE INDEX look_favorites_look ON look_favorites(look_id);
CREATE TABLE look_installs (
  event_id TEXT PRIMARY KEY,
  look_id TEXT NOT NULL,
  install_key TEXT NOT NULL,
  day TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE UNIQUE INDEX look_installs_dedup ON look_installs(look_id,install_key,day);
CREATE INDEX look_installs_day_key ON look_installs(day,install_key);
