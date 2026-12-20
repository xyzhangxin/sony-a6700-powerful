import catalog from '../../updates/catalog.json';
import schemas from '../contracts/api.schema.json';
import type {Env} from '../types';
import {digest,fail} from '../contracts/http';
import {object,text,integer,list,parseStrictJSON} from '../contracts/validation';
// The Worker verifies static envelopes but never generates production signatures.
export async function serveIndex(request:Request,env:Env,channel:string):Promise<Response>{
  if(!['stable','testing'].includes(channel))fail(404,'not_found');
  const embedded=channel==='stable'?catalog.stable:catalog.testing;
  const raw=(channel==='stable'?env.UPDATE_STABLE:env.UPDATE_TESTING) ?? (embedded?JSON.stringify(embedded):undefined);
  const publicKeyValue=env.UPDATE_PUBLIC_KEY ?? catalog.public_key;
  const keyId=env.UPDATE_KEY_ID ?? catalog.key_id;
  if(!raw || !publicKeyValue || !keyId)fail(503,'update_index_unavailable');
  if(raw.length>262144)fail(503,'update_index_unavailable');
  try{
    const envelope=object(parseStrictJSON(raw),['payload','signature','key_id']);
    text(envelope.key_id,64,/^[a-z0-9_.-]+$/);if(envelope.key_id!==keyId)throw Error('key id');
    function decode(s:unknown,max:number):Uint8Array{
      const str=text(s,max,/^[A-Za-z0-9+/]+={0,2}$/);const out=Uint8Array.from(atob(str),c=>c.charCodeAt(0));
      if(btoa(Array.from(out,c=>String.fromCharCode(c)).join(''))!==str)throw Error('noncanonical base64');return out;
    }
    const publicKey=decode(publicKeyValue,100);if(publicKey.length!==32)throw Error('key');
    const signature=decode(envelope.signature,100);if(signature.length!==64)throw Error('signature');
    const payload=decode(envelope.payload,250000);
    const key=await crypto.subtle.importKey('raw',publicKey,{name:'Ed25519'},false,['verify']);
    if(!await crypto.subtle.verify('Ed25519',key,signature,payload))throw Error('signature');
    const p=object(parseStrictJSON(new TextDecoder('utf-8',{fatal:true,ignoreBOM:false}).decode(payload)),['schema_version','sequence','channel','generated_at','expires_at','artifacts','revoked']);
    if(p.schema_version!==1 || p.channel!==channel)throw Error('schema');integer(p.sequence,Number.MAX_SAFE_INTEGER);
    const iso=/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/;
    const generated=Date.parse(text(p.generated_at,30,iso)),expires=Date.parse(text(p.expires_at,30,iso));
    if(!Number.isFinite(generated)||!Number.isFinite(expires)||generated>Date.now()+300000||expires<=Date.now()||expires<=generated)throw Error('expired');
    for(const value of list(p.artifacts,256)){
      const a=object(value,['id','version','url','source_url','bytes','sha256','kind','platform','arch','min_core_api']);
      text(a.id,96,/^[a-z][a-z0-9_.-]+$/);text(a.version,40,new RegExp(schemas.$defs.Installation.properties.app_version.pattern));
      for(const field of ['url','source_url']){
        const url=new URL(text(a[field],2048));
        if(url.origin!=='https://github.com' || !url.pathname.startsWith('/xyzhangxin/sony-a6700-powerful/releases/download/') || url.username || url.password || url.search || url.hash)throw Error('url');
      }
      if(integer(a.bytes,1073741824)===0)throw Error('empty artifact');text(a.sha256,64,/^[0-9a-f]{64}$/);
      text(a.kind,20,/^(app|package|adapter-set)$/);text(a.platform,20,/^(macos|windows|linux|camera)$/);text(a.arch,20,/^(arm64|x64)$/);integer(a.min_core_api,100000);
    }
    for(const item of list(p.revoked,256))text(item,64,/^[0-9a-f]{64}$/);
  }catch{fail(503,'update_index_unavailable');}
  const etag='"'+await digest(raw)+'"';const headers={'Content-Type':'application/json; charset=utf-8','Cache-Control':'public, max-age=300','ETag':etag,'X-Content-Type-Options':'nosniff'};
  if(request.headers.get('If-None-Match')===etag)return new Response(null,{status:304,headers});
  return new Response(raw,{headers});
}
