// Generate documentation from the exact JSON schema consumed by the Worker.
import {readFile,writeFile} from 'node:fs/promises';
const root=new URL('../',import.meta.url);
const schema=JSON.parse(await readFile(new URL('src/contracts/api.schema.json',root),'utf8'));
const ref=name=>({$ref:'#/components/schemas/'+name});
const response=(code,description)=>({[code]:{description}});
const body=name=>({required:true,content:{'application/json':{schema:ref(name)}}});
const zipBody={required:true,content:{'application/zip':{schema:{type:'string',format:'binary'}}}};
const token={name:'X-Delete-Token',in:'header',required:true,description:'Client-generated 32-byte random secret as 64 lowercase hex; retain locally; never a global app API key.',schema:{type:'string',pattern:'^[0-9a-f]{64}$'}};
const errors={400:{description:'Invalid JSON, unknown field, unsupported schema or consent'},409:{description:'ID already bound to different content/credential'},413:{description:'Body too large'},415:{description:'JSON only; compressed body rejected'},429:{description:'Rate or persisted daily budget exceeded'},503:{description:'Paused, unconfigured or temporarily unavailable'}};
const paths={
 '/v1/web/events':{post:{requestBody:body('WebEvent'),responses:{200:{description:'Duplicate'},201:{description:'Anonymous action result'},...errors}}},
 '/v1/web/feedback':{post:{requestBody:body('WebFeedback'),responses:{200:{description:'Duplicate'},201:{description:'Previewed failure receipt'},...errors}}},
 '/v1/admin/web/dashboard':{get:{security:[{adminRead:[]}],parameters:[{name:'days',in:'query',schema:{enum:[1,7,30],default:7}}],responses:response(200,'Read-only HTML summary')}},
 '/v1/admin/web':{get:{security:[{adminRead:[]}],parameters:[{name:'days',in:'query',schema:{enum:[1,7,30],default:7}}],responses:response(200,'UTC version totals and latest 50 manual reports')}},
 '/v1/health':{get:{responses:response(200,'Service version only')}},
 '/v1/contracts/schema.json':{get:{responses:response(200,'Canonical request JSON schema')}},
 '/v1/updates/{channel}/index.json':{get:{parameters:[{name:'channel',in:'path',required:true,schema:{enum:['stable','testing']}}],responses:{200:{description:'Ed25519 signed envelope; clients MUST verify their pinned key, sequence, expiry and package compatibility.'},304:{description:'Use previously validated exact ETag content'},503:{description:'No valid signed index configured'}}}},
 '/v1/shutter-sounds':{
  get:{parameters:[{name:'sort',in:'query',schema:{enum:['popular','recent','favorites'],default:'popular'}},{name:'limit',in:'query',schema:{type:'integer',minimum:1,maximum:100,default:50}},{name:'offset',in:'query',schema:{type:'integer',minimum:0,maximum:5000,default:0}}],responses:{200:{description:'Published community shutter sounds with install/favorite counts and builtin_stats'},400:{description:'Invalid query parameters'}}},
  post:{parameters:[token],requestBody:body('ShutterSoundUpload'),responses:{201:{description:'Validated canonical 24kHz 16-bit mono PCM WAV published to marketplace'},200:{description:'Identical sound_id, audio bytes and delete token already published'},...errors,410:{description:'Sound ID was hidden or deleted'}}}
 },
 '/v1/shutter-sounds/{id}':{
  delete:{parameters:[token,{name:'id',in:'path',required:true,schema:{type:'string',format:'uuid'}}],responses:{204:{description:'Uploader-owned sound removed and WAV blob deleted'},404:{description:'Unknown ID or wrong delete token'},...errors}}
 },
 '/v1/shutter-sounds/{id}/audio':{
  get:{parameters:[{name:'id',in:'path',required:true,schema:{type:'string',format:'uuid'}}],responses:{200:{description:'Canonical 24kHz 16-bit mono PCM WAV audio',content:{'audio/wav':{schema:{type:'string',format:'binary'}}}},304:{description:'Unchanged ETag'},404:{description:'Unknown, hidden or deleted sound'}}}
 },
 '/v1/shutter-sounds/{id}/favorite':{
  put:{parameters:[{name:'id',in:'path',required:true,schema:{type:'string'}}],requestBody:body('ShutterSoundFavorite'),responses:{200:{description:'Per-instance deduplicated favorite state updated with authoritative favorite_count'},404:{description:'Unknown or unavailable sound'},...errors}}
 },
 '/v1/shutter-sounds/{id}/install':{
  post:{parameters:[{name:'id',in:'path',required:true,schema:{type:'string'}}],requestBody:body('ShutterSoundInstall'),responses:{201:{description:'Verified physical camera installation recorded and install_count updated'},200:{description:'Idempotent retry or same-day instance deduplication'},404:{description:'Unknown or unavailable sound'},...errors}}
 },
 '/v1/looks/stats':{
  get:{responses:{200:{description:'Aggregate look install and favorite counts keyed by 64-hex SHA-256'}}}
 },
 '/v1/looks/{id}/favorite':{
  put:{parameters:[{name:'id',in:'path',required:true,schema:{type:'string',pattern:'^[0-9a-f]{64}$'}}],requestBody:body('LookFavorite'),responses:{200:{description:'Per-instance deduplicated look favorite state updated with authoritative favorite_count'},404:{description:'Invalid look SHA-256'},...errors}}
 },
 '/v1/looks/{id}/install':{
  post:{parameters:[{name:'id',in:'path',required:true,schema:{type:'string',pattern:'^[0-9a-f]{64}$'}}],requestBody:body('LookInstall'),responses:{201:{description:'Verified physical camera look write recorded and install_count updated'},200:{description:'Idempotent retry or same-day instance deduplication'},404:{description:'Invalid look SHA-256'},...errors}}
 },
 '/v1/admin/shutter-sounds':{
  get:{security:[{adminRead:[]}],parameters:[{name:'limit',in:'query',schema:{type:'integer',minimum:1,maximum:100,default:50}},{name:'state',in:'query',schema:{enum:['all','published','hidden','deleted'],default:'all'}}],responses:{200:{description:'Community shutter sound moderation list'},401:{description:'Unauthorized'}}}
 },
 '/v1/admin/shutter-sounds/{id}/audio':{
  get:{security:[{adminRead:[]}],parameters:[{name:'id',in:'path',required:true,schema:{type:'string',format:'uuid'}}],responses:{200:{description:'Audition published or hidden sound WAV',content:{'audio/wav':{schema:{type:'string',format:'binary'}}}},401:{description:'Unauthorized'},404:{description:'Absent or deleted'}}}
 },
 '/v1/admin/shutter-sounds/{id}':{
  patch:{security:[{adminWrite:[]}],parameters:[{name:'id',in:'path',required:true,schema:{type:'string',format:'uuid'}}],requestBody:body('ShutterSoundModeration'),responses:{200:{description:'Moderation state updated and audited'},401:{description:'Unauthorized'},404:{description:'Unknown sound'},410:{description:'Deleted sound cannot be restored'}}}
 },
 '/v1/telemetry/events':{post:{parameters:[token],requestBody:body('UsageEvent'),responses:{201:{description:'Event persisted and deduplicated by event_id'},200:{description:'Identical event already accepted'},...errors}}},
 '/v1/telemetry/install':{
  post:{parameters:[token],requestBody:body('Installation'),responses:{201:{description:'New reported instance accepted'},200:{description:'Existing instance updated, daily fact deduplicated'},...errors,410:{description:'Instance deletion tombstone present'}}},
  delete:{parameters:[token],requestBody:body('DeleteInstallation'),responses:{204:{description:'Instance removed or tombstoned; anonymous historical aggregates retained'},...errors}}
 },
 '/v1/feedback':{post:{parameters:[token],requestBody:body('Feedback'),responses:{201:{description:'Persisted report with feedback_id, status=received, expires_at'},200:{description:'Same ID, exact bytes and credential already accepted'},...errors,410:{description:'Deleted, expired or failed report cannot be revived'}}}},
 '/v1/feedback/{id}':{delete:{parameters:[token,{name:'id',in:'path',required:true,schema:{type:'string',format:'uuid'}}],responses:{202:{description:'Private object removed, deletion tombstone retained'},404:{description:'Unknown ID or wrong secret'},...errors}}},
 '/v1/admin/stats':{get:{security:[{adminRead:[]}],parameters:[{name:'days',in:'query',schema:{enum:[1,7,30],default:7}}],responses:{200:{description:'UTC voluntary reported-instance aggregates; small distribution groups merged'},401:{description:'Unauthorized'}}}},
 '/v1/feedback/{id}/artifact':{post:{parameters:[token,{name:'id',in:'path',required:true,schema:{type:'string',format:'uuid'}}],requestBody:zipBody,responses:{201:{description:'Private ZIP artifact stored with SHA-256 and bounded size'},200:{description:'Same artifact bytes already accepted'},...errors,409:{description:'Artifact content conflicts or JSON report is not ready'},410:{description:'Deleted or expired report cannot accept an artifact'}}}},
 '/v1/admin/feedback/{id}/artifact':{get:{security:[{adminRead:[]}],parameters:[{name:'id',in:'path',required:true,schema:{type:'string',format:'uuid'}}],responses:{200:{description:'Private ZIP attachment, maintainer authenticated and audited',content:{'application/zip':{schema:{type:'string',format:'binary'}}}},401:{description:'Unauthorized'},404:{description:'Absent, expired or deleted'}}}},
 '/v1/feedback/{id}/images/{image_id}':{put:{parameters:[token,{name:'id',in:'path',required:true,schema:{type:'string',format:'uuid'}},{name:'image_id',in:'path',required:true,schema:{type:'string',format:'uuid'}}],requestBody:{required:true,content:{'image/*':{schema:{type:'string',format:'binary'}}}},responses:{201:{description:'Private image streamed to R2 without buffering in Worker memory'},200:{description:'Same image already accepted'},400:{description:'Invalid filename, body or content hash'},404:{description:'Unknown feedback or wrong delete token'},409:{description:'Image conflict or JSON report not ready'},411:{description:'Content-Length required'},413:{description:'Image exceeds 200MiB'},415:{description:'Unsupported image type'},429:{description:'Rate, image count or byte budget exceeded'},503:{description:'Paused or storage unavailable'}}}},
 '/v1/admin/feedback/{id}/images':{get:{security:[{adminRead:[]}],parameters:[{name:'id',in:'path',required:true,schema:{type:'string',format:'uuid'}}],responses:{200:{description:'Image metadata list without object paths or delete credentials'},401:{description:'Unauthorized'},404:{description:'Absent, expired or deleted'}}}},
 '/v1/admin/images/{image_id}':{get:{security:[{adminRead:[]}],parameters:[{name:'image_id',in:'path',required:true,schema:{type:'string',format:'uuid'}}],responses:{200:{description:'Private image body with original content type',content:{'image/*':{schema:{type:'string',format:'binary'}}}},401:{description:'Unauthorized'},404:{description:'Absent image'}}}},
 '/v1/admin/feedback':{get:{security:[{adminRead:[]}],parameters:[{name:'limit',in:'query',schema:{type:'integer',minimum:1,maximum:50,default:20}},{name:'before',in:'query',schema:{type:'string'},description:'Use returned next_cursor unchanged'}],responses:{200:{description:'items and next_cursor, excluding private object paths or deletion hashes'},401:{description:'Unauthorized'}}}},
 '/v1/admin/feedback/{id}':{
  parameters:[{name:'id',in:'path',required:true,schema:{type:'string',format:'uuid'}}],
  get:{security:[{adminRead:[]}],responses:{200:{description:'Original JSON, private/no-store, audited'},401:{description:'Unauthorized'},404:{description:'Absent, expired or deleted'}}},
  patch:{security:[{adminWrite:[]}],requestBody:body('Triage'),responses:{200:{description:'Classification updated; original report immutable'},401:{description:'Unauthorized'}}}
 }
};
const components=JSON.parse(JSON.stringify(schema.$defs).replaceAll('#/$defs/','#/components/schemas/'));
components.Triage={type:'object',required:['triage'],additionalProperties:false,properties:{triage:{enum:['new','triaged','resolved']}}};
components.ShutterSoundModeration={type:'object',required:['state'],additionalProperties:false,properties:{state:{enum:['published','hidden','deleted']}}};
const publicServer={url:'https://powerful6700-api.susukele.com',description:'Public client API'};
const adminServer={url:'https://powerful6700-admin.susukele.com',description:'Dedicated management host; bearer required'};
for(const [path,item] of Object.entries(paths))if(path.startsWith('/v1/admin/'))item.servers=[adminServer];
const spec={openapi:'3.1.0',info:{title:'Powerful6700 Cloud API',version:'0.3.0',description:'No camera access. Anonymous public writes are not proof of genuine installations. Feedback may include a private, bounded ZIP artifact alongside structured metadata.'},servers:[publicServer],paths,components:{schemas:components,securitySchemes:{adminRead:{type:'http',scheme:'bearer',description:'Maintainer read secret, never shipped to clients'},adminWrite:{type:'http',scheme:'bearer',description:'Separate maintainer classification secret'}}}};
const output=JSON.stringify(spec,null,2)+'\n';const path=new URL('docs/openapi.json',root);
if(process.argv.includes('--check')){if(await readFile(path,'utf8')!==output)throw Error('OpenAPI is stale: run npm run contracts');}
else await writeFile(path,output);
