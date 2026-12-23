import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {deletion,functions,runtime,sha256} from './helpers.mjs';

function makeWav({sampleRate=24000,channels=1,bits=16,frames=1200,amplitude=4000,extraChunk=false,seed=0}={}){
  const bytesPerSample=bits/8;
  const dataLen=frames*channels*bytesPerSample;
  const junkLen=extraChunk?16:0;
  const buf=Buffer.alloc(44+dataLen+(extraChunk?8+junkLen:0));
  buf.write('RIFF',0,'ascii');
  buf.writeUInt32LE(buf.length-8,4);
  buf.write('WAVE',8,'ascii');
  buf.write('fmt ',12,'ascii');
  buf.writeUInt32LE(16,16);
  buf.writeUInt16LE(1,20);
  buf.writeUInt16LE(channels,22);
  buf.writeUInt32LE(sampleRate,24);
  buf.writeUInt32LE(sampleRate*channels*bytesPerSample,28);
  buf.writeUInt16LE(channels*bytesPerSample,32);
  buf.writeUInt16LE(bits,34);
  let off=36;
  if(extraChunk){
    buf.write('JUNK',off,'ascii');
    buf.writeUInt32LE(junkLen,off+4);
    buf.fill(0x55,off+8,off+8+junkLen);
    off+=8+junkLen;
  }
  buf.write('data',off,'ascii');
  buf.writeUInt32LE(dataLen,off+4);
  const pcmOff=off+8;
  if(bits===16){
    for(let i=0;i<frames*channels;i++){
      const sample=amplitude===0?0:Math.round(Math.sin((i+seed)*0.15)*amplitude);
      buf.writeInt16LE(sample,pcmOff+i*2);
    }
  }
  return buf;
}

function uploadPayload(overrides={}){
  const wav=overrides.wav ?? makeWav();
  const body={
    schema_version:1,
    sound_id:randomUUID(),
    installation_id:randomUUID(),
    consent_version:'shutter-sound-share-v1',
    title:'清脆机械快门',
    description:'测试用自定义机械快门声',
    author:'摄影测试员',
    tags:['机械','清脆'],
    license:'CC0-1.0',
    wav_base64:wav.toString('base64'),
    ...overrides,
  };
  delete body.wav;
  return body;
}

