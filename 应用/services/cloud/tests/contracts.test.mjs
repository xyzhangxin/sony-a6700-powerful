import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readFile,writeFile,rm,access} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {generateKeyPairSync,verify} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
const root=fileURLToPath(new URL('../',import.meta.url));
test('generated OpenAPI matches runtime schema',()=>{
 execFileSync(process.execPath,[root+'scripts/contracts.mjs','--check'],{cwd:root});
});
test('offline signer emits a valid exact-byte signature and refuses an unsafe URL',async t=>{
 const temp=await mkdtemp(join(tmpdir(),'Powerful6700-sign-test-'));t.after(()=>rm(temp,{recursive:true,force:true}));
 const {privateKey,publicKey}=generateKeyPairSync('ed25519');const keyPath=join(temp,'synthetic-private.pem');
 await writeFile(keyPath,privateKey.export({type:'pkcs8',format:'pem'}),{mode:0o600});
 const payload={schema_version:1,sequence:1,channel:'testing',generated_at:new Date().toISOString(),expires_at:new Date(Date.now()+3600000).toISOString(),artifacts:[],revoked:[]};
 const path=join(temp,'payload.json'),output=join(temp,'signed.json');const raw=JSON.stringify(payload);await writeFile(path,raw);
 execFileSync(process.execPath,[root+'scripts/sign-index.mjs',path,keyPath,'synthetic-v1',output],{cwd:root});
 const e=JSON.parse(await readFile(output,'utf8'));assert.equal(Buffer.from(e.payload,'base64').toString(),raw);assert.ok(verify(null,Buffer.from(raw),publicKey,Buffer.from(e.signature,'base64')));
 payload.artifacts=[{id:'test',version:'1.0.0',url:'http://unsafe.invalid/payload',source_url:'https://unsafe.invalid/source',bytes:1,sha256:'0'.repeat(64),kind:'package',platform:'camera',arch:'arm64',min_core_api:1}];await writeFile(path,JSON.stringify(payload));
 const refused=join(temp,'refused.json');assert.throws(()=>execFileSync(process.execPath,[root+'scripts/sign-index.mjs',path,keyPath,'synthetic-v1',refused],{cwd:root,stdio:'pipe'}));await assert.rejects(()=>access(refused));
});
