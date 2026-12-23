import {test} from 'node:test';
import assert from 'node:assert/strict';
import {runtime,report,instance,deletion,readToken,signedIndex,functions,sha256} from './helpers.mjs';

test('health works; unknown routes and public feedback reads are not exposed',async t=>{
 const {call}=await runtime(t);assert.equal((await call('/v1/health')).status,200);assert.equal((await call('/v1/feedback/unknown')).status,404);
 assert.equal((await call('/v1/admin/stats')).status,401);
});
test('install retry and version upgrade count one instance and one active day',async t=>{
 const {call,admin}=await runtime(t);const v=instance();assert.equal((await call('/v1/telemetry/install','POST',v)).status,201);
 assert.equal((await call('/v1/telemetry/install','POST',v)).status,200);v.app_version='0.4.2';assert.equal((await call('/v1/telemetry/install','POST',v)).status,200);
 const s=await (await admin('stats')).json();assert.equal(s.active_reported_instances,1);assert.equal(s.new_reported_instances,1);
});
test('concurrent install registration is deduplicated by actual database constraints',async t=>{
 const {call,admin}=await runtime(t);const v=instance();const rows=await Promise.all(Array.from({length:5},()=>call('/v1/telemetry/install','POST',v)));
 assert.ok(rows.every(r=>[200,201].includes(r.status)),await Promise.all(rows.map(r=>r.text())));
 const s=await (await admin('stats')).json();assert.equal(s.new_reported_instances,1);assert.equal(s.active_reported_instances,1);
});
test('changed installation credential conflicts; deletion prevents late resurrection',async t=>{
 const {call,admin}=await runtime(t);const v=instance();await call('/v1/telemetry/install','POST',v);
 assert.equal((await call('/v1/telemetry/install','POST',v,{'X-Delete-Token':'a'.repeat(64)})).status,409);
 const remove={schema_version:1,installation_id:v.installation_id};assert.equal((await call('/v1/telemetry/install','DELETE',remove)).status,204);
 assert.equal((await call('/v1/telemetry/install','POST',v)).status,410);assert.equal((await (await admin('stats')).json()).active_reported_instances,0);
});
test('feedback upload gives one receipt and body; exact retry succeeds; changed body conflicts',async t=>{
 const {call,admin,env}=await runtime(t);const r=report();const first=await call('/v1/feedback','POST',r);assert.equal(first.status,201,await first.clone().text());
 assert.equal((await call('/v1/feedback','POST',r)).status,200);assert.equal((await env.REPORTS.list()).objects.length,1);
 r.description='Changed';assert.equal((await call('/v1/feedback','POST',r)).status,409);
 const read=await admin('feedback/'+r.feedback_id);assert.equal(read.status,200);assert.equal((await read.json()).description,'Synthetic reproduction only');
 assert.equal((await call('/v1/feedback/'+r.feedback_id)).status,404);
});
test('concurrent identical feedback creates one object and charges once',async t=>{
 const {call,env}=await runtime(t);const r=report();const results=await Promise.all(Array.from({length:4},()=>call('/v1/feedback','POST',r)));
 assert.ok(results.every(r=>[200,201].includes(r.status)),await Promise.all(results.map(r=>r.text())));
 assert.equal((await env.DB.prepare("SELECT used_count FROM budgets WHERE kind='feedback'").first()).used_count,1);
 assert.equal((await env.REPORTS.list()).objects.length,1);
});
test('feedback deletion is credential protected and stops retry recreation',async t=>{
 const {call,admin,env}=await runtime(t);const r=report();await call('/v1/feedback','POST',r);
 assert.equal((await call('/v1/feedback/'+r.feedback_id,'DELETE',undefined,{'X-Delete-Token':'b'.repeat(64)})).status,404);
 assert.equal((await call('/v1/feedback/'+r.feedback_id,'DELETE',undefined,{'X-Delete-Token':deletion})).status,202);
 assert.equal((await admin('feedback/'+r.feedback_id)).status,404);assert.equal((await env.REPORTS.list()).objects.length,0);
 assert.equal((await call('/v1/feedback','POST',r)).status,410);
});
test('schema rejects raw firmware and secret fields, bad consent and nested unexpected content',async t=>{
 const {call}=await runtime(t);
 for(const mutate of [r=>r.firmware='data',r=>r.diagnostic.serial='private',r=>r.consent_version='other',r=>r.diagnostic.events[0].message='private traceback']){
  const r=report();mutate(r);assert.equal((await call('/v1/feedback','POST',r)).status,400);
 }
 const v=instance();v.consent_version='other';assert.equal((await call('/v1/telemetry/install','POST',v)).status,400);
});
test('body limits, content type, compressed requests and duplicate keys are rejected',async t=>{
 const {call}=await runtime(t);
 assert.equal((await call('/v1/feedback','POST','x'.repeat(1048577))).status,413);
 assert.equal((await call('/v1/feedback','POST',report(),{'Content-Type':'application/zip'})).status,415);
 assert.equal((await call('/v1/feedback','POST',report(),{'Content-Encoding':'gzip'})).status,415);
 assert.equal((await call('/v1/feedback','POST','{"schema_version":1,"schema_version":2}')).status,400);
 assert.equal((await call('/v1/feedback','POST','['.repeat(20)+'0'+']'.repeat(20))).status,400);
});
test('paused ingest still permits health and authorized deletion',async t=>{
 const {call}=await runtime(t,{FEEDBACK_ENABLED:'false',TELEMETRY_ENABLED:'false'});
 assert.equal((await call('/v1/feedback','POST',report())).status,503);assert.equal((await call('/v1/telemetry/install','POST',instance())).status,503);
 assert.equal((await call('/v1/telemetry/install','DELETE',{schema_version:1,installation_id:instance().installation_id})).status,204);
 assert.equal((await call('/v1/health')).status,200);
});
test('persisted feedback budget holds under concurrent distinct uploads',async t=>{
 const {call,env,admin}=await runtime(t,{FEEDBACK_DAILY_COUNT:'2'});
 const results=await Promise.all(Array.from({length:5},()=>call('/v1/feedback','POST',report())));
 assert.equal(results.filter(r=>r.status===201).length,2);assert.equal(results.filter(r=>r.status===429).length,3);
 for(const response of results.filter(r=>r.status===429)){
  assert.equal((await response.json()).error.code,'daily_budget_exceeded');
  assert.ok(Number(response.headers.get('Retry-After'))>0 && Number(response.headers.get('Retry-After'))<=86400);
 }
 const stats=await (await admin('stats')).json();
 assert.equal(stats.feedback_budget.max_count,2);assert.equal(stats.feedback_budget.used_count,2);
 assert.equal((await env.REPORTS.list()).objects.length,2);
});
test('install budget only charges new instances, not existing retries',async t=>{
 const {call}=await runtime(t,{INSTALL_DAILY_NEW:'1'});const v=instance();assert.equal((await call('/v1/telemetry/install','POST',v)).status,201);
 assert.equal((await call('/v1/telemetry/install','POST',v)).status,200);assert.equal((await call('/v1/telemetry/install','POST',instance())).status,429);
});
test('origin filtering is independent of tokens; errors do not echo secrets',async t=>{
 const {call}=await runtime(t);const response=await call('/v1/feedback','POST',report(),{Origin:'https://untrusted.invalid'});
 assert.equal(response.status,403);assert.ok(!(await response.text()).includes('untrusted.invalid'));
 const error=await call('/v1/admin/stats','GET',undefined,{Authorization:'Bearer secret-not-for-output'});assert.equal(error.status,401);assert.ok(!(await error.text()).includes('secret-not-for-output'));
});
test('read-only admin token cannot classify; writer can; raw uploaded text is never rendered as HTML',async t=>{
 const {call,admin}=await runtime(t);const r=report();r.description='<script>throw new Error("untrusted")</script>';await call('/v1/feedback','POST',r);
 assert.equal((await call('/v1/admin/feedback/'+r.feedback_id,'PATCH',{triage:'resolved'},{Authorization:'Bearer '+readToken})).status,401);
 assert.equal((await admin('feedback/'+r.feedback_id,'PATCH',{triage:'triaged'})).status,200);
 const read=await admin('feedback/'+r.feedback_id);assert.match(read.headers.get('Content-Type'),/^application\/json/);assert.equal((await read.json()).description,r.description);
});
test('static signed index works independently of upload and database, supports ETag',async t=>{
 const {envelope,publicKey}=signedIndex();const {call}=await runtime(t,{UPDATE_STABLE:envelope,UPDATE_PUBLIC_KEY:publicKey,FEEDBACK_ENABLED:'false',TELEMETRY_ENABLED:'false'});
 const response=await call('/v1/updates/stable/index.json');assert.equal(response.status,200,await response.clone().text());
 const etag=response.headers.get('ETag');assert.ok(etag);assert.equal((await call('/v1/updates/stable/index.json','GET',undefined,{'If-None-Match':etag})).status,304);
 assert.equal((await call('/v1/updates/testing/index.json')).status,503);
});
test('tampered signed index never returns content',async t=>{
 const {envelope,publicKey}=signedIndex();const e=JSON.parse(envelope);e.payload=Buffer.from('{}').toString('base64');
 const {call}=await runtime(t,{UPDATE_STABLE:JSON.stringify(e),UPDATE_PUBLIC_KEY:publicKey});assert.equal((await call('/v1/updates/stable/index.json')).status,503);
});
test('storage failure leaves pending; same request can recover and cleanup completes saved pending',async t=>{
 const {env}=await runtime(t);const r=report();const raw=JSON.stringify(r);const req=()=>new Request('http://localhost/v1/feedback',{method:'POST',headers:{'Content-Type':'application/json','X-Delete-Token':deletion},body:raw});
 const failing={...env,REPORTS:{get:()=>null,put:()=>{throw Error('synthetic private storage failure');}}};
 await assert.rejects(()=>functions.upload(req(),failing));assert.equal((await env.DB.prepare('SELECT state FROM feedback WHERE feedback_id=?').bind(r.feedback_id).first()).state,'pending');
 const response=await functions.upload(req(),env);assert.equal(response.status,200);
 await env.DB.prepare("UPDATE feedback SET state='pending',created_at=created_at-7200 WHERE feedback_id=?").bind(r.feedback_id).run();
 await functions.cleanup(env);assert.equal((await env.DB.prepare('SELECT state FROM feedback WHERE feedback_id=?').bind(r.feedback_id).first()).state,'ready');
});
test('expired reports are unreadable and cleanup removes their object',async t=>{
 const {call,env,admin}=await runtime(t);const r=report();await call('/v1/feedback','POST',r);
 await env.DB.prepare('UPDATE feedback SET expires_at=0 WHERE feedback_id=?').bind(r.feedback_id).run();assert.equal((await admin('feedback/'+r.feedback_id)).status,404);
 await functions.cleanup(env);assert.equal((await env.REPORTS.list()).objects.length,0);
 assert.equal((await call('/v1/feedback','POST',r)).status,410);
});

