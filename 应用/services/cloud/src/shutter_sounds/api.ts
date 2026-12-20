import type {Env} from '../types';
import {
  day,
  deleteToken,
  digest,
  equal,
  fail,
  installKey,
  json,
  limited,
  now,
  numberConfig,
  readJson,
} from '../contracts/http';
import {
  shutterSoundFavorite,
  shutterSoundInstall,
  shutterSoundUpload,
  UUID,
} from '../contracts/validation';
import {
  decodeBase64Strict,
  MAX_WAV_INPUT_BYTES,
  normalizePlainText,
  normalizeSlotTitle,
  normalizeTags,
  validateAndCanonicalizeWav,
} from './wav';

export const BUILTIN_SOUND_IDS = new Set([
  '336BFC4B-BBDB-4285-ADDF-353B4D2223F9',
  '9A2DB6E8-7A5F-4D5B-B57E-71323E52122A',
  'D0C80002-0000-4000-8000-000000000002',
  '1C5A4886-53D4-4B3A-BEB2-31025EC74BB0',
  'demo-0',
  'demo-1',
  'demo-2',
]);

export interface ShutterSoundRow {
  sound_id: string;
  title: string;
  description: string;
  author: string;
  tags_json: string;
  license: string;
  object_key: string;
  wav_sha256: string;
  bytes: number;
  duration_ms: number;
  sample_rate: number;
  channels: number;
  bit_depth: number;
  delete_hash: string;
  uploader_key: string;
  uploader_day: string;
  state: 'pending' | 'published' | 'hidden' | 'deleting' | 'deleted';
  install_count: number;
  favorite_count: number;
  created_at: number;
  updated_at: number;
}

export async function readShutterSoundBytes(
  env: Env,
  row: {object_key: string; wav_sha256: string; bytes: number},
): Promise<Uint8Array> {
  const object = await env.SHUTTER_SOUNDS.get(row.object_key);
  if (!object) fail(503, 'storage_unavailable');
  const bytes = new Uint8Array(await object.arrayBuffer());
  if (bytes.byteLength !== row.bytes || (await digest(bytes)) !== row.wav_sha256) {
    fail(503, 'storage_unavailable');
  }
  return bytes;
}

export async function eraseShutterSound(env: Env, row: {sound_id: string; object_key: string}): Promise<void> {
  const at = now();
  await env.DB.batch([
    env.DB.prepare(
      "UPDATE shutter_sounds SET state='deleting',favorite_count=0,updated_at=? WHERE sound_id=? AND state NOT IN ('deleted','deleting')",
    ).bind(at, row.sound_id),
    env.DB.prepare('DELETE FROM shutter_sound_favorites WHERE sound_id=?').bind(row.sound_id),
  ]);
  await env.SHUTTER_SOUNDS.delete(row.object_key);
  await env.DB.prepare("UPDATE shutter_sounds SET state='deleted',updated_at=? WHERE sound_id=? AND state='deleting'")
    .bind(now(), row.sound_id)
    .run();
}

export function publicSound(row: ShutterSoundRow) {
  let tags: string[] = [];
  try {
    const parsed = JSON.parse(row.tags_json);
    if (Array.isArray(parsed)) tags = parsed.filter((x): x is string => typeof x === 'string');
  } catch {
    tags = [];
  }
  return {
    sound_id: row.sound_id,
    title: row.title,
    description: row.description,
    author: row.author || '匿名',
    tags,
    license: row.license,
    wav_sha256: row.wav_sha256,
    bytes: row.bytes,
    duration_ms: row.duration_ms,
    sample_rate: row.sample_rate,
    channels: row.channels,
    bit_depth: row.bit_depth,
    install_count: row.install_count,
    favorite_count: row.favorite_count,
    created_at: row.created_at,
  };
}

function ensureEnabled(env: Env): void {
  if (env.SHUTTER_SOUNDS_ENABLED !== 'true') fail(503, 'shutter_sounds_paused');
}

