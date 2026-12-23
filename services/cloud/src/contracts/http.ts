import type {Env} from '../types';
import {parseStrictJSON} from './validation';
export class ApiError extends Error {
  constructor(public status: number, public code: string, public retryAfter?: number) { super(code); }
}
export function fail(status:number,code:string):never {throw new ApiError(status,code);}
export function json(value: unknown, status=200): Response {
  return new Response(JSON.stringify(value), {status,headers:{'Content-Type':'application/json; charset=utf-8',
    'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}});
}
export function now(): number { return Math.floor(Date.now()/1000); }
export function day(at=now()): string { return new Date(at*1000).toISOString().slice(0,10); }
export async function digest(raw: string|Uint8Array): Promise<string> {
  const value = typeof raw==='string' ? new TextEncoder().encode(raw) : raw;
  return [...new Uint8Array(await crypto.subtle.digest('SHA-256',value))].map(x=>x.toString(16).padStart(2,'0')).join('');
}
export async function equal(a: string,b: string): Promise<boolean> {
  // Hash before comparison so secret length/value are not compared directly.
  const x=await digest(a), y=await digest(b);let different=0;
  for(let i=0;i<x.length;i++) different|=x.charCodeAt(i)^y.charCodeAt(i);
  return different===0;
}
export function requireSecret(value: string|undefined): string {
  if(!value || !/^[0-9a-f]{64}$/.test(value) || new Set(value).size<4) fail(503,'service_unconfigured');
  return value;
}
export function deleteToken(request: Request): string {
  const token=request.headers.get('X-Delete-Token');
  if(!token || !/^[0-9a-f]{64}$/.test(token)) fail(400,'invalid_delete_token');
  return token;
}
export async function installKey(env: Env,id: string): Promise<string> {
  const raw=requireSecret(env.INSTANCE_HMAC_KEY);
  const key=await crypto.subtle.importKey('raw',new TextEncoder().encode(raw),{name:'HMAC',hash:'SHA-256'},false,['sign']);
  const bytes=await crypto.subtle.sign('HMAC',key,new TextEncoder().encode('instance-v1:'+id));
  return 'v1:'+Array.from(new Uint8Array(bytes),x=>x.toString(16).padStart(2,'0')).join('');
}
export function numberConfig(raw: string|undefined, fallback: number, max: number): number {
  if(raw===undefined)return fallback;
  if(!/^\d+$/.test(raw) || !Number.isSafeInteger(Number(raw)) || Number(raw)>max) fail(503,'service_unconfigured');
  return Number(raw);
}
export async function limited(request: Request,env: Env): Promise<void> {
  if(!env.INGRESS_LIMITER) fail(503,'service_unconfigured');
  const ip=request.headers.get('CF-Connecting-IP');
  // Production Cloudflare supplies this header. No IP is logged or stored.
  if(!ip && env.ENVIRONMENT!=='local') fail(503,'service_unconfigured');
  const key=await installKey(env,'rate:'+day()+':'+(ip || 'local-test'));
  const result=await env.INGRESS_LIMITER.limit({key});
  if(!result.success)throw new ApiError(429,'rate_limited',60);
}
export async function readJson(request: Request,max: number): Promise<{value:unknown,raw:Uint8Array}> {
  if(request.headers.get('Content-Encoding'))fail(415,'compressed_body_not_supported');
  if(!/^application\/json(?:\s*;\s*charset=utf-8)?$/i.test(request.headers.get('Content-Type') || ''))fail(415,'json_required');
  const length=request.headers.get('Content-Length');
  if(length && (!/^\d+$/.test(length) || Number(length)>max))fail(413,'body_too_large');
  const reader=request.body?.getReader();if(!reader)fail(400,'invalid_json');
  const chunks:Uint8Array[]=[];let size=0;
  try { while(true){const {done,value}=await reader.read();if(done)break;
    size+=value.byteLength;if(size>max){await reader.cancel();fail(413,'body_too_large');}chunks.push(value);
  }} finally {reader.releaseLock();}
  const raw=new Uint8Array(size);let at=0;for(const part of chunks){raw.set(part,at);at+=part.length;}
  let value:unknown;
  try {value=parseStrictJSON(new TextDecoder('utf-8',{fatal:true,ignoreBOM:false}).decode(raw));}catch(e){if(e instanceof ApiError)throw e;fail(400,'invalid_json');}
  return {value,raw};
}
export async function readBytes(request: Request,max: number): Promise<Uint8Array> {
  if(request.headers.get('Content-Encoding'))fail(415,'compressed_body_not_supported');
  const length=request.headers.get('Content-Length');
  if(length && (!/^\d+$/.test(length) || Number(length)>max))fail(413,'body_too_large');
  const reader=request.body?.getReader();if(!reader)fail(400,'invalid_body');
  const chunks:Uint8Array[]=[];let size=0;
  try { while(true){const {done,value}=await reader.read();if(done)break;
    size+=value.byteLength;if(size>max){await reader.cancel();fail(413,'body_too_large');}chunks.push(value);
  }} finally {reader.releaseLock();}
  const raw=new Uint8Array(size);let at=0;for(const part of chunks){raw.set(part,at);at+=part.length;}
  if(!size)fail(400,'invalid_body');
  return raw;
}

export async function budget(env: Env,kind:'feedback'|'install',at=now()): Promise<void> {
  const count=kind==='feedback'?numberConfig(env.FEEDBACK_DAILY_COUNT,100,100000):numberConfig(env.INSTALL_DAILY_NEW,1000,1000000);
  const bytes=kind==='feedback'?numberConfig(env.FEEDBACK_DAILY_BYTES,104857600,10737418240):0;
  await env.DB.prepare('INSERT INTO budgets(day,kind,max_count,max_bytes) VALUES(?,?,?,?) ON CONFLICT(day,kind) DO UPDATE SET max_count=excluded.max_count,max_bytes=excluded.max_bytes')
    .bind(day(at),kind,count,bytes).run();
}
