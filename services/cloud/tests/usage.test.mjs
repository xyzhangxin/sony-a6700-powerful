import {test} from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {runtime, instance} from './helpers.mjs';

const event = (user, kind='page_view', properties={}) => ({...user,event_id:randomUUID(),kind,
  ...(kind==='page_view'?{page:'prepare'}:{action:'unlock'}),...properties});

test('usage counts page views, distinct instances, successes and failures without duplicate retries', async t => {
  const {call,admin}=await runtime(t);
  const one=instance(), two={...instance(),consent_version:'usage-default-on-v1'};
  const rows=[event(one),event(one),event(two),event(one,'flash_success'),event(one,'flash_success'),event(two,'operation_error')];
  for(const row of rows)assert.equal((await call('/v1/telemetry/events','POST',row)).status,201);
  assert.equal((await call('/v1/telemetry/events','POST',rows[0])).status,200);
  const stats=await (await admin('stats?days=1')).json();
  assert.deepEqual(stats.usage,{pv:3,uv:2,flash_success_count:2,flash_success_users:1,error_count:1,error_users:1});
  assert.equal((await call('/v1/telemetry/events','POST',{...rows[0],page:'features'})).status,409);
  assert.equal((await call('/v1/telemetry/events','POST',{...rows[0],installation_id:two.installation_id})).status,409);
  assert.equal((await call('/v1/telemetry/install','DELETE',{schema_version:1,installation_id:one.installation_id})).status,204);
  const removed=await (await admin('stats?days=1')).json();
  assert.equal(removed.usage.pv,1);assert.equal(removed.usage.flash_success_count,0);
  assert.equal((await call('/v1/telemetry/events','POST',event(one))).status,410);
});

test('usage rejects unexpected personal fields and paused reporting', async t => {
  const {call}=await runtime(t);
  assert.equal((await call('/v1/telemetry/events','POST',event(instance(),'page_view',{camera_serial:'private'}))).status,400);
  assert.equal((await call('/v1/telemetry/events','POST',event(instance(),'page_view',{action:'unlock'}))).status,400);
  const paused=await runtime(t,{TELEMETRY_ENABLED:'false'});
  assert.equal((await paused.call('/v1/telemetry/events','POST',event(instance()))).status,503);
});