test('community shutter sound upload publishes canonical WAV, lists, streams with ETag and handles idempotency', async t=>{
  const {call,env}=await runtime(t);
  const rawWithJunk=makeWav({frames:48000,extraChunk:true,seed:1});
  const payload=uploadPayload({wav:rawWithJunk});

  const created=await call('/v1/shutter-sounds','POST',payload);
  assert.equal(created.status,201);
  const item=await created.json();
  assert.equal(item.sound_id,payload.sound_id);
  assert.equal(item.title,'清脆机械快门');
  assert.equal(item.author,'摄影测试员');
  assert.deepEqual(item.tags,['机械','清脆']);
  assert.equal(item.sample_rate,24000);
  assert.equal(item.channels,1);
  assert.equal(item.bit_depth,16);
  assert.equal(item.duration_ms,2000);
  // Extra JUNK chunk stripped -> exact canonical 44 + 48000*2 bytes
  assert.equal(item.bytes,44+48000*2);
  assert.equal(item.install_count,0);
  assert.equal(item.favorite_count,0);
  assert.equal('delete_hash' in item,false);
  assert.equal('uploader_key' in item,false);
  assert.equal('object_key' in item,false);

  // Audio stored in dedicated SHUTTER_SOUNDS R2 bucket, never in private REPORTS bucket
  assert.equal((await env.SHUTTER_SOUNDS.list()).objects.length,1);
  assert.equal((await env.REPORTS.list()).objects.length,0);

  // Idempotent retry with same ID, audio & token returns 200
  const retry=await call('/v1/shutter-sounds','POST',payload);
  assert.equal(retry.status,200);

  // Conflicting token with same ID returns 409
  const wrongToken=await call('/v1/shutter-sounds','POST',payload,{'X-Delete-Token':'f'.repeat(64)});
  assert.equal(wrongToken.status,409);

  // Duplicate audio with a new ID returns 409 duplicate_audio
  const dup=await call('/v1/shutter-sounds','POST',{...payload,sound_id:randomUUID()});
  assert.equal(dup.status,409);
  assert.equal((await dup.json()).error.code,'duplicate_audio');

  // Public list returns the sound and builtin_stats
  const cameraOrigin={Origin:'http://192.168.1.50:6700'};
  const listRes=await call('/v1/shutter-sounds?sort=recent&limit=20&offset=0','GET',undefined,cameraOrigin);
  assert.equal(listRes.status,200);
  assert.equal(listRes.headers.get('access-control-allow-origin'),'*');
  assert.equal(listRes.headers.get('access-control-allow-credentials'),null);
  const listed=await listRes.json();
  assert.equal(listed.total,1);
  assert.equal(listed.items[0].sound_id,payload.sound_id);
  assert.deepEqual(listed.builtin_stats['336BFC4B-BBDB-4285-ADDF-353B4D2223F9'],{install_count:0,favorite_count:0});

  // Audio download returns canonical WAV and honors ETag
  const audio=await call(`/v1/shutter-sounds/${payload.sound_id}/audio`,'GET',undefined,cameraOrigin);
  assert.equal(audio.status,200);
  assert.equal(audio.headers.get('access-control-allow-origin'),'*');
  assert.equal(audio.headers.get('content-type'),'audio/wav');
  const bytes=new Uint8Array(await audio.arrayBuffer());
  assert.equal(bytes.byteLength,item.bytes);
  assert.equal(sha256(bytes),item.wav_sha256);
  const etag=audio.headers.get('etag');
  const denied=await call('/v1/shutter-sounds','POST',payload,cameraOrigin);
  assert.equal(denied.status,403);
  assert.equal(denied.headers.get('access-control-allow-origin'),null);
  assert.ok(etag);
  const notModified=await call(`/v1/shutter-sounds/${payload.sound_id}/audio`,'GET',undefined,{'If-None-Match':etag});
  assert.equal(notModified.status,304);
});

test('upload rejects invalid WAV parameters, silence, duration overflow, bad title and bad schema', async t=>{
  const {call}=await runtime(t);
  const cases=[
    uploadPayload({wav:makeWav({sampleRate:44100})}),
    uploadPayload({wav:makeWav({channels:2})}),
    uploadPayload({wav:makeWav({frames:48001})}),
    uploadPayload({wav:makeWav({amplitude:0})}),
    uploadPayload({wav:Buffer.from('NOT_A_WAV_FILE_AT_ALL_012345678901234567890123456789')}),
    uploadPayload({title:'..bad'}),
    uploadPayload({title:'.hidden'}),
    uploadPayload({title:'bad\x00name'}),
    uploadPayload({consent_version:'wrong'}),
  ];
  for(const bad of cases){
    const res=await call('/v1/shutter-sounds','POST',bad);
    assert.equal(res.status,400);
  }
});

