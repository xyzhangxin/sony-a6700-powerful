import type {Env,Obj} from '../types';
import {budget,deleteToken,digest,equal,fail,json,limited,now,readBytes,readJson} from '../contracts/http';
import {feedback,UUID} from '../contracts/validation';
export interface FeedbackRow {
  feedback_id:string;body_sha256:string;delete_hash:string;object_key:string;bytes:number;
  state:string;triage:string;created_at:number;expires_at:number;
}
export async function find(env:Env,id:string):Promise<FeedbackRow|null> {
  return env.DB.prepare('SELECT * FROM feedback WHERE feedback_id=?').bind(id).first<FeedbackRow>();
}
export async function erase(env:Env,row:FeedbackRow):Promise<void> {
  const at=now();
  await env.DB.prepare("UPDATE feedback SET state='deleting',expires_at=?,app_version='',core_version='',platform='',arch='',channel='',error_code='',stage_id='',triage='new' WHERE feedback_id=? AND state NOT IN ('deleted','deleting')")
    .bind(at+7*86400,row.feedback_id).run();
  await env.REPORTS.delete(row.object_key);
  await env.REPORTS.delete(row.object_key.replace(/\.json$/,'.zip'));
  const images=await env.DB.prepare('SELECT object_key FROM feedback_images WHERE feedback_id=?').bind(row.feedback_id).all<{object_key:string}>();
  for(const image of images.results)await env.REPORTS.delete(image.object_key);
  await env.DB.prepare('DELETE FROM feedback_images WHERE feedback_id=?').bind(row.feedback_id).run();
  await env.DB.prepare('DELETE FROM feedback_artifacts WHERE feedback_id=?').bind(row.feedback_id).run();
  await env.DB.prepare("UPDATE feedback SET state='deleted' WHERE feedback_id=? AND state='deleting'").bind(row.feedback_id).run();
}
async function receipt(row:FeedbackRow,status=200):Promise<Response>{return json({feedback_id:row.feedback_id,status:'received',expires_at:new Date(row.expires_at*1000).toISOString()},status);}
export async function upload(request:Request,env:Env):Promise<Response> {
  await limited(request,env);if(env.FEEDBACK_ENABLED!=='true')fail(503,'feedback_paused');
  const {value,raw}=await readJson(request,1048576);const r=feedback(value),d=r.diagnostic as Obj;
  const id=r.feedback_id as string, hash=await digest(raw),secret=await digest(deleteToken(request));
  let row=await find(env,id);const at=now();let created=false;
  if(!row){
    await budget(env,'feedback',at);
    const objectKey='feedback/'+new Date(at*1000).toISOString().slice(0,7).replace('-','/')+'/'+id+'.json';
    const result=await env.DB.prepare("INSERT INTO feedback(feedback_id,body_sha256,delete_hash,object_key,bytes,state,schema_version,app_version,core_version,platform,arch,channel,error_code,stage_id,created_at,expires_at) SELECT ?,?,?,?,?,'pending',1,?,?,?,?,?,?,?,?,? WHERE NOT EXISTS(SELECT 1 FROM feedback WHERE feedback_id=?) RETURNING feedback_id")
      .bind(id,hash,secret,objectKey,raw.byteLength,d.app_version,d.core_version,d.platform,d.arch,d.channel,d.error_code,d.stage_id,at,at+30*86400,id).all();
    created=result.results.length===1;row=await find(env,id);
  }
  if(!row)fail(503,'storage_unavailable');
  if(!await equal(row.delete_hash,secret) || row.body_sha256!==hash)fail(409,'feedback_conflict');
  if(['deleted','deleting','failed'].includes(row.state))fail(410,'feedback_unavailable');
  if(row.expires_at<=at){await erase(env,row);fail(410,'feedback_expired');}
  if(row.state==='ready')return receipt(row);
  // A failed/aborted object PUT may have completed. Verify before re-sending.
  const present=await env.REPORTS.get(row.object_key);
  if(present){
    if(present.size!==row.bytes || await digest(new Uint8Array(await present.arrayBuffer()))!==hash)fail(503,'storage_unavailable');
  }else{
    await env.REPORTS.put(row.object_key,raw,{httpMetadata:{contentType:'application/json'},customMetadata:{sha256:hash}});
    const written=await env.REPORTS.get(row.object_key);
    if(!written || written.size!==row.bytes || await digest(new Uint8Array(await written.arrayBuffer()))!==hash)fail(503,'storage_unavailable');
  }
  await env.DB.prepare("UPDATE feedback SET state='ready' WHERE feedback_id=? AND state='pending'").bind(id).run();
  row=await find(env,id);
  if(!row || row.state!=='ready'){
    // A concurrent deletion wins; never revive its object or return success.
    if(row && ['deleted','deleting','failed'].includes(row.state))await env.REPORTS.delete(row.object_key);
    fail(410,'feedback_unavailable');
  }
  return receipt(row,created?201:200);
}
export async function removeFeedback(request:Request,env:Env,id:string):Promise<Response> {
  await limited(request,env);if(!UUID.test(id))fail(404,'not_found');
  const token=await digest(deleteToken(request)),row=await find(env,id);
  if(!row || !await equal(row.delete_hash,token))fail(404,'not_found');
  await erase(env,row);return json({feedback_id:id,status:'deleted'},202);
}

