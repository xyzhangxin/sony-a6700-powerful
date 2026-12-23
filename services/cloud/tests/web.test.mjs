import {test} from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {runtime,functions} from './helpers.mjs';
const event=()=>({schema_version:1,consent_version:'web-usage-v1',receipt:randomUUID(),web:'1.1.2',core:'1.0.24',action:'install',result:'error',code:'-74'});
const report=()=>({...event(),consent_version:'web-feedback-v1',detail:{phase:'preflight',block_access_ok:0,failed_sector:0,flash_sectors_checked:0}});
const events='/v1/web/events', feedback='/v1/web/feedback';
test('web results and manual details remain separate, private, deduplicated and expire',async t=>{
 const {admin,call,env}=await runtime(t);
 const a=event(),b=report();
 const codes=await Promise.all([a,a].map(async v=>(await call(events,'POST',v)).status));
 assert.deepEqual(codes.sort(),[200,201]);
 assert.equal((await call(events,'POST',{...a,code:'other'})).status,409);
 assert.equal((await call(events,'POST',{...event(),core:'1.1.2',result:'ok',code:'ok'})).status,201);
 assert.equal((await call(feedback,'POST',b)).status,201);
 assert.equal((await call(feedback,'POST',b)).status,200);
 assert.equal((await call('/v1/admin/web')).status,401);
 assert.equal((await call('/v1/admin/web/dashboard')).status,401);
 const dashboard=await admin('web/dashboard?days=1');
 assert.equal(dashboard.status,200);
 const html=await dashboard.text();
 assert.ok(html.includes(b.receipt)&&html.includes('-74 × 1')&&html.includes('1.1.2'));
 assert.equal((await admin('web?days=100')).status,400);
 const data=await (await admin('web?days=1')).json();
 assert.equal(data.counts.length,2);assert.equal(data.feedback.length,1);
 assert.deepEqual(data.feedback[0].detail,b.detail);assert.equal(data.feedback[0].receipt,b.receipt);
 assert.ok(!JSON.stringify(data).includes(a.receipt));
 await env.DB.prepare('UPDATE pb_web SET created_at=0').run();
 await functions.cleanup(env);
 assert.equal((await env.DB.prepare('SELECT COUNT(*) AS n FROM pb_web').first()).n,0);
});
test('web consent, size and field allowlists are enforced', async t=>{
 const {call}=await runtime(t);
 for(const v of [{pin:1234},{ip:'private'},{core:'192.168.1.1'},{name:'private'},{detail:{}},{code:'ok'},{code:'-9999'},{action:'arbitrary'},{consent_version:'other'}]){
   assert.equal((await call(events,'POST',{...event(),...v})).status,400);
 }
 for(const detail of [{phase:'preflight',message:'raw'}, {phase:'preflight',failed_sector:99999},{phase:'invalid'}]){
   assert.equal((await call(feedback,'POST',{...report(),detail})).status,400);
 }
 assert.equal((await call(events,'POST','x'.repeat(1025))).status,413);
 assert.equal((await call(events,'POST',report())).status,400);
 assert.equal((await call(feedback,'POST',event())).status,400);
});
test('web switches are independent',async t=>{
 const {call}=await runtime(t,{TELEMETRY_ENABLED:'false'});
 assert.equal((await call(events,'POST',event())).status,503);
 assert.equal((await call(feedback,'POST',report())).status,201);
});