test('public schema is available without database',async t=>{
 const {env}=await runtime(t);const r=await functions.app.fetch(new Request('http://localhost/v1/contracts/schema.json'),{...env,DB:undefined,REPORTS:undefined});assert.equal(r.status,200);const s=await r.json();assert.equal(s.$defs.Feedback.additionalProperties,false);
});
test('signed index stays available with both data stores absent',async t=>{
 const {env}=await runtime(t);const {envelope,publicKey}=signedIndex();const r=await functions.app.fetch(new Request('http://localhost/v1/updates/stable/index.json'),{...env,DB:undefined,REPORTS:undefined,UPDATE_STABLE:envelope,UPDATE_PUBLIC_KEY:publicKey});assert.equal(r.status,200);
});
test('unknown index key id is rejected even with otherwise correct signature',async t=>{
 const {envelope,publicKey}=signedIndex();const e=JSON.parse(envelope);e.key_id='unknown-key';const {call}=await runtime(t,{UPDATE_STABLE:JSON.stringify(e),UPDATE_PUBLIC_KEY:publicKey});assert.equal((await call('/v1/updates/stable/index.json')).status,503);
});
test('byte budget rejects before object storage',async t=>{
 const {call,env}=await runtime(t,{FEEDBACK_DAILY_BYTES:'1'});assert.equal((await call('/v1/feedback','POST',report())).status,429);assert.equal((await env.REPORTS.list()).objects.length,0);
});
test('actual rate limiting binding rejects bursts',async t=>{
 const {call}=await runtime(t,{__rateLimit:1});assert.equal((await call('/v1/telemetry/install','POST',instance())).status,201);assert.equal((await call('/v1/telemetry/install','POST',instance())).status,429);
});
test('R2 success followed by database failure reconciles a pending report',async t=>{
 const {env}=await runtime(t);const r=report();const req=new Request('http://localhost/v1/feedback',{method:'POST',headers:{'Content-Type':'application/json','X-Delete-Token':deletion},body:JSON.stringify(r)});
 const proxy={...env,DB:{prepare(sql){if(sql.startsWith("UPDATE feedback SET state='ready'"))throw Error('synthetic private database failure');return env.DB.prepare(sql);}}};await assert.rejects(()=>functions.upload(req,proxy));assert.equal((await env.REPORTS.list()).objects.length,1);
 assert.equal((await env.DB.prepare('SELECT state FROM feedback WHERE feedback_id=?').bind(r.feedback_id).first()).state,'pending');await env.DB.prepare('UPDATE feedback SET created_at=created_at-7200 WHERE feedback_id=?').bind(r.feedback_id).run();await functions.cleanup(env);assert.equal((await env.DB.prepare('SELECT state FROM feedback WHERE feedback_id=?').bind(r.feedback_id).first()).state,'ready');
});
test('missing pending object becomes a deletion tombstone, not a false receipt',async t=>{
 const {env}=await runtime(t);const r=report();const req=()=>new Request('http://localhost/v1/feedback',{method:'POST',headers:{'Content-Type':'application/json','X-Delete-Token':deletion},body:JSON.stringify(r)});await assert.rejects(()=>functions.upload(req(),{...env,REPORTS:{get:()=>null,put:()=>{throw Error('synthetic');}}}));await env.DB.prepare('UPDATE feedback SET created_at=created_at-7200 WHERE feedback_id=?').bind(r.feedback_id).run();await functions.cleanup(env);assert.equal((await env.DB.prepare('SELECT state FROM feedback WHERE feedback_id=?').bind(r.feedback_id).first()).state,'deleted');await assert.rejects(()=>functions.upload(req(),env),e=>e.status===410);
});
test('deleting before first telemetry blocks late creation without counting an install',async t=>{
 const {call,admin}=await runtime(t);const v=instance();assert.equal((await call('/v1/telemetry/install','DELETE',{schema_version:1,installation_id:v.installation_id})).status,204);assert.equal((await call('/v1/telemetry/install','POST',v)).status,410);assert.equal((await (await admin('stats')).json()).new_reported_instances,0);
});
test('same-second feedback pagination does not skip rows',async t=>{
 const {call,admin}=await runtime(t);for(let i=0;i<3;i++)await call('/v1/feedback','POST',report());const one=await (await admin('feedback?limit=2')).json();assert.equal(one.items.length,2);assert.ok(one.next_cursor);const two=await (await admin('feedback?limit=2&before='+encodeURIComponent(one.next_cursor))).json();assert.equal(two.items.length,1);assert.equal(new Set([...one.items,...two.items].map(x=>x.feedback_id)).size,3);
});