test('favorites and installs work for both community and built-in sounds with deduplication', async t=>{
  const {call}=await runtime(t);
  const payload=uploadPayload({wav:makeWav({seed:11})});
  assert.equal((await call('/v1/shutter-sounds','POST',payload)).status,201);

  const clientA=randomUUID();
  const clientB=randomUUID();
  const builtinId='336BFC4B-BBDB-4285-ADDF-353B4D2223F9';

  // Community favorites: deduplicated per instance, toggleable
  const fav1=await call(`/v1/shutter-sounds/${payload.sound_id}/favorite`,'PUT',{schema_version:1,installation_id:clientA,favorited:true});
  assert.equal(fav1.status,200);
  assert.equal((await fav1.json()).favorite_count,1);
  // Repeat from same client stays 1
  const fav1Repeat=await call(`/v1/shutter-sounds/${payload.sound_id}/favorite`,'PUT',{schema_version:1,installation_id:clientA,favorited:true});
  assert.equal((await fav1Repeat.json()).favorite_count,1);
  // Second client makes 2
  const fav2=await call(`/v1/shutter-sounds/${payload.sound_id}/favorite`,'PUT',{schema_version:1,installation_id:clientB,favorited:true});
  assert.equal((await fav2.json()).favorite_count,2);
  // Client A unfavorites -> 1
  const unfav=await call(`/v1/shutter-sounds/${payload.sound_id}/favorite`,'PUT',{schema_version:1,installation_id:clientA,favorited:false});
  assert.equal((await unfav.json()).favorite_count,1);

  // Built-in favorite
  const bFav=await call(`/v1/shutter-sounds/${builtinId}/favorite`,'PUT',{schema_version:1,installation_id:clientA,favorited:true});
  assert.equal(bFav.status,200);
  assert.equal((await bFav.json()).favorite_count,1);

  // Community installs: idempotent by event_id, deduplicated per instance/day, increments for distinct clients
  const ev1=randomUUID();
  const inst1=await call(`/v1/shutter-sounds/${payload.sound_id}/install`,'POST',{schema_version:1,event_id:ev1,installation_id:clientA});
  assert.equal(inst1.status,201);
  assert.deepEqual(await inst1.json(),{sound_id:payload.sound_id,install_count:1,counted:true});
  // Retry same event_id -> 200, no double count
  const inst1Retry=await call(`/v1/shutter-sounds/${payload.sound_id}/install`,'POST',{schema_version:1,event_id:ev1,installation_id:clientA});
  assert.equal(inst1Retry.status,200);
  assert.equal((await inst1Retry.json()).install_count,1);
  // Conflict reusing event_id for different sound -> 409
  const instConflict=await call(`/v1/shutter-sounds/${builtinId}/install`,'POST',{schema_version:1,event_id:ev1,installation_id:clientA});
  assert.equal(instConflict.status,409);
  // Same client same day different event_id -> 200, counted=false, stays 1
  const instSameDay=await call(`/v1/shutter-sounds/${payload.sound_id}/install`,'POST',{schema_version:1,event_id:randomUUID(),installation_id:clientA});
  assert.equal(instSameDay.status,200);
  assert.deepEqual(await instSameDay.json(),{sound_id:payload.sound_id,install_count:1,counted:false});
  // Distinct client -> 201, count=2
  const inst2=await call(`/v1/shutter-sounds/${payload.sound_id}/install`,'POST',{schema_version:1,event_id:randomUUID(),installation_id:clientB});
  assert.equal(inst2.status,201);
  assert.equal((await inst2.json()).install_count,2);

  // Built-in install
  const bInst=await call(`/v1/shutter-sounds/${builtinId}/install`,'POST',{schema_version:1,event_id:randomUUID(),installation_id:clientA});
  assert.equal(bInst.status,201);
  assert.equal((await bInst.json()).install_count,1);

  // Verify public list reflects both community and built-in counts
  const listed=await (await call('/v1/shutter-sounds?sort=popular')).json();
  assert.equal(listed.items[0].install_count,2);
  assert.equal(listed.items[0].favorite_count,1);
  assert.deepEqual(listed.builtin_stats[builtinId],{install_count:1,favorite_count:1});
});

