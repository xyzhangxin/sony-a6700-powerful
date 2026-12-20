import type {Env} from '../types';
import {day, fail, installKey, json, limited, now, readJson} from '../contracts/http';
import {lookFavorite, lookInstall, SHA256_HEX} from '../contracts/validation';

const MAX_TRACKED_LOOKS = 2000;

function ensureEnabled(env: Env): void {
  if (env.SHUTTER_SOUNDS_ENABLED !== 'true') fail(503, 'look_stats_paused');
}

function normalizeLookId(raw: string): string {
  const id = raw.toLowerCase();
  if (!SHA256_HEX.test(id)) fail(404, 'not_found');
  return id;
}

async function ensureLookRow(env: Env, lookId: string, at: number): Promise<void> {
  const exists = await env.DB.prepare('SELECT 1 AS ok FROM look_stats WHERE look_id=?')
    .bind(lookId)
    .first<{ok: number}>();
  if (exists) return;
  const countRow = await env.DB.prepare('SELECT COUNT(*) AS count FROM look_stats').first<{count: number}>();
  if ((Number(countRow?.count) || 0) >= MAX_TRACKED_LOOKS) fail(429, 'rate_limited');
  await env.DB.prepare(
    'INSERT OR IGNORE INTO look_stats(look_id,install_count,favorite_count,updated_at) VALUES(?,0,0,?)',
  )
    .bind(lookId, at)
    .run();
}

async function currentLookInstallCount(env: Env, lookId: string): Promise<number> {
  const row = await env.DB.prepare('SELECT install_count FROM look_stats WHERE look_id=?')
    .bind(lookId)
    .first<{install_count: number}>();
  return Number(row?.install_count) || 0;
}

export async function listLookStats(env: Env): Promise<Response> {
  const rows = await env.DB.prepare('SELECT look_id,install_count,favorite_count FROM look_stats LIMIT ?')
    .bind(MAX_TRACKED_LOOKS)
    .all<{look_id: string; install_count: number; favorite_count: number}>();
  const items: Record<string, {install_count: number; favorite_count: number}> = {};
  for (const row of rows.results) {
    items[row.look_id] = {
      install_count: Number(row.install_count) || 0,
      favorite_count: Number(row.favorite_count) || 0,
    };
  }
  return new Response(JSON.stringify({items}), {
    status: 200,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'public, max-age=15',
      'X-Content-Type-Options': 'nosniff',
    },
  });
}

export async function setLookFavorite(request: Request, env: Env, rawLookId: string): Promise<Response> {
  ensureEnabled(env);
  await limited(request, env);
  const {value} = await readJson(request, 2048);
  const doc = lookFavorite(value);
  const lookId = normalizeLookId(rawLookId);
  const key = await installKey(env, String(doc.installation_id));
  const favorited = Boolean(doc.favorited);
  const at = now();

  await ensureLookRow(env, lookId, at);

  if (favorited) {
    await env.DB.prepare('INSERT OR IGNORE INTO look_favorites(look_id,install_key,created_at) VALUES(?,?,?)')
      .bind(lookId, key, at)
      .run();
  } else {
    await env.DB.prepare('DELETE FROM look_favorites WHERE look_id=? AND install_key=?')
      .bind(lookId, key)
      .run();
  }

  const countRow = await env.DB.prepare('SELECT COUNT(*) AS count FROM look_favorites WHERE look_id=?')
    .bind(lookId)
    .first<{count: number}>();
  const favoriteCount = Number(countRow?.count) || 0;

  await env.DB.prepare('UPDATE look_stats SET favorite_count=?,updated_at=? WHERE look_id=?')
    .bind(favoriteCount, at, lookId)
    .run();

  return json({look_id: lookId, favorited, favorite_count: favoriteCount}, 200);
}

export async function recordLookInstall(request: Request, env: Env, rawLookId: string): Promise<Response> {
  ensureEnabled(env);
  await limited(request, env);
  const {value} = await readJson(request, 2048);
  const doc = lookInstall(value);
  const lookId = normalizeLookId(rawLookId);
  const key = await installKey(env, String(doc.installation_id));
  const eventId = String(doc.event_id);
  const at = now();
  const today = day(at);

  const previous = await env.DB.prepare('SELECT look_id,install_key FROM look_installs WHERE event_id=?')
    .bind(eventId)
    .first<{look_id: string; install_key: string}>();
  if (previous) {
    if (previous.look_id !== lookId || previous.install_key !== key) fail(409, 'event_conflict');
    const current = await currentLookInstallCount(env, lookId);
    return json({look_id: lookId, install_count: current, counted: true}, 200);
  }

  const dailyRow = await env.DB.prepare('SELECT COUNT(*) AS count FROM look_installs WHERE day=? AND install_key=?')
    .bind(today, key)
    .first<{count: number}>();
  if ((Number(dailyRow?.count) || 0) >= 50) fail(429, 'rate_limited');

  await ensureLookRow(env, lookId, at);

  const insert = await env.DB.prepare(
    'INSERT OR IGNORE INTO look_installs(event_id,look_id,install_key,day,created_at) VALUES(?,?,?,?,?)',
  )
    .bind(eventId, lookId, key, today, at)
    .run();
  const inserted = Number(insert.meta?.changes ?? 0) > 0;

  if (inserted) {
    await env.DB.prepare('UPDATE look_stats SET install_count=install_count+1,updated_at=? WHERE look_id=?')
      .bind(at, lookId)
      .run();
  }

  const current = await currentLookInstallCount(env, lookId);
  return json({look_id: lookId, install_count: current, counted: inserted}, inserted ? 201 : 200);
}
