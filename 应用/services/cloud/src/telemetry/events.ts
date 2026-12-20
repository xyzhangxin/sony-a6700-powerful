import type {Env} from '../types';
import {day, digest, fail, installKey, json, now, readJson} from '../contracts/http';
import {usageEvent} from '../contracts/validation';
import {telemetry} from './install';

export async function usageEvents(request:Request, env:Env):Promise<Response> {
  if (env.TELEMETRY_ENABLED !== 'true') fail(503, 'telemetry_paused');
  const {value} = await readJson(request, 4096);
  const event = usageEvent(value);
  if ((event.kind === 'page_view') !== Object.hasOwn(event, 'page') ||
      (event.kind !== 'page_view') !== Object.hasOwn(event, 'action')) fail(400, 'invalid_schema');
  if (event.kind === 'flash_success' && !['unlock','close','restore','update_fl23','update_ftp'].includes(String(event.action))) fail(400, 'invalid_schema');
  const instance = Object.fromEntries(Object.entries(event).filter(([name]) =>
    !['event_id', 'kind', 'page', 'action'].includes(name)));
  const registration = await telemetry(new Request(request.url, {
    method:'POST', headers:request.headers, body:JSON.stringify(instance)
  }), env);
  if (!registration.ok) return registration;
  const key = await installKey(env, String(event.installation_id));
  const hash = await digest(JSON.stringify(event));
  const previous = await env.DB.prepare('SELECT install_key,body_sha256 FROM usage_events WHERE event_id=?')
    .bind(event.event_id).first<{install_key:string,body_sha256:string}>();
  if (previous && (previous.install_key !== key || previous.body_sha256 !== hash)) fail(409, 'event_conflict');
  const at = now();
  await env.DB.prepare(`INSERT OR IGNORE INTO usage_events
    (event_id,install_key,body_sha256,day,kind,page,action,app_version,platform,received_at)
    SELECT ?,?,?,?,?,?,?,?,?,? WHERE EXISTS
    (SELECT 1 FROM installations WHERE install_key=? AND state='active')`)
    .bind(event.event_id,key,hash,day(at),event.kind,event.page ?? null,event.action ?? null,
      event.app_version,event.platform,at,key).run();
  const stored = await env.DB.prepare('SELECT install_key,body_sha256 FROM usage_events WHERE event_id=?')
    .bind(event.event_id).first<{install_key:string,body_sha256:string}>();
  if (!stored) fail(410, 'instance_deleted');
  if (stored.install_key !== key || stored.body_sha256 !== hash) fail(409, 'event_conflict');
  return json({accepted:true,event_id:event.event_id}, previous ? 200 : 201);
}