test('uploader self-delete removes sound and allows re-uploading same audio under new ID', async t=>{
  const {call,env}=await runtime(t);
  const wav=makeWav({seed:22});
  const payload=uploadPayload({wav});
  assert.equal((await call('/v1/shutter-sounds','POST',payload)).status,201);
  assert.equal((await env.SHUTTER_SOUNDS.list()).objects.length,1);

  // Wrong token returns 404
  const badDel=await call(`/v1/shutter-sounds/${payload.sound_id}`,'DELETE',undefined,{'X-Delete-Token':'a'.repeat(64)});
  assert.equal(badDel.status,404);

  // Correct token returns 204 and deletes the R2 object
  const okDel=await call(`/v1/shutter-sounds/${payload.sound_id}`,'DELETE',undefined,{'X-Delete-Token':deletion});
  assert.equal(okDel.status,204);
  assert.equal((await env.SHUTTER_SOUNDS.list()).objects.length,0);

  // Audio and public list no longer expose it
  assert.equal((await call(`/v1/shutter-sounds/${payload.sound_id}/audio`)).status,404);
  const listed=await (await call('/v1/shutter-sounds')).json();
  assert.equal(listed.total,0);

  // Re-submitting old deleted sound_id returns 410
  assert.equal((await call('/v1/shutter-sounds','POST',payload)).status,410);

  // Re-uploading same audio under a fresh sound_id succeeds
  const fresh=await call('/v1/shutter-sounds','POST',{...payload,sound_id:randomUUID()});
  assert.equal(fresh.status,201);
});

test('admin moderation hides, auditions, restores, deletes sounds and enforces daily budget / pause switch', async t=>{
  const {call,admin,env}=await runtime(t,{SHUTTER_SOUND_DAILY_UPLOADS:'1'});
  const p1=uploadPayload({wav:makeWav({seed:31}),title:'声音一'});
  const p2=uploadPayload({wav:makeWav({seed:32}),title:'声音二'});
  assert.equal((await call('/v1/shutter-sounds','POST',p1)).status,201);
  // Daily upload budget = 1 -> second upload rejected with 429
  const over=await call('/v1/shutter-sounds','POST',p2);
  assert.equal(over.status,429);

  // Admin list and stats
  const adminList=await admin('shutter-sounds?state=published');
  assert.equal(adminList.status,200);
  assert.equal((await adminList.json()).items.length,1);

  const stats=await admin('stats?days=7');
  assert.equal(stats.status,200);
  const statsJson=await stats.json();
  assert.equal(statsJson.shutter_sounds.published_count,1);
  assert.equal(statsJson.shutter_sounds.upload_budget.used_count,1);

  // Hide sound -> invisible publicly, still audible via admin
  const hidden=await admin(`shutter-sounds/${p1.sound_id}`,'PATCH',{state:'hidden'});
  assert.equal(hidden.status,200);
  assert.equal((await call(`/v1/shutter-sounds/${p1.sound_id}/audio`)).status,404);
  assert.equal((await admin(`shutter-sounds/${p1.sound_id}/audio`)).status,200);

  // Restore sound -> visible publicly again
  const restored=await admin(`shutter-sounds/${p1.sound_id}`,'PATCH',{state:'published'});
  assert.equal(restored.status,200);
  assert.equal((await call(`/v1/shutter-sounds/${p1.sound_id}/audio`)).status,200);

  // Permanently delete via admin -> removes R2 object and cannot restore (410)
  assert.equal((await admin(`shutter-sounds/${p1.sound_id}`,'PATCH',{state:'deleted'})).status,200);
  assert.equal((await env.SHUTTER_SOUNDS.list()).objects.length,0);
  assert.equal((await admin(`shutter-sounds/${p1.sound_id}/audio`)).status,404);
  assert.equal((await admin(`shutter-sounds/${p1.sound_id}`,'PATCH',{state:'published'})).status,410);

  // Paused switch blocks new uploads/counters while permitting public GET
  const paused=await runtime(t,{SHUTTER_SOUNDS_ENABLED:'false'});
  assert.equal((await paused.call('/v1/shutter-sounds')).status,200);
  assert.equal((await paused.call('/v1/shutter-sounds','POST',uploadPayload({wav:makeWav({seed:33})}))).status,503);
});

