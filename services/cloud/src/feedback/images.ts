import type {Env} from '../types';
import {deleteToken,digest,equal,fail,json,limited,now} from '../contracts/http';
import {UUID} from '../contracts/validation';
import {find} from './upload';

const TYPES:Record<string,string>={
  jpg:'image/jpeg',jpeg:'image/jpeg',png:'image/png',heic:'image/heic',heif:'image/heif',
  tif:'image/tiff',tiff:'image/tiff',gif:'image/gif',bmp:'image/bmp',webp:'image/webp',
  arw:'image/x-sony-arw',dng:'image/x-adobe-dng',cr2:'image/x-canon-cr2',cr3:'image/x-canon-cr3',
  nef:'image/x-nikon-nef',raf:'image/x-fuji-raf',orf:'image/x-olympus-orf',rw2:'image/x-panasonic-rw2'
};
export interface FeedbackImageRow {
  image_id:string;feedback_id:string;object_key:string;filename:string;content_type:string;
  bytes:number;sha256:string;created_at:number;
}
export function fileMeta(request:Request){
  const name=request.headers.get('X-Filename') || '';
  if(!name || name.length>160 || name.includes('/') || name.includes('\\') || name.includes('\0'))fail(400,'invalid_filename');
  const extension=name.split('.').pop()?.toLowerCase() || '';
  const contentType=TYPES[extension];if(!contentType)fail(415,'unsupported_image_type');
  const length=request.headers.get('Content-Length');
  if(!length || !/^\d+$/.test(length))fail(411,'length_required');
  const bytes=Number(length);if(!Number.isSafeInteger(bytes) || bytes<1)fail(400,'invalid_body');
  if(bytes>200*1024*1024)fail(413,'body_too_large');
  const sha256=request.headers.get('X-Content-SHA256') || '';
  if(!/^[0-9a-f]{64}$/.test(sha256))fail(400,'invalid_content_sha256');
  return {name,extension,contentType,bytes,sha256};
}
export async function uploadImage(request:Request,env:Env,feedbackId:string,imageId:string):Promise<Response> {
  await limited(request,env);if(env.FEEDBACK_ENABLED!=='true')fail(503,'feedback_paused');
  if(!UUID.test(feedbackId) || !UUID.test(imageId))fail(404,'not_found');
  const row=await find(env,feedbackId),token=await digest(deleteToken(request));
  if(!row || !await equal(row.delete_hash,token))fail(404,'not_found');
  if(['deleted','deleting','failed'].includes(row.state))fail(410,'feedback_unavailable');
  if(row.expires_at<=now()){const {erase}=await import('./upload');await erase(env,row);fail(410,'feedback_expired');}
  if(row.state!=='ready')fail(409,'feedback_not_ready');
  const {name,extension,contentType,bytes,sha256}=fileMeta(request);
  const count=await env.DB.prepare('SELECT COUNT(*) AS count FROM feedback_images WHERE feedback_id=?').bind(feedbackId).first<{count:number}>();
  if((count?.count || 0)>=12)fail(429,'too_many_images');
  const existing=await env.DB.prepare('SELECT * FROM feedback_images WHERE image_id=?').bind(imageId).first<FeedbackImageRow>();
  if(existing){
    if(existing.feedback_id!==feedbackId || existing.sha256!==sha256)fail(409,'image_conflict');
    const present=await env.REPORTS.get(existing.object_key);
    if(present && present.size===bytes)return json({image_id:imageId,feedback_id:feedbackId,status:'received',bytes,sha256},200);
  }
  const objectKey=row.object_key.replace(/\.json$/,'/images/'+imageId+'.'+extension);
  if(!existing){
    await env.DB.prepare('INSERT INTO feedback_images(image_id,feedback_id,object_key,filename,content_type,bytes,sha256,created_at) VALUES(?,?,?,?,?,?,?,?)')
      .bind(imageId,feedbackId,objectKey,name,contentType,bytes,sha256,now()).run();
  }
  if(!request.body)fail(400,'invalid_body');
  // Stream large camera files to R2 without buffering them in Worker memory.
  await env.REPORTS.put(objectKey,request.body,{httpMetadata:{contentType},customMetadata:{sha256,filename:name}});
  const written=await env.REPORTS.head(objectKey);
  if(!written || written.size!==bytes)fail(503,'storage_unavailable');
  return json({image_id:imageId,feedback_id:feedbackId,status:'received',bytes,sha256},existing?200:201);
}