export interface FeedbackArtifactRow {
  feedback_id:string;object_key:string;sha256:string;bytes:number;created_at:number;
}
export async function uploadArtifact(request:Request,env:Env,id:string):Promise<Response> {
  await limited(request,env);if(env.FEEDBACK_ENABLED!=='true')fail(503,'feedback_paused');
  if(!UUID.test(id))fail(404,'not_found');
  const token=await digest(deleteToken(request)),row=await find(env,id);
  if(!row || !await equal(row.delete_hash,token))fail(404,'not_found');
  if(['deleted','deleting','failed'].includes(row.state))fail(410,'feedback_unavailable');
  if(row.expires_at<=now()){await erase(env,row);fail(410,'feedback_expired');}
  if(row.state!=='ready')fail(409,'feedback_not_ready');
  if(!/^application\/(?:zip|x-zip-compressed)(?:\s*;\s*charset=utf-8)?$/i.test(request.headers.get('Content-Type') || ''))fail(415,'zip_required');
  const raw=await readBytes(request,5*1024*1024),text=new TextDecoder().decode(raw);
  if(raw.length<22 || raw[0]!==0x50 || raw[1]!==0x4b || raw[2]!==3 || raw[3]!==4 || !text.includes('report.json') || !text.includes('PK\u0005\u0006'))fail(400,'invalid_zip');
  const hash=await digest(raw),at=now(),objectKey=row.object_key.replace(/\.json$/,'.zip');
  let artifact=await env.DB.prepare('SELECT * FROM feedback_artifacts WHERE feedback_id=?').bind(id).first<FeedbackArtifactRow>();
  let created=false;
  if(!artifact){
    const inserted=await env.DB.prepare("INSERT INTO feedback_artifacts(feedback_id,object_key,sha256,bytes,created_at) SELECT ?,?,?,?,? WHERE NOT EXISTS(SELECT 1 FROM feedback_artifacts WHERE feedback_id=?) AND EXISTS(SELECT 1 FROM feedback WHERE feedback_id=? AND state='ready' AND expires_at>?) RETURNING feedback_id")
      .bind(id,objectKey,hash,raw.byteLength,at,id,id,at).all();
    created=inserted.results.length===1;
    artifact=await env.DB.prepare('SELECT * FROM feedback_artifacts WHERE feedback_id=?').bind(id).first<FeedbackArtifactRow>();
  }
  if(!artifact){
    const current=await find(env,id);
    if(!current || current.state!=='ready' || current.expires_at<=now())fail(410,'feedback_unavailable');
    fail(503,'storage_unavailable');
  }
  if(artifact.sha256!==hash)fail(409,'artifact_conflict');
  const present=await env.REPORTS.get(objectKey);
  if(present){
    if(present.size!==raw.byteLength || await digest(new Uint8Array(await present.arrayBuffer()))!==hash)fail(503,'storage_unavailable');
  }else{
    await env.REPORTS.put(objectKey,raw,{httpMetadata:{contentType:'application/zip'},customMetadata:{sha256:hash}});
    const written=await env.REPORTS.get(objectKey);
    if(!written || written.size!==raw.byteLength || await digest(new Uint8Array(await written.arrayBuffer()))!==hash)fail(503,'storage_unavailable');
  }
  // Deletion can finish while the object PUT is in flight. Recheck before
  // acknowledging and remove any late object that landed after the delete.
  const current=await find(env,id);
  if(!current || current.state!=='ready' || current.expires_at<=now()){
    await env.REPORTS.delete(objectKey);
    fail(410,'feedback_unavailable');
  }
  return json({feedback_id:id,artifact:'zip',status:'received',bytes:raw.byteLength,sha256:hash},created?201:200);
}