test('R2 upload failure leaves pending, retry recovers without double-charging, cleanup reconciles and concurrent delete leaves no orphan', async t=>{
  const {call,env}=await runtime(t,{SHUTTER_SOUND_DAILY_UPLOADS:'3'});

  // 1. R2 put fails -> stays pending (not publicly listed), retry with same ID recovers without charging budget twice
  const p1=uploadPayload({wav:makeWav({seed:41}),title:'断点恢复测试'});
  const mkReq=body=>new Request('http://localhost/v1/shutter-sounds',{method:'POST',headers:{'Content-Type':'application/json','X-Delete-Token':deletion},body:JSON.stringify(body)});
  const failingR2={...env,SHUTTER_SOUNDS:{get:()=>null,put:()=>{throw Error('synthetic r2 failure');},delete:()=>{}}};
  await assert.rejects(()=>functions.uploadShutterSound(mkReq(p1),failingR2));
  assert.equal((await call('/v1/shutter-sounds')).status,200);
  assert.equal((await (await call('/v1/shutter-sounds')).json()).total,0);
  assert.equal((await env.SHUTTER_SOUNDS.list()).objects.length,0);

  const recovered=await call('/v1/shutter-sounds','POST',p1);
  assert.equal(recovered.status,200);
  assert.equal((await env.SHUTTER_SOUNDS.list()).objects.length,1);
  assert.equal((await (await call('/v1/shutter-sounds')).json()).total,1);

  // 2. D1 promotion fails after R2 put succeeded -> cron cleanup promotes pending to published
  const p2=uploadPayload({wav:makeWav({seed:42}),title:'定时补偿发布'});
  const failPromoteDb={...env,DB:{
    prepare(sql){
      if(sql.startsWith("UPDATE shutter_sounds SET state='published'"))throw Error('synthetic d1 promote failure');
      return env.DB.prepare(sql);
    },
    batch:stmts=>env.DB.batch(stmts),
  }};
  await assert.rejects(()=>functions.uploadShutterSound(mkReq(p2),failPromoteDb));
  assert.equal((await env.SHUTTER_SOUNDS.list()).objects.length,2);
  await env.DB.prepare('UPDATE shutter_sounds SET created_at=created_at-7200 WHERE sound_id=?').bind(p2.sound_id).run();
  await functions.cleanup(env);
  assert.equal((await env.DB.prepare('SELECT state FROM shutter_sounds WHERE sound_id=?').bind(p2.sound_id).first()).state,'published');
  assert.equal((await call(`/v1/shutter-sounds/${p2.sound_id}/audio`)).status,200);

  // 3. Stale pending with missing R2 object -> cron cleanup marks deleted and frees audio hash
  const p3=uploadPayload({wav:makeWav({seed:43}),title:'孤儿清理测试'});
  await assert.rejects(()=>functions.uploadShutterSound(mkReq(p3),failingR2));
  await env.DB.prepare('UPDATE shutter_sounds SET created_at=created_at-7200 WHERE sound_id=?').bind(p3.sound_id).run();
  await functions.cleanup(env);
  assert.equal((await env.DB.prepare('SELECT state FROM shutter_sounds WHERE sound_id=?').bind(p3.sound_id).first()).state,'deleted');
  assert.equal((await call('/v1/shutter-sounds','POST',p3)).status,410);

  // 4. Concurrent delete during R2 PUT leaves zero orphan object and rejects late publish with 410
  const {env:env2}=await runtime(t,{SHUTTER_SOUND_DAILY_UPLOADS:'5'});
  const p4=uploadPayload({wav:makeWav({seed:44}),title:'并发删除竞态'});
  const racing={...env2,SHUTTER_SOUNDS:{
    get:key=>env2.SHUTTER_SOUNDS.get(key),
    delete:key=>env2.SHUTTER_SOUNDS.delete(key),
    async put(...args){
      await env2.SHUTTER_SOUNDS.put(...args);
      await functions.deleteShutterSound(new Request(`http://localhost/v1/shutter-sounds/${p4.sound_id}`,{method:'DELETE',headers:{'X-Delete-Token':deletion}}),env2,p4.sound_id);
    },
  }};
  await assert.rejects(()=>functions.uploadShutterSound(mkReq(p4),racing),e=>e.status===410);
  assert.equal((await env2.SHUTTER_SOUNDS.list()).objects.length,0);
});