test('an expired index is rejected even when correctly signed',async t=>{
 const {envelope,publicKey}=signedIndex('stable',{generated_at:'2020-01-01T00:00:00.000Z',expires_at:'2020-01-02T00:00:00.000Z'});
 const {call}=await runtime(t,{UPDATE_STABLE:envelope,UPDATE_PUBLIC_KEY:publicKey});assert.equal((await call('/v1/updates/stable/index.json')).status,503);
});
test('production administration requires the dedicated hostname and bearer',async t=>{
 const {mf,call}=await runtime(t,{ENVIRONMENT:'production',ADMIN_HOSTNAME:'admin.example.com'});
 assert.equal((await call('/v1/health')).status,200);
 assert.equal((await call('/v1/admin/stats')).status,404);
 assert.equal((await mf.dispatchFetch('https://admin.example.com/v1/admin/stats')).status,401);
 assert.equal((await mf.dispatchFetch('https://admin.example.com/v1/admin/stats',{headers:{Authorization:'Bearer '+readToken}})).status,200);
 const missing=await runtime(t,{ENVIRONMENT:'production'});
 assert.equal((await missing.call('/v1/health')).status,200);
 assert.equal((await missing.admin('stats')).status,503);
});

test('feedback ZIP artifact is private, idempotent and deleted with the report',async t=>{
 const {call,admin,env}=await runtime(t);const r=report();assert.equal((await call('/v1/feedback','POST',r)).status,201);
 const zip=new TextEncoder().encode('PK\u0003\u0004 synthetic report.json PK\u0005\u0006');
 const path='/v1/feedback/'+r.feedback_id+'/artifact';
 const first=await call(path,'POST',zip,{'Content-Type':'application/zip'});assert.equal(first.status,201,await first.clone().text());
 assert.equal((await call(path,'POST',zip,{'Content-Type':'application/zip'})).status,200);
 const changed=new TextEncoder().encode('PK\u0003\u0004 changed report.json PK\u0005\u0006');
 assert.equal((await call(path,'POST',changed,{'Content-Type':'application/zip'})).status,409);
 const download=await admin('feedback/'+r.feedback_id+'/artifact');assert.equal(download.status,200);
 assert.deepEqual(new Uint8Array(await download.arrayBuffer()),zip);
 assert.equal((await call('/v1/feedback/'+r.feedback_id,'DELETE',undefined,{'X-Delete-Token':deletion})).status,202);
 assert.equal((await env.REPORTS.list()).objects.length,0);
});
test('artifact requires an existing ready report, ZIP content and valid delete token',async t=>{
 const {call}=await runtime(t);const r=report();const zip=new TextEncoder().encode('PK\u0003\u0004 report.json PK\u0005\u0006');
 const path='/v1/feedback/'+r.feedback_id+'/artifact';
 assert.equal((await call(path,'POST',zip,{'Content-Type':'application/zip'})).status,404);
 await call('/v1/feedback','POST',r);
 assert.equal((await call(path,'POST',zip,{'Content-Type':'application/json'})).status,415);
 assert.equal((await call(path,'POST',zip,{'Content-Type':'application/zip','X-Delete-Token':'a'.repeat(64)})).status,404);
 const invalid=new TextEncoder().encode('not a zip');assert.equal((await call(path,'POST',invalid,{'Content-Type':'application/zip'})).status,400);
});