async function ensureUploadBudget(env: Env, at: number): Promise<void> {
  const maxCount = numberConfig(env.SHUTTER_SOUND_DAILY_UPLOADS, 200, 10000);
  await env.DB.prepare(
    'INSERT INTO shutter_sound_budgets(day,max_count) VALUES(?,?) ON CONFLICT(day) DO UPDATE SET max_count=excluded.max_count',
  )
    .bind(day(at), maxCount)
    .run();
}

export async function listShutterSounds(request: Request, env: Env): Promise<Response> {
  const url = new URL(request.url);
  for (const key of url.searchParams.keys()) {
    if (!['sort', 'limit', 'offset'].includes(key)) fail(400, 'invalid_query');
  }
  const sort = url.searchParams.get('sort') || 'popular';
  if (!['popular', 'recent', 'favorites'].includes(sort)) fail(400, 'invalid_query');
  const limitRaw = url.searchParams.get('limit') || '50';
  const offsetRaw = url.searchParams.get('offset') || '0';
  if (!/^(?:[1-9]|[1-9][0-9]|100)$/.test(limitRaw)) fail(400, 'invalid_query');
  if (!/^(?:0|[1-9]\d{0,3})$/.test(offsetRaw) || Number(offsetRaw) > 5000) fail(400, 'invalid_query');
  const limit = Number(limitRaw);
  const offset = Number(offsetRaw);

  const orderBy =
    sort === 'recent'
      ? 'created_at DESC, sound_id DESC'
      : sort === 'favorites'
        ? 'favorite_count DESC, install_count DESC, created_at DESC'
        : 'install_count DESC, favorite_count DESC, created_at DESC';

  const [rows, totalRow, builtinRows] = await Promise.all([
    env.DB.prepare(
      `SELECT sound_id,title,description,author,tags_json,license,object_key,wav_sha256,bytes,duration_ms,sample_rate,channels,bit_depth,delete_hash,uploader_key,uploader_day,state,install_count,favorite_count,created_at,updated_at FROM shutter_sounds WHERE state='published' ORDER BY ${orderBy} LIMIT ? OFFSET ?`,
    )
      .bind(limit, offset)
      .all<ShutterSoundRow>(),
    env.DB.prepare("SELECT COUNT(*) AS count FROM shutter_sounds WHERE state='published'").first<{count: number}>(),
    env.DB.prepare('SELECT sound_id,install_count,favorite_count FROM shutter_sound_builtin_stats').all<{
      sound_id: string;
      install_count: number;
      favorite_count: number;
    }>(),
  ]);

  const builtin_stats: Record<string, {install_count: number; favorite_count: number}> = {};
  for (const id of BUILTIN_SOUND_IDS) {
    builtin_stats[id] = {install_count: 0, favorite_count: 0};
  }
  for (const row of builtinRows.results) {
    if (BUILTIN_SOUND_IDS.has(row.sound_id)) {
      builtin_stats[row.sound_id] = {
        install_count: Number(row.install_count) || 0,
        favorite_count: Number(row.favorite_count) || 0,
      };
    }
  }

  return new Response(
    JSON.stringify({
      items: rows.results.map(publicSound),
      builtin_stats,
      total: Number(totalRow?.count) || 0,
      sort,
      limit,
      offset,
    }),
    {
      status: 200,
      headers: {
        'Content-Type': 'application/json; charset=utf-8',
        'Cache-Control': 'public, max-age=15',
        'X-Content-Type-Options': 'nosniff',
      },
    },
  );
}

export async function getShutterSoundAudio(request: Request, env: Env, soundId: string): Promise<Response> {
  if (!UUID.test(soundId)) fail(404, 'not_found');
  const meta = await env.DB.prepare(
    "SELECT sound_id,object_key,wav_sha256,bytes FROM shutter_sounds WHERE sound_id=? AND state='published'",
  )
    .bind(soundId)
    .first<{sound_id: string; object_key: string; wav_sha256: string; bytes: number}>();
  if (!meta) fail(404, 'not_found');
  const etag = '"' + meta.wav_sha256 + '"';
  if (request.headers.get('If-None-Match') === etag) {
    return new Response(null, {
      status: 304,
      headers: {ETag: etag, 'Cache-Control': 'public, max-age=86400'},
    });
  }
  const bytes = await readShutterSoundBytes(env, meta);
  return new Response(bytes, {
    status: 200,
    headers: {
      'Content-Type': 'audio/wav',
      'Content-Disposition': `inline; filename="${soundId}.wav"`,
      ETag: etag,
      'Cache-Control': 'public, max-age=86400',
      'X-Content-Type-Options': 'nosniff',
    },
  });
}

