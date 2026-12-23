import type {Env} from '../types';
import {budget,day,deleteToken,digest,equal,fail,installKey,json,limited,now,readJson} from '../contracts/http';
import {installation} from '../contracts/validation';
export async function telemetry(request:Request,env:Env):Promise<Response> {
  await limited(request,env);
  const removing=request.method==='DELETE';
  if(!removing && env.TELEMETRY_ENABLED!=='true')fail(503,'telemetry_paused');
  const {value}=await readJson(request,4096);const r=installation(value,removing);
  const key=await installKey(env,r.installation_id as string), secret=await digest(deleteToken(request)), at=now();
  const previous=await env.DB.prepare('SELECT * FROM installations WHERE install_key=?').bind(key).first<Record<string,unknown>>();
  if(previous && !await equal(String(previous.delete_hash),secret))fail(409,'instance_conflict');
  if(removing){
    if(!previous)await budget(env,'install',at);
    await env.DB.batch([
      env.DB.prepare("INSERT INTO installations(install_key,delete_hash,state,first_at,last_at,expires_at) SELECT ?,?,'deleted',?,?,? WHERE NOT EXISTS(SELECT 1 FROM installations WHERE install_key=?)").bind(key,secret,at,at,at+7*86400,key),
      env.DB.prepare("UPDATE installations SET state='deleted',app_version=NULL,platform=NULL,arch=NULL,channel=NULL,consent_version=NULL,last_at=?,expires_at=? WHERE install_key=? AND delete_hash=?").bind(at,at+7*86400,key,secret),
      env.DB.prepare("DELETE FROM usage_events WHERE install_key=? AND EXISTS(SELECT 1 FROM installations WHERE install_key=? AND delete_hash=? AND state='deleted')").bind(key,key,secret),
      env.DB.prepare("DELETE FROM installation_days WHERE install_key=? AND EXISTS(SELECT 1 FROM installations WHERE install_key=? AND delete_hash=? AND state='deleted')").bind(key,key,secret)
    ]);
    const removed=await env.DB.prepare('SELECT delete_hash FROM installations WHERE install_key=?').bind(key).first<{delete_hash:string}>();
    if(!removed || !await equal(removed.delete_hash,secret))fail(409,'instance_conflict');
    return new Response(null,{status:204});
  }
  if(previous?.state==='deleted')fail(410,'instance_deleted');
  await budget(env,'install',at);
  // Use UPDATE then INSERT OR IGNORE so the INSERT budget trigger is never
  // executed on normal existing instances (including retries during races).
  // Both rows and the metric trigger live in one D1 batch transaction.
  const saved=await env.DB.batch([
    env.DB.prepare('UPDATE installations SET last_at=?,expires_at=?,app_version=?,platform=?,arch=?,channel=?,consent_version=? WHERE install_key=? AND delete_hash=? AND state=\'active\'')
      .bind(at,at+180*86400,r.app_version,r.platform,r.arch,r.channel,r.consent_version,key,secret),
    env.DB.prepare("INSERT INTO installations SELECT ?,?,'active',?,?,?,?,?,?,?,? WHERE NOT EXISTS(SELECT 1 FROM installations WHERE install_key=?) RETURNING install_key")
      .bind(key,secret,at,at,at+180*86400,r.app_version,r.platform,r.arch,r.channel,r.consent_version,key),
    env.DB.prepare("INSERT INTO installation_days(day,install_key,app_version,platform,arch,channel,last_at) SELECT ?,?,?,?,?,?,? WHERE EXISTS(SELECT 1 FROM installations WHERE install_key=? AND delete_hash=? AND state='active') ON CONFLICT(day,install_key) DO UPDATE SET app_version=excluded.app_version,platform=excluded.platform,arch=excluded.arch,channel=excluded.channel,last_at=excluded.last_at")
      .bind(day(at),key,r.app_version,r.platform,r.arch,r.channel,at,key,secret)
  ]);
  const current=await env.DB.prepare('SELECT state,delete_hash FROM installations WHERE install_key=?').bind(key).first<{state:string,delete_hash:string}>();
  if(!current || !await equal(current.delete_hash,secret))fail(409,'instance_conflict');
  if(current.state!=='active')fail(410,'instance_deleted');
  return json({accepted:true,metric:'reported_instance',day:day(at)},saved[1].results.length===1?201:200);
}
