import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {runtime} from './helpers.mjs';

const LOOK_A = '8326277aab7b74f99e935d75d4a4e1bba0b7a3f9e9df394ef7ebc6da0bb43c3d';
const LOOK_B = '7141c59b8aefe47968f2af4f34345dc4e97b4def5d81a06f3250951baefc0a8a';

test('look stats list, install idempotency/dedup and favorite toggle', async t => {
  const {call} = await runtime(t);

  const empty = await call('/v1/looks/stats');
  assert.equal(empty.status, 200);
  assert.equal(empty.headers.get('Access-Control-Allow-Origin'), '*');
  assert.deepEqual(await empty.json(), {items: {}});

  const instA = randomUUID();
  const instB = randomUUID();
  const ev1 = randomUUID();

  // First install -> 201, count=1
  const r1 = await call(`/v1/looks/${LOOK_A}/install`, 'POST', {
    schema_version: 1, event_id: ev1, installation_id: instA,
  });
  assert.equal(r1.status, 201);
  assert.deepEqual(await r1.json(), {look_id: LOOK_A, install_count: 1, counted: true});

  // Same event_id replay -> 200, count=1
  const r1Dup = await call(`/v1/looks/${LOOK_A}/install`, 'POST', {
    schema_version: 1, event_id: ev1, installation_id: instA,
  });
  assert.equal(r1Dup.status, 200);
  assert.deepEqual(await r1Dup.json(), {look_id: LOOK_A, install_count: 1, counted: true});

  // Same installation_id same day new event_id -> deduplicated (200, counted=false)
  const r1SameDay = await call(`/v1/looks/${LOOK_A}/install`, 'POST', {
    schema_version: 1, event_id: randomUUID(), installation_id: instA,
  });
  assert.equal(r1SameDay.status, 200);
  assert.deepEqual(await r1SameDay.json(), {look_id: LOOK_A, install_count: 1, counted: false});

  // Event conflict (same event_id, different look) -> 409
  const conflict = await call(`/v1/looks/${LOOK_B}/install`, 'POST', {
    schema_version: 1, event_id: ev1, installation_id: instA,
  });
  assert.equal(conflict.status, 409);

  // Second installation -> 201, count=2
  const r2 = await call(`/v1/looks/${LOOK_A}/install`, 'POST', {
    schema_version: 1, event_id: randomUUID(), installation_id: instB,
  });
  assert.equal(r2.status, 201);
  assert.deepEqual(await r2.json(), {look_id: LOOK_A, install_count: 2, counted: true});

  // Favorite toggle -> 1 -> 1 (idempotent) -> 2 -> 1
  const f1 = await call(`/v1/looks/${LOOK_A}/favorite`, 'PUT', {
    schema_version: 1, installation_id: instA, favorited: true,
  });
  assert.equal(f1.status, 200);
  assert.deepEqual(await f1.json(), {look_id: LOOK_A, favorited: true, favorite_count: 1});

  const f2 = await call(`/v1/looks/${LOOK_A}/favorite`, 'PUT', {
    schema_version: 1, installation_id: instB, favorited: true,
  });
  assert.equal(f2.status, 200);
  assert.deepEqual(await f2.json(), {look_id: LOOK_A, favorited: true, favorite_count: 2});

  const f1Off = await call(`/v1/looks/${LOOK_A}/favorite`, 'PUT', {
    schema_version: 1, installation_id: instA, favorited: false,
  });
  assert.equal(f1Off.status, 200);
  assert.deepEqual(await f1Off.json(), {look_id: LOOK_A, favorited: false, favorite_count: 1});

  // Stats list reflects authoritative counts
  const stats = await call('/v1/looks/stats');
  assert.equal(stats.status, 200);
  assert.deepEqual(await stats.json(), {
    items: {
      [LOOK_A]: {install_count: 2, favorite_count: 1},
    },
  });
});

test('look stats rejects invalid look id and respects pause flag', async t => {
  const {call} = await runtime(t, {SHUTTER_SOUNDS_ENABLED: 'false'});
  const paused = await call(`/v1/looks/${LOOK_A}/install`, 'POST', {
    schema_version: 1, event_id: randomUUID(), installation_id: randomUUID(),
  });
  assert.equal(paused.status, 503);

  const bad = await call('/v1/looks/not-a-sha256/install', 'POST', {
    schema_version: 1, event_id: randomUUID(), installation_id: randomUUID(),
  });
  assert.equal(bad.status, 404);
});
