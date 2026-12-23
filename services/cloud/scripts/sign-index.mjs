// Offline tool; no network, key generation, deployment or key output.
import {readFile,writeFile} from 'node:fs/promises';
import {createPrivateKey,createPublicKey,sign} from 'node:crypto';
import {build} from 'esbuild';
import {fileURLToPath} from 'node:url';
try{
 const [payloadFile,privateFile,keyId,output]=process.argv.slice(2);
 if(!payloadFile||!privateFile||!keyId||!output)throw Error('usage');
 const key=createPrivateKey(await readFile(privateFile));if(key.asymmetricKeyType!=='ed25519')throw Error('key type');
 const payload=await readFile(payloadFile);const parsed=JSON.parse(payload);
 const envelope={payload:payload.toString('base64'),signature:sign(null,payload,key).toString('base64'),key_id:keyId};
 const pub=createPublicKey(key).export({type:'spki',format:'der'}).subarray(-32).toString('base64');
 const compiled=await build({entryPoints:[fileURLToPath(new URL('../src/updates/index.ts',import.meta.url))],bundle:true,format:'esm',platform:'node',write:false});
 const mod=await import('data:text/javascript;base64,'+Buffer.from(compiled.outputFiles[0].text).toString('base64'));
 const env={UPDATE_PUBLIC_KEY:pub,UPDATE_KEY_ID:keyId,[parsed.channel==='stable'?'UPDATE_STABLE':'UPDATE_TESTING']:JSON.stringify(envelope)};
 const result=await mod.serveIndex(new Request('http://localhost'),env,parsed.channel);
 if(result.status!==200)throw Error('invalid index');
 await writeFile(output,JSON.stringify(envelope,null,2)+'\n',{flag:'wx',mode:0o600});
 console.log('Signed index written. No network or deployment performed.');
}catch{console.error('Signing refused. Usage: node scripts/sign-index.mjs <payload.json> <Ed25519-private.pem> <key-id> <new-output.json>. Check key, schema, dates, URLs and exclusive output path.');process.exitCode=1;}