export async function uploadShutterSound(request: Request, env: Env): Promise<Response> {
  ensureEnabled(env);
  const token = deleteToken(request);
  await limited(request, env);
  const {value} = await readJson(request, 196608);
  const doc = shutterSoundUpload(value);

  const soundId = String(doc.sound_id);
  const title = normalizeSlotTitle(String(doc.title));
  const description = doc.description === undefined ? '' : normalizePlainText(String(doc.description), 200);
  const author = doc.author === undefined ? '' : normalizePlainText(String(doc.author), 40);
  const tags = doc.tags === undefined ? [] : normalizeTags(doc.tags);
  const license = String(doc.license);
  const rawWav = decodeBase64Strict(String(doc.wav_base64), MAX_WAV_INPUT_BYTES);
  const wav = validateAndCanonicalizeWav(rawWav);
  const wavHash = await digest(wav.canonical);
  const delHash = await digest(token);
  const uploader = await installKey(env, String(doc.installation_id));

  let row = await env.DB.prepare('SELECT * FROM shutter_sounds WHERE sound_id=?')
    .bind(soundId)
    .first<ShutterSoundRow>();
  let created = false;
  if (!row) {
    const duplicate = await env.DB.prepare(
      "SELECT sound_id FROM shutter_sounds WHERE wav_sha256=? AND state IN ('pending','published') LIMIT 1",
    )
      .bind(wavHash)
      .first<{sound_id: string}>();
    if (duplicate) fail(409, 'duplicate_audio');

    const at = now();
    const today = day(at);
    await ensureUploadBudget(env, at);
    const objectKey =
      'shutter-sounds/' + new Date(at * 1000).toISOString().slice(0, 7).replace('-', '/') + '/' + soundId + '.wav';
    const inserted = await env.DB.prepare(
      `INSERT INTO shutter_sounds (
        sound_id,title,description,author,tags_json,license,
        object_key,wav_sha256,bytes,duration_ms,sample_rate,channels,bit_depth,
        delete_hash,uploader_key,uploader_day,state,install_count,favorite_count,created_at,updated_at
      ) SELECT ?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'pending',0,0,?,?
      WHERE NOT EXISTS(SELECT 1 FROM shutter_sounds WHERE sound_id=?)
        AND NOT EXISTS(SELECT 1 FROM shutter_sounds WHERE wav_sha256=? AND state IN ('pending','published'))
      RETURNING sound_id`,
    )
      .bind(
        soundId,
        title,
        description,
        author,
        JSON.stringify(tags),
        license,
        objectKey,
        wavHash,
        wav.bytes,
        wav.durationMs,
        wav.sampleRate,
        wav.channels,
        wav.bitDepth,
        delHash,
        uploader,
        today,
        at,
        at,
        soundId,
        wavHash,
      )
      .all();
    created = inserted.results.length === 1;
    row = await env.DB.prepare('SELECT * FROM shutter_sounds WHERE sound_id=?')
      .bind(soundId)
      .first<ShutterSoundRow>();
    if (!row) {
      const racedDuplicate = await env.DB.prepare(
        "SELECT sound_id FROM shutter_sounds WHERE wav_sha256=? AND state IN ('pending','published') LIMIT 1",
      )
        .bind(wavHash)
        .first<{sound_id: string}>();
      if (racedDuplicate) fail(409, 'duplicate_audio');
    }
  }
  if (!row) fail(503, 'storage_unavailable');
  if (row.wav_sha256 !== wavHash || !(await equal(row.delete_hash, delHash))) {
    fail(409, 'sound_conflict');
  }
  if (['deleted', 'deleting', 'hidden'].includes(row.state)) {
    fail(410, 'sound_unavailable');
  }
  if (row.state === 'published') {
    return json(publicSound(row), 200);
  }

  // A failed/aborted R2 PUT may have completed. Verify before re-sending.
  const present = await env.SHUTTER_SOUNDS.get(row.object_key);
  if (present) {
    if (present.size !== row.bytes || (await digest(new Uint8Array(await present.arrayBuffer()))) !== wavHash) {
      fail(503, 'storage_unavailable');
    }
  } else {
    await env.SHUTTER_SOUNDS.put(row.object_key, wav.canonical, {
      httpMetadata: {contentType: 'audio/wav'},
      customMetadata: {sha256: wavHash, sound_id: soundId},
    });
    const written = await env.SHUTTER_SOUNDS.get(row.object_key);
    if (!written || written.size !== row.bytes || (await digest(new Uint8Array(await written.arrayBuffer()))) !== wavHash) {
      const latest = await env.DB.prepare('SELECT state FROM shutter_sounds WHERE sound_id=?')
        .bind(soundId)
        .first<{state: string}>();
      if (latest && ['deleted', 'deleting'].includes(latest.state)) {
        if (written) await env.SHUTTER_SOUNDS.delete(row.object_key);
        fail(410, 'sound_unavailable');
      }
      fail(503, 'storage_unavailable');
    }
  }

  await env.DB.prepare("UPDATE shutter_sounds SET state='published',updated_at=? WHERE sound_id=? AND state='pending'")
    .bind(now(), soundId)
    .run();
  const stored = await env.DB.prepare('SELECT * FROM shutter_sounds WHERE sound_id=?')
    .bind(soundId)
    .first<ShutterSoundRow>();
  if (!stored || stored.state !== 'published') {
    // A concurrent deletion wins; never revive its R2 object or return success.
    if (stored && ['deleted', 'deleting'].includes(stored.state)) {
      await env.SHUTTER_SOUNDS.delete(stored.object_key);
    }
    fail(410, 'sound_unavailable');
  }
  return json(publicSound(stored), created ? 201 : 200);
}

