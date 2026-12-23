import {build} from 'esbuild';
import {Miniflare} from 'miniflare';
import {readFile,readdir} from 'node:fs/promises';
import {randomUUID,generateKeyPairSync,sign,createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
const root=fileURLToPath(new URL('../',import.meta.url));
const bundle=await build({entryPoints:[root+'src/index.ts'],bundle:true,format:'esm',write:false,target:'es2023'});
const helpers=await build({stdin:{contents:"export {default as app} from './src/index.ts';export {upload} from './src/feedback/upload.ts';export {uploadShutterSound,deleteShutterSound} from './src/shutter_sounds/api.ts';export {cleanup} from './src/jobs/cleanup.ts';export {fileMeta} from './src/feedback/images.ts';",resolveDir:root},bundle:true,format:'esm',platform:'node',write:false,target:'es2023'});
export const functions=await import('data:text/javascript;base64,'+Buffer.from(helpers.outputFiles[0].text).toString('base64'));
export const key='0123456789abcdef'.repeat(4),readToken='123456789abcdef0'.repeat(4),writeToken='23456789abcdef01'.repeat(4);
export const deletion='abcdef0123456789'.repeat(4);
export const sha256=value=>createHash('sha256').update(value).digest('hex');
export function report(){return {schema_version:1,feedback_id:randomUUID(),consent_version:'feedback-v1',description:'Synthetic reproduction only',diagnostic:{app_version:'0.4.1',core_version:'0.4.1',platform:'macos',arch:'arm64',channel:'stable',operation_id:randomUUID(),action:'inspect',transaction_status:'blocked',error_code:'guard_mismatch',stage_id:'inspect',packages:[],events:[{step_id:'read',phase:'inspect',status:'failed',source:'device',elapsed_ms:5}]}};}
export function instance(){return {schema_version:1,installation_id:randomUUID(),app_version:'0.4.1',platform:'windows',arch:'x64',channel:'stable',consent_version:'usage-v1'};}
export function signedIndex(channel='stable',patch={}){
 const {privateKey,publicKey}=generateKeyPairSync('ed25519');
 const payload=Buffer.from(JSON.stringify({schema_version:1,sequence:1,channel,generated_at:new Date().toISOString(),expires_at:new Date(Date.now()+86400000).toISOString(),artifacts:[],revoked:[],...patch}));
 const envelope={payload:payload.toString('base64'),signature:sign(null,payload,privateKey).toString('base64'),key_id:'test-v1'};
 return {publicKey:publicKey.export({type:'spki',format:'der'}).subarray(-32).toString('base64'),envelope:JSON.stringify(envelope)};
}
export async function runtime(t,overrides={}){
 const {__rateLimit=10000,...config}=overrides;
 const bindings={ENVIRONMENT:'local',UPDATE_KEY_ID:'test-v1',FEEDBACK_ENABLED:'true',TELEMETRY_ENABLED:'true',SHUTTER_SOUNDS_ENABLED:'true',ALLOWED_ORIGINS:'[]',INSTANCE_HMAC_KEY:key,ADMIN_READ_TOKEN:readToken,ADMIN_WRITE_TOKEN:writeToken,...config};
 const mf=new Miniflare({modules:true,script:bundle.outputFiles[0].text,compatibilityDate:'2026-07-30',d1Databases:['DB'],r2Buckets:['REPORTS','SHUTTER_SOUNDS'],ratelimits:{INGRESS_LIMITER:{namespace_id:'1',simple:{limit:__rateLimit,period:60}}},bindings,log:undefined});
 t.after(()=>mf.dispose());
 const env=await mf.getBindings();
 for(const name of (await readdir(root+'migrations')).filter(n=>n.endsWith('.sql') && !n.startsWith('._')).sort()){
  const sql=await readFile(root+'migrations/'+name,'utf8');
  await env.DB.exec(sql.replace(/--[^\n]*/g,'').replace(/\n/g,' '));
 }
 const call=(path,method='GET',value,headers={})=>mf.dispatchFetch('http://localhost'+path,{method,headers:{...(value===undefined?{}:{'Content-Type':'application/json','X-Delete-Token':deletion}),...headers},...(value===undefined?{}:{body:value instanceof Uint8Array?value:typeof value==='string'?value:JSON.stringify(value)})});
 const admin=(path,method='GET',value)=>call('/v1/admin/'+path,method,value,{Authorization:'Bearer '+(method==='PATCH'?writeToken:readToken)});
 return {mf,env,call,admin};
}
