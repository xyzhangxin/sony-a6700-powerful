// Only synthetic client payloads. Run from the local Cloud worker project.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
const {runtime}=await import(pathToFileURL(resolve('tests/helpers.mjs')));
test('PBA Go payloads and idempotent retry on the local Powerful6700 worker',async t=>{
 const {call,admin}=await runtime(t);
 const rows=readFileSync(process.env.PBA_SYNTHETIC_REPORTS,'utf8').trim().split('\n');
 assert.equal(rows.length,6);
 for(const [i,raw] of rows.entries()){
  const body=JSON.parse(raw);
  const receipt=await call(body.feedback_id?'/v1/feedback':'/v1/telemetry/events','POST',raw);
  const ack=await receipt.json();
  assert.equal(receipt.status,i===1?200:201,JSON.stringify(ack));
  if(body.feedback_id){assert.equal(ack.status,'received');assert.equal(ack.feedback_id,body.feedback_id);}
  else assert.equal(ack.event_id,body.event_id);
 }
 const stats=await (await admin('stats?days=1')).json();
 for(const k of ['pv','uv','flash_success_count','error_count'])assert.equal(stats.usage[k],1);
});
test('Default usage and detailed PBA reports on the local Worker',async t=>{
 const {call,admin}=await runtime(t);
 const rows=readFileSync(process.env.PBA_SYNTHETIC_REPORTS+'.details','utf8').trim().split('\n');
 assert.equal(rows.length,5);
 for(const [i,raw] of rows.entries()){
  const b=JSON.parse(raw);
  if(i===0)assert.equal(b.consent_version,'usage-default-on-v1');
  else assert.ok(b.diagnostic.events.length>1);
  const res=await call(i?'/v1/feedback':'/v1/telemetry/events','POST',raw);
  const ack=await res.json();
  assert.equal(res.status,201,JSON.stringify(ack));
  if(i)assert.equal(ack.feedback_id,b.feedback_id);
  else assert.equal(ack.event_id,b.event_id);
 }
 const {usage}=await (await admin('stats?days=1')).json();
 assert.equal(usage.pv,1);
 assert.equal(usage.uv,1);
 assert.equal(usage.error_count,0);
});
test('PBA manual supplement with screenshot uses existing private feedback routes',async t=>{
 const {call}=await runtime(t);
 const {request,path,jpeg}=JSON.parse(readFileSync(process.env.PBA_SYNTHETIC_REPORTS+'.form','utf8'));
 const image=Buffer.from(jpeg,'base64');
 const {createHash}=await import('node:crypto');
 const hash=createHash('sha256').update(image).digest('hex');
 const headers={'Content-Type':'image/jpeg','X-Filename':'screenshot.jpg','X-Content-SHA256':hash,'Content-Length':String(image.length)};
 assert.equal((await call('/v1/feedback','POST',request)).status,201);
 for(const status of [201,200]){
  const r=await call(path,'PUT',image,headers);
  const ack=await r.json();
  assert.equal(r.status,status,JSON.stringify(ack));
  assert.equal(ack.feedback_id,request.feedback_id);
  assert.equal(ack.sha256,hash);
 }
});
test('PBA private comparisons and idempotent archive retry',async t=>{
 const {call}=await runtime(t);
 const {request,zip}=JSON.parse(readFileSync(process.env.PBA_SYNTHETIC_REPORTS+'.diffs','utf8'));
 const data=Buffer.from(zip,'base64');
 const {createHash}=await import('node:crypto');
 assert.ok(request.diagnostic.events.some(e=>e.step_id==='pba.details.checks_2050.transactions_3'));
 assert.equal((await call('/v1/feedback','POST',request)).status,201);
 for(const status of [201,200]){
  const res=await call('/v1/feedback/'+request.feedback_id+'/artifact','POST',data,{'Content-Type':'application/zip'});
  const ack=await res.json();
  assert.equal(res.status,status,JSON.stringify(ack));
  assert.equal(ack.feedback_id,request.feedback_id);
  assert.equal(ack.artifact,'zip');
  assert.equal(ack.bytes,data.length);
  assert.equal(ack.sha256,createHash('sha256').update(data).digest('hex'));
 }
});
test('Native guard report from the emulated base reader',async t=>{
 const path=process.env.PBA_SYNTHETIC_REPORTS+'.guard';
 const {existsSync}=await import('node:fs');
 if(!existsSync(path))return t.skip('run scripts/test_native_guard.py with PBA_SYNTHETIC_REPORTS');
 const {call}=await runtime(t);
 const {request,zip}=JSON.parse(readFileSync(path,'utf8'));
 const data=Buffer.from(zip,'base64');
 const {createHash}=await import('node:crypto');
 assert.ok(request.diagnostic.events.some(e=>e.step_id==='pba.details.checks_1.transactions_1'));
 assert.equal((await call('/v1/feedback','POST',request)).status,201);
 const res=await call('/v1/feedback/'+request.feedback_id+'/artifact','POST',data,{'Content-Type':'application/zip'});
 const ack=await res.json();
 assert.equal(res.status,201,JSON.stringify(ack));
 assert.equal(ack.feedback_id,request.feedback_id);
 assert.equal(ack.sha256,createHash('sha256').update(data).digest('hex'));
});
test('Local journal diagnostics without a USB session',async t=>{
 const {call}=await runtime(t);
 const {request,zip}=JSON.parse(readFileSync(process.env.PBA_SYNTHETIC_REPORTS+'.journal','utf8'));
 assert.equal(request.diagnostic.stage_id,'pba.journal.pending_started');
 assert.equal(request.diagnostic.error_code,'record_failed');
 const response=await call('/v1/feedback','POST',request);
 assert.equal(response.status,201,await response.text());
 const res=await call('/v1/feedback/'+request.feedback_id+'/artifact','POST',Buffer.from(zip,'base64'),{'Content-Type':'application/zip'});
 assert.equal(res.status,201,await res.text());
});