export async function deleteShutterSound(request: Request, env: Env, soundId: string): Promise<Response> {
  if (!UUID.test(soundId)) fail(404, 'not_found');
  const token = deleteToken(request);
  await limited(request, env);
  const row = await env.DB.prepare('SELECT sound_id,object_key,delete_hash,state FROM shutter_sounds WHERE sound_id=?')
    .bind(soundId)
    .first<{sound_id: string; object_key: string; delete_hash: string; state: string}>();
  if (!row || !(await equal(row.delete_hash, await digest(token)))) fail(404, 'not_found');
  if (row.state === 'deleted') return new Response(null, {status: 204, headers: {'Cache-Control': 'no-store'}});
  await eraseShutterSound(env, row);
  return new Response(null, {status: 204, headers: {'Cache-Control': 'no-store'}});
}

async function resolveTargetKind(env: Env, soundId: string): Promise<'builtin' | 'community'> {
  if (BUILTIN_SOUND_IDS.has(soundId)) return 'builtin';
  if (!UUID.test(soundId)) fail(404, 'not_found');
  const row = await env.DB.prepare("SELECT sound_id FROM shutter_sounds WHERE sound_id=? AND state='published'")
    .bind(soundId)
    .first<{sound_id: string}>();
  if (!row) fail(404, 'not_found');
  return 'community';
}

