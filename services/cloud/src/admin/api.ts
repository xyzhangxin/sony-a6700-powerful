import {webDashboard} from './web-dashboard';
import type {Env} from '../types';
import {digest,equal,fail,json,now,readJson,requireSecret} from '../contracts/http';
import {choice,object,UUID} from '../contracts/validation';
import {webSummary} from '../telemetry/web';
import {find} from '../feedback/upload';
import {eraseShutterSound,publicSound,readShutterSoundBytes,ShutterSoundRow} from '../shutter_sounds/api';
async function authorize(request:Request,env:Env,write=false):Promise<string>{
  if(env.ADMIN_READ_TOKEN && env.ADMIN_READ_TOKEN===env.ADMIN_WRITE_TOKEN)fail(503,'admin_unconfigured');
  const configured=write?env.ADMIN_WRITE_TOKEN:env.ADMIN_READ_TOKEN;
  if(!configured)fail(503,'admin_unconfigured');requireSecret(configured);
  const value=request.headers.get('Authorization') || '';
  if(!value.startsWith('Bearer ') || !await equal(value.slice(7),configured))fail(401,'unauthorized');
  return await digest(configured);
}
async function audit(env:Env,actor:string,action:string,id:string|null=null){
  await env.DB.prepare('INSERT INTO admin_audit(id,actor_hash,action,feedback_id,at) VALUES(?,?,?,?,?)').bind(crypto.randomUUID(),actor,action,id,now()).run();
}
export async function admin(request:Request,env:Env,path:string):Promise<Response>{
  const actor=await authorize(request,env,request.method==='PATCH');const u=new URL(request.url);
  if(request.method==='GET' && (path==='/v1/admin/web'||path==='/v1/admin/web/dashboard')){
    const data=await webSummary(env,u);
    await audit(env,actor,'web_summary');
    return path.endsWith('/dashboard')?webDashboard(data):json(data);
  }
  if(request.method==='GET' && path==='/v1/admin/stats'){
    if([...u.searchParams.keys()].some(k=>k!=='days'))fail(400,'invalid_query');
    const days=u.searchParams.get('days') || '7';if(!['1','7','30'].includes(days))fail(400,'invalid_query');
    const since=new Date((now()-(Number(days)-1)*86400)*1000).toISOString().slice(0,10);
    const active=await env.DB.prepare('SELECT COUNT(DISTINCT install_key) AS count FROM installation_days WHERE day>=?').bind(since).first<{count:number}>();
    const groups=await env.DB.prepare('SELECT d.platform,d.arch,d.channel,d.app_version,COUNT(*) AS instances FROM installation_days d JOIN (SELECT install_key,MAX(day) AS day FROM installation_days WHERE day>=? GROUP BY install_key) latest ON d.install_key=latest.install_key AND d.day=latest.day GROUP BY d.platform,d.arch,d.channel,d.app_version').bind(since).all();
    const fresh=await env.DB.prepare('SELECT COALESCE(SUM(new_instances),0) AS count FROM daily_metrics WHERE day>=?').bind(since).first<{count:number}>();
    const feedbackBudget=await env.DB.prepare("SELECT day,max_count,max_bytes,used_count,used_bytes FROM budgets WHERE day=? AND kind='feedback'")
      .bind(new Date(now()*1000).toISOString().slice(0,10)).first();
    const usage = await env.DB.prepare(`SELECT
      COALESCE(SUM(CASE WHEN kind='page_view' THEN 1 ELSE 0 END),0) AS pv,
      COUNT(DISTINCT CASE WHEN kind='page_view' THEN install_key END) AS uv,
      COALESCE(SUM(CASE WHEN kind='flash_success' THEN 1 ELSE 0 END),0) AS flash_success_count,
      COUNT(DISTINCT CASE WHEN kind='flash_success' THEN install_key END) AS flash_success_users,
      COALESCE(SUM(CASE WHEN kind='operation_error' THEN 1 ELSE 0 END),0) AS error_count,
      COUNT(DISTINCT CASE WHEN kind='operation_error' THEN install_key END) AS error_users
      FROM usage_events WHERE day>=?`).bind(since).first();
    const soundSummary = await env.DB.prepare(`SELECT
      COALESCE(SUM(CASE WHEN state='published' THEN 1 ELSE 0 END),0) AS published_count,
      COALESCE(SUM(CASE WHEN state='hidden' THEN 1 ELSE 0 END),0) AS hidden_count,
      COALESCE(SUM(CASE WHEN state='deleted' THEN 1 ELSE 0 END),0) AS deleted_count,
      COALESCE(SUM(install_count),0) AS community_installs,
      COALESCE(SUM(favorite_count),0) AS community_favorites
      FROM shutter_sounds`).first();
    const soundUploadBudget = await env.DB.prepare('SELECT day,max_count,used_count FROM shutter_sound_budgets WHERE day=?')
      .bind(new Date(now()*1000).toISOString().slice(0,10)).first();
    await audit(env,actor,'stats');
    return json({feedback_budget:feedbackBudget,shutter_sounds:{...soundSummary,upload_budget:soundUploadBudget},usage,usage_definition:'reported_installation_events_v1',definition:'voluntary_reported_instances_v1',days:Number(days),timezone:'UTC',new_reported_instances:fresh?.count || 0,active_reported_instances:active?.count || 0,distribution:[...groups.results.filter((r:any)=>Number(r.instances)>=5),...(groups.results.some((r:any)=>Number(r.instances)<5)?[{group:'other_small_samples',instances:groups.results.filter((r:any)=>Number(r.instances)<5).reduce((sum:number,r:any)=>sum+Number(r.instances),0)}]:[])]});
  }
  if(request.method==='GET' && path==='/v1/admin/shutter-sounds'){
    if([...u.searchParams.keys()].some(k=>!['limit','state'].includes(k)))fail(400,'invalid_query');
    const limit=u.searchParams.get('limit') || '50';if(!/^(?:[1-9]|[1-9][0-9]|100)$/.test(limit))fail(400,'invalid_query');
    const state=u.searchParams.get('state') || 'all';if(!['all','published','hidden','deleted'].includes(state))fail(400,'invalid_query');
    const rows=state==='all'
      ? await env.DB.prepare('SELECT * FROM shutter_sounds ORDER BY created_at DESC,sound_id DESC LIMIT ?').bind(Number(limit)).all<ShutterSoundRow>()
      : await env.DB.prepare('SELECT * FROM shutter_sounds WHERE state=? ORDER BY created_at DESC,sound_id DESC LIMIT ?').bind(state,Number(limit)).all<ShutterSoundRow>();
    await audit(env,actor,'shutter_sounds_list');
    return json({items:rows.results.map(row=>({...publicSound(row),state:row.state,updated_at:row.updated_at}))});
  }
  const soundAudioMatch=/^\/v1\/admin\/shutter-sounds\/([a-f0-9-]+)\/audio$/.exec(path);
  if(soundAudioMatch){
    if(request.method!=='GET')fail(405,'method_not_allowed');
    if(!UUID.test(soundAudioMatch[1]))fail(404,'not_found');
    const row=await env.DB.prepare('SELECT sound_id,object_key,wav_sha256,bytes,state FROM shutter_sounds WHERE sound_id=?')
      .bind(soundAudioMatch[1]).first<{sound_id:string;object_key:string;wav_sha256:string;bytes:number;state:string}>();
    if(!row || ['deleted','deleting','pending'].includes(row.state))fail(404,'not_found');
    const raw=await readShutterSoundBytes(env,row);
    await audit(env,actor,'shutter_sound_audio_read',row.sound_id);
    return new Response(raw,{headers:{'Content-Type':'audio/wav','Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'}});
  }
  const soundPatchMatch=/^\/v1\/admin\/shutter-sounds\/([a-f0-9-]+)$/.exec(path);
  if(soundPatchMatch){
    if(request.method!=='PATCH')fail(405,'method_not_allowed');
    if(!UUID.test(soundPatchMatch[1]))fail(404,'not_found');
    const row=await env.DB.prepare('SELECT sound_id,object_key,state FROM shutter_sounds WHERE sound_id=?')
      .bind(soundPatchMatch[1]).first<{sound_id:string;object_key:string;state:string}>();
    if(!row)fail(404,'not_found');
    const {value}=await readJson(request,1024);const r=object(value,['state']);const target=choice(r.state,['published','hidden','deleted']);
    const at=now();
    if(target==='deleted'){
      await eraseShutterSound(env,row);
    }else{
      if(['deleted','deleting'].includes(row.state))fail(410,'sound_unavailable');
      if(row.state==='pending')fail(409,'sound_not_ready');
      await env.DB.prepare('UPDATE shutter_sounds SET state=?,updated_at=? WHERE sound_id=?').bind(target,at,row.sound_id).run();
    }
    await audit(env,actor,'shutter_sound_moderate_'+target,row.sound_id);
    return json({sound_id:row.sound_id,state:target});
  }
  if(request.method==='GET' && path==='/v1/admin/feedback'){
    if([...u.searchParams.keys()].some(k=>!['limit','before'].includes(k)))fail(400,'invalid_query');
    const limit=u.searchParams.get('limit') || '20';if(!/^(?:[1-9]|[1-4][0-9]|50)$/.test(limit))fail(400,'invalid_query');
    const cursor=u.searchParams.get('before');
    let before=now()+1,beforeId='ffffffff-ffff-4fff-bfff-ffffffffffff';
    if(cursor){const parts=cursor.split(':');if(parts.length!==2 || !/^\d{1,12}$/.test(parts[0]) || !UUID.test(parts[1]))fail(400,'invalid_query');before=Number(parts[0]);beforeId=parts[1];}
    const rows=await env.DB.prepare("SELECT feedback_id,app_version,core_version,platform,arch,channel,error_code,stage_id,triage,created_at,expires_at FROM feedback WHERE state='ready' AND expires_at>? AND (created_at<? OR (created_at=? AND feedback_id<?)) ORDER BY created_at DESC,feedback_id DESC LIMIT ?")
      .bind(now(),before,before,beforeId,Number(limit)).all();await audit(env,actor,'feedback_list');const last=rows.results.at(-1);return json({items:rows.results,next_cursor:rows.results.length===Number(limit)&&last?String(last.created_at)+':'+String(last.feedback_id):null});
  }
  const imagesMatch=/^\/v1\/admin\/feedback\/([a-f0-9-]+)\/images$/.exec(path);
  if(imagesMatch){
    if(request.method!=='GET')fail(405,'method_not_allowed');
    const actor=await authorize(request,env);
    if(!UUID.test(imagesMatch[1]))fail(404,'not_found');
    const row=await find(env,imagesMatch[1]);if(!row || row.state!=='ready' || row.expires_at<=now())fail(404,'not_found');
    const items=await env.DB.prepare('SELECT image_id,filename,content_type,bytes,sha256,created_at FROM feedback_images WHERE feedback_id=? ORDER BY created_at,image_id').bind(row.feedback_id).all();
    await audit(env,actor,'feedback_images_list',row.feedback_id);return json({items:items.results});
  }
  const imageMatch=/^\/v1\/admin\/images\/([a-f0-9-]+)$/.exec(path);
  if(imageMatch){
    if(request.method!=='GET')fail(405,'method_not_allowed');
    const actor=await authorize(request,env);
    if(!UUID.test(imageMatch[1]))fail(404,'not_found');
    const image=await env.DB.prepare('SELECT * FROM feedback_images WHERE image_id=?').bind(imageMatch[1]).first<{object_key:string;sha256:string;content_type:string;filename:string}>();
    if(!image)fail(404,'not_found');
    const data=await env.REPORTS.get(image.object_key);if(!data)fail(410,'feedback_expired');
    await audit(env,actor,'feedback_image_read',imageMatch[1]);
    return new Response(data.body,{headers:{'Content-Type':image.content_type,'Content-Disposition':'inline; filename="'+image.filename.replaceAll('"','')+'"','Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'}});
  }
  const artifactMatch=/^\/v1\/admin\/feedback\/([a-f0-9-]+)\/artifact$/.exec(path);
  if(artifactMatch){
    if(request.method!=='GET')fail(405,'method_not_allowed');
    const actor=await authorize(request,env);
    if(!UUID.test(artifactMatch[1]))fail(404,'not_found');
    const row=await find(env,artifactMatch[1]);if(!row || row.state!=='ready' || row.expires_at<=now())fail(404,'not_found');
    const artifact=await env.DB.prepare('SELECT * FROM feedback_artifacts WHERE feedback_id=?').bind(row.feedback_id).first<{object_key:string;sha256:string}>();
    if(!artifact)fail(404,'not_found');
    // The parent is still live. A reservation can outlive a failed ZIP PUT.
    const data=await env.REPORTS.get(artifact.object_key);if(!data)fail(503,'storage_unavailable');
    const raw=new Uint8Array(await data.arrayBuffer());if(await digest(raw)!==artifact.sha256)fail(503,'storage_unavailable');
    await audit(env,actor,'feedback_artifact_read',row.feedback_id);
    return new Response(raw,{headers:{'Content-Type':'application/zip','Content-Disposition':'attachment; filename="feedback-'+row.feedback_id+'.zip"','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}});
  }
  const match=/^\/v1\/admin\/feedback\/([a-f0-9-]+)$/.exec(path);
  if(!match || !UUID.test(match[1]))fail(404,'not_found');
  const row=await find(env,match[1]);if(!row || row.state!=='ready' || row.expires_at<=now())fail(404,'not_found');
  if(request.method==='PATCH'){
    const {value}=await readJson(request,1024);const r=object(value,['triage']);choice(r.triage,['new','triaged','resolved']);
    await env.DB.prepare("UPDATE feedback SET triage=? WHERE feedback_id=? AND state='ready'").bind(r.triage,row.feedback_id).run();await audit(env,actor,'feedback_triage',row.feedback_id);return json({feedback_id:row.feedback_id,triage:r.triage});
  }
  if(request.method!=='GET')fail(405,'method_not_allowed');
  const data=await env.REPORTS.get(row.object_key);if(!data)fail(410,'feedback_expired');
  const raw=new Uint8Array(await data.arrayBuffer());if(await digest(raw)!==row.body_sha256)fail(503,'storage_unavailable');
  await audit(env,actor,'feedback_read',row.feedback_id);
  return new Response(raw,{headers:{'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'none'; frame-ancestors 'none'"}});
}