test('a failed ZIP PUT can be repaired with identical bytes and no second charge',async t=>{
 const {call,admin,env}=await runtime(t);
 const r=report();await call('/v1/feedback','POST',r);
 const path='/v1/feedback/'+r.feedback_id+'/artifact';
 const bytes=new TextEncoder().encode('PK\u0003\u0004 synthetic report.json PK\u0005\u0006');
 const headers={'Content-Type':'application/zip','X-Delete-Token':deletion};
 const request=new Request('http://localhost'+path,{method:'POST',headers,body:bytes});
 const interrupted={...env,REPORTS:{get:()=>null,put:()=>{throw Error('synthetic ZIP write failure');}}};
 assert.equal((await functions.app.fetch(request,interrupted)).status,503);
 const downloadPath='feedback/'+r.feedback_id+'/artifact';
 const missing=await admin(downloadPath);
 assert.equal(missing.status,503);
 assert.equal((await missing.json()).error.code,'storage_unavailable');
 assert.equal((await admin('feedback/'+r.feedback_id)).status,200);
 const used=async()=> (await env.DB.prepare("SELECT SUM(used_bytes) AS bytes FROM budgets WHERE kind='feedback'").first()).bytes;
 const before=await used();
 assert.equal((await call(path,'POST',bytes,headers)).status,200);
 assert.equal(await used(),before);
 assert.deepEqual(new Uint8Array(await (await admin(downloadPath)).arrayBuffer()),bytes);
});