export async function setShutterSoundFavorite(request: Request, env: Env, soundId: string): Promise<Response> {
  ensureEnabled(env);
  await limited(request, env);
  const {value} = await readJson(request, 2048);
  const doc = shutterSoundFavorite(value);
  const kind = await resolveTargetKind(env, soundId);
  const key = await installKey(env, String(doc.installation_id));
  const favorited = Boolean(doc.favorited);
  const at = now();

  if (kind === 'builtin') {
    await env.DB.prepare(
      'INSERT OR IGNORE INTO shutter_sound_builtin_stats(sound_id,install_count,favorite_count,updated_at) VALUES(?,0,0,?)',
    )
      .bind(soundId, at)
      .run();
  }

  if (favorited) {
    await env.DB.prepare(
      'INSERT OR IGNORE INTO shutter_sound_favorites(sound_id,install_key,created_at) VALUES(?,?,?)',
    )
      .bind(soundId, key, at)
      .run();
  } else {
    await env.DB.prepare('DELETE FROM shutter_sound_favorites WHERE sound_id=? AND install_key=?')
      .bind(soundId, key)
      .run();
  }

  const countRow = await env.DB.prepare('SELECT COUNT(*) AS count FROM shutter_sound_favorites WHERE sound_id=?')
    .bind(soundId)
    .first<{count: number}>();
  const favoriteCount = Number(countRow?.count) || 0;

  if (kind === 'builtin') {
    await env.DB.prepare('UPDATE shutter_sound_builtin_stats SET favorite_count=?,updated_at=? WHERE sound_id=?')
      .bind(favoriteCount, at, soundId)
      .run();
  } else {
    await env.DB.prepare('UPDATE shutter_sounds SET favorite_count=?,updated_at=? WHERE sound_id=?')
      .bind(favoriteCount, at, soundId)
      .run();
  }

  return json({sound_id: soundId, favorited, favorite_count: favoriteCount}, 200);
}

export async function recordShutterSoundInstall(request: Request, env: Env, soundId: string): Promise<Response> {
  ensureEnabled(env);
  await limited(request, env);
  const {value} = await readJson(request, 2048);
  const doc = shutterSoundInstall(value);
  const kind = await resolveTargetKind(env, soundId);
  const key = await installKey(env, String(doc.installation_id));
  const eventId = String(doc.event_id);
  const at = now();
  const today = day(at);

  const previous = await env.DB.prepare('SELECT sound_id,install_key FROM shutter_sound_installs WHERE event_id=?')
    .bind(eventId)
    .first<{sound_id: string; install_key: string}>();
  if (previous) {
    if (previous.sound_id !== soundId || previous.install_key !== key) fail(409, 'event_conflict');
    const current = await currentInstallCount(env, kind, soundId);
    return json({sound_id: soundId, install_count: current, counted: true}, 200);
  }

  const dailyRow = await env.DB.prepare(
    'SELECT COUNT(*) AS count FROM shutter_sound_installs WHERE day=? AND install_key=?',
  )
    .bind(today, key)
    .first<{count: number}>();
  if ((Number(dailyRow?.count) || 0) >= 50) fail(429, 'rate_limited');

  if (kind === 'builtin') {
    await env.DB.prepare(
      'INSERT OR IGNORE INTO shutter_sound_builtin_stats(sound_id,install_count,favorite_count,updated_at) VALUES(?,0,0,?)',
    )
      .bind(soundId, at)
      .run();
  }

  const insert = await env.DB.prepare(
    'INSERT OR IGNORE INTO shutter_sound_installs(event_id,sound_id,install_key,day,created_at) VALUES(?,?,?,?,?)',
  )
    .bind(eventId, soundId, key, today, at)
    .run();
  const inserted = Number(insert.meta?.changes ?? 0) > 0;

  if (inserted) {
    if (kind === 'builtin') {
      await env.DB.prepare(
        'UPDATE shutter_sound_builtin_stats SET install_count=install_count+1,updated_at=? WHERE sound_id=?',
      )
        .bind(at, soundId)
        .run();
    } else {
      await env.DB.prepare('UPDATE shutter_sounds SET install_count=install_count+1,updated_at=? WHERE sound_id=?')
        .bind(at, soundId)
        .run();
    }
  }

  const current = await currentInstallCount(env, kind, soundId);
  return json({sound_id: soundId, install_count: current, counted: inserted}, inserted ? 201 : 200);
}

async function currentInstallCount(env: Env, kind: 'builtin' | 'community', soundId: string): Promise<number> {
  const table = kind === 'builtin' ? 'shutter_sound_builtin_stats' : 'shutter_sounds';
  const row = await env.DB.prepare(`SELECT install_count FROM ${table} WHERE sound_id=?`)
    .bind(soundId)
    .first<{install_count: number}>();
  return Number(row?.install_count) || 0;
}
