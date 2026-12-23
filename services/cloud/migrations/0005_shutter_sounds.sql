CREATE TABLE shutter_sound_budgets (
  day TEXT PRIMARY KEY,
  max_count INTEGER NOT NULL CHECK(max_count>=0),
  used_count INTEGER NOT NULL DEFAULT 0 CHECK(used_count>=0)
);
CREATE TABLE shutter_sounds (
  sound_id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  author TEXT NOT NULL DEFAULT '',
  tags_json TEXT NOT NULL DEFAULT '[]',
  license TEXT NOT NULL DEFAULT 'CC0-1.0',
  object_key TEXT NOT NULL,
  wav_sha256 TEXT NOT NULL,
  bytes INTEGER NOT NULL CHECK(bytes BETWEEN 46 AND 131072),
  duration_ms INTEGER NOT NULL CHECK(duration_ms BETWEEN 1 AND 2000),
  sample_rate INTEGER NOT NULL CHECK(sample_rate=24000),
  channels INTEGER NOT NULL CHECK(channels=1),
  bit_depth INTEGER NOT NULL CHECK(bit_depth=16),
  delete_hash TEXT NOT NULL,
  uploader_key TEXT NOT NULL,
  uploader_day TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','published','hidden','deleting','deleted')),
  install_count INTEGER NOT NULL DEFAULT 0 CHECK(install_count>=0),
  favorite_count INTEGER NOT NULL DEFAULT 0 CHECK(favorite_count>=0),
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE INDEX shutter_sounds_state_created ON shutter_sounds(state,created_at DESC,sound_id DESC);
CREATE INDEX shutter_sounds_state_popular ON shutter_sounds(state,install_count DESC,favorite_count DESC,created_at DESC);
CREATE INDEX shutter_sounds_wav_sha256 ON shutter_sounds(wav_sha256,state);
CREATE INDEX shutter_sounds_uploader_day ON shutter_sounds(uploader_key,uploader_day);
CREATE TABLE shutter_sound_builtin_stats (
  sound_id TEXT PRIMARY KEY,
  install_count INTEGER NOT NULL DEFAULT 0 CHECK(install_count>=0),
  favorite_count INTEGER NOT NULL DEFAULT 0 CHECK(favorite_count>=0),
  updated_at INTEGER NOT NULL
);
CREATE TABLE shutter_sound_favorites (
  sound_id TEXT NOT NULL,
  install_key TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  PRIMARY KEY(sound_id,install_key)
);
CREATE INDEX shutter_sound_favorites_sound ON shutter_sound_favorites(sound_id);
CREATE TABLE shutter_sound_installs (
  event_id TEXT PRIMARY KEY,
  sound_id TEXT NOT NULL,
  install_key TEXT NOT NULL,
  day TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE UNIQUE INDEX shutter_sound_installs_dedup ON shutter_sound_installs(sound_id,install_key,day);
CREATE INDEX shutter_sound_installs_day_key ON shutter_sound_installs(day,install_key);
CREATE TRIGGER shutter_sound_upload_budget BEFORE INSERT ON shutter_sounds BEGIN
  SELECT RAISE(ABORT,'budget_exhausted') WHERE NOT EXISTS (
    SELECT 1 FROM shutter_sound_budgets WHERE day=NEW.uploader_day AND used_count<max_count
  ) OR (
    SELECT COUNT(*) FROM shutter_sounds WHERE uploader_key=NEW.uploader_key AND uploader_day=NEW.uploader_day
  )>=20;
  UPDATE shutter_sound_budgets SET used_count=used_count+1 WHERE day=NEW.uploader_day;
END;