test('deletion during a ZIP PUT leaves no late attachment or success receipt',async t=>{
 const {call,admin,env}=await runtime(t);
 const r=report();await call('/v1/feedback','POST',r);
 const path='/v1/feedback/'+r.feedback_id;
 const bytes=new TextEncoder().encode('PK\u0003\u0004 synthetic report.json PK\u0005\u0006');
 const request=new Request('http://localhost'+path+'/artifact',{method:'POST',
   headers:{'Content-Type':'application/zip','X-Delete-Token':deletion},body:bytes});
 const racing={...env,REPORTS:{
   get:key=>env.REPORTS.get(key),
   delete:key=>env.REPORTS.delete(key),
   async put(...args){
     assert.equal((await call(path,'DELETE',undefined,{'X-Delete-Token':deletion})).status,202);
     await env.REPORTS.put(...args);
   }
 }};
 assert.equal((await functions.app.fetch(request,racing)).status,410);
 assert.equal((await admin('feedback/'+r.feedback_id+'/artifact')).status,404);
 assert.equal((await env.REPORTS.list()).objects.length,0);
});

test('multiple large image attachments stream privately, list, download and delete with feedback',async t=>{
 const {call,admin,env}=await runtime(t);const r=report();await call('/v1/feedback','POST',r);
 const jpeg=Buffer.alloc(1024*1024,7),raw=Buffer.alloc(2048,9),imageId=crypto.randomUUID(),rawId=crypto.randomUUID();
 for(const [id,file,name,type] of [[imageId,jpeg,'A6700-large.jpg','image/jpeg'],[rawId,raw,'A6700-large.arw','image/x-sony-arw']]){
  const path='/v1/feedback/'+r.feedback_id+'/images/'+id;
  const headers={'Content-Type':type,'Content-Length':String(file.length),'X-Filename':name,'X-Content-SHA256':sha256(file)};
  const first=await call(path,'PUT',file,headers);assert.equal(first.status,201,await first.clone().text());
  assert.equal((await call(path,'PUT',file,headers)).status,200);
 }
 const list=await admin('feedback/'+r.feedback_id+'/images');assert.equal(list.status,200);assert.equal((await list.json()).items.length,2);
 const download=await admin('images/'+imageId);assert.equal(download.status,200);assert.equal((await download.arrayBuffer()).byteLength,jpeg.length);
 assert.equal((await call('/v1/feedback/'+r.feedback_id,'DELETE',undefined,{'X-Delete-Token':deletion})).status,202);
 assert.equal((await env.REPORTS.list()).objects.length,0);
});
test('image type, size and credential validation happens before storage',async t=>{
 const {call,env}=await runtime(t);const r=report();await call('/v1/feedback','POST',r);const id=crypto.randomUUID();
 const file=Buffer.from('jpeg');
 const base='/v1/feedback/'+r.feedback_id+'/images/'+id;
 assert.equal((await call(base,'PUT',file,{'Content-Type':'application/octet-stream','Content-Length':String(file.length),'X-Filename':'bad.exe','X-Content-SHA256':sha256(file)})).status,415);
 assert.throws(()=>functions.fileMeta(new Request('http://localhost',{method:'PUT',headers:{'Content-Type':'image/jpeg','Content-Length':String(200*1024*1024+1),'X-Filename':'large.jpg','X-Content-SHA256':sha256(file)}})),/body_too_large/);
 assert.equal((await call(base,'PUT',file,{'Content-Type':'image/jpeg','Content-Length':String(file.length),'X-Filename':'ok.jpg','X-Content-SHA256':sha256(file),'X-Delete-Token':'a'.repeat(64)})).status,404);
 assert.equal((await env.REPORTS.list()).objects.length,1);
});
