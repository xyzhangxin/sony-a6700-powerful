// Offline development only. Cloud resources and credentials are never read here.
import {build} from 'esbuild';
import {Miniflare} from 'miniflare';
import {readFile,readdir,mkdir} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {parseEnv} from 'node:util';
import {createHash} from 'node:crypto';
import {resolve} from 'node:path';
import {homedir} from 'node:os';

const root=fileURLToPath(new URL('../',import.meta.url));
const cache=process.platform==='darwin'?homedir()+'/Library/Caches':process.platform==='win32'?(process.env.LOCALAPPDATA||homedir()+'/AppData/Local'):homedir()+'/.cache';
const workspace=createHash('sha256').update(root).digest('hex').slice(0,16);
const state=resolve(process.env.POWERFUL6700_LOCAL_STATE||cache+'/Powerful6700/cloud-local/'+workspace);
await mkdir(state,{recursive:true,mode:0o700});
const mode=process.argv[2];
if(!['serve','migrate'].includes(mode))throw new Error('Use local.mjs serve|migrate');
const config=JSON.parse(await readFile(root+'wrangler.jsonc','utf8'));
if(config.vars.ENVIRONMENT!=='local')throw new Error('Local configuration required');
let secrets={};
try{secrets=parseEnv(await readFile(root+'.dev.vars','utf8'));}
catch(error){if(error.code!=='ENOENT')throw error;}
const allowed=['INSTANCE_HMAC_KEY','ADMIN_READ_TOKEN','ADMIN_WRITE_TOKEN','FEEDBACK_ENABLED','TELEMETRY_ENABLED','SHUTTER_SOUNDS_ENABLED','SHUTTER_SOUND_DAILY_UPLOADS'];
for(const name of Object.keys(secrets))if(!allowed.includes(name))throw new Error('Unsupported local variable');
const bundle=await build({entryPoints:[root+'src/index.ts'],bundle:true,format:'esm',write:false,target:'es2023'});
const mf=new Miniflare({modules:true,script:bundle.outputFiles[0].text,compatibilityDate:config.compatibility_date,
 host:'127.0.0.1',port:mode==='serve'?8794:0,bindings:{...config.vars,...secrets},
 d1Databases:['DB'],d1Persist:state+'/d1',r2Buckets:['REPORTS','SHUTTER_SOUNDS'],r2Persist:state+'/r2',
 ratelimits:{INGRESS_LIMITER:{namespace_id:'1001',simple:{limit:30,period:60}}}});
try{
 const db=await mf.getD1Database('DB');
 await db.exec('CREATE TABLE IF NOT EXISTS local_migrations (name TEXT PRIMARY KEY, sha256 TEXT NOT NULL)');
 for(const name of (await readdir(root+'migrations')).filter(name=>/^\d+_[\w-]+\.sql$/.test(name)).sort()){
  const sql=await readFile(root+'migrations/'+name,'utf8');
  const digest=createHash('sha256').update(sql).digest('hex');
  const old=await db.prepare('SELECT sha256 FROM local_migrations WHERE name=?').bind(name).first();
  if(old){if(old.sha256!==digest)throw new Error('Applied local migration changed');continue;}
  // This is a disposable local database; remote migrations remain Wrangler-managed.
  await db.exec(sql.replace(/--[^\n]*/g,'').replace(/\n/g,' '));
  await db.prepare('INSERT INTO local_migrations(name,sha256) VALUES(?,?)').bind(name,digest).run();
  console.log('Applied local migration: '+name);
 }
 if(mode==='serve'){
  console.log('Local API: '+await mf.ready);
  console.log('Local data only; Cron is tested by npm test, not scheduled here.');
  await new Promise(resolve=>{process.once('SIGINT',resolve);process.once('SIGTERM',resolve);});
 }
}finally{await mf.dispose();}
