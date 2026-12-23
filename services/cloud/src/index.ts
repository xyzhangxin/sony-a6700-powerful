import type {Env} from './types';
import {VERSION} from './types';
import {ApiError,fail,json,now} from './contracts/http';
import {telemetry} from './telemetry/install';
import {submitWeb} from './telemetry/web';
import {usageEvents} from './telemetry/events';
import {upload,uploadArtifact,removeFeedback} from './feedback/upload';
import {uploadImage} from './feedback/images';
import {serveIndex} from './updates/index';
import {admin} from './admin/api';
import {cleanup} from './jobs/cleanup';
import {apiSchema} from './contracts/validation';
import {
  deleteShutterSound,
  getShutterSoundAudio,
  listShutterSounds,
  recordShutterSoundInstall,
  setShutterSoundFavorite,
  uploadShutterSound,
} from './shutter_sounds/api';
import {listLookStats, recordLookInstall, setLookFavorite} from './looks/api';

const SOUND_LIST_PATH='/v1/shutter-sounds';
const SOUND_AUDIO_PATH=/^\/v1\/shutter-sounds\/([A-Za-z0-9-]+)\/audio$/;
const LOOK_STATS_PATH='/v1/looks/stats';

async function route(request:Request,env:Env):Promise<Response>{
  const url=new URL(request.url),path=url.pathname,method=request.method;
  const queryAllowed=path.startsWith('/v1/admin/') || (method==='GET' && path==='/v1/shutter-sounds');
  if(url.search && !queryAllowed)fail(400,'query_not_supported');
  if(method==='GET' && path==='/v1/health')return json({service:'powerful6700-cloud',version:VERSION});
  if(method==='GET' && path==='/v1/contracts/schema.json')return json(apiSchema);
  const index=/^\/v1\/updates\/(stable|testing)\/index\.json$/.exec(path);
  if(method==='GET' && index)return serveIndex(request,env,index[1]);
  if(method==='POST' && (path==='/v1/web/events'||path==='/v1/web/feedback'))return submitWeb(request,env,path==='/v1/web/feedback');
  if(path.startsWith('/v1/admin/')){
    if(env.ENVIRONMENT!=='local'){
      if(!env.ADMIN_HOSTNAME || !/^[a-z0-9]+(?:[.-][a-z0-9]+)+$/.test(env.ADMIN_HOSTNAME))fail(503,'admin_unconfigured');
      if(url.hostname!==env.ADMIN_HOSTNAME)fail(404,'not_found');
    }
    return admin(request,env,path);
  }
  if(method==='GET' && path===SOUND_LIST_PATH)return listShutterSounds(request,env);
  if(method==='POST' && path===SOUND_LIST_PATH)return uploadShutterSound(request,env);
  const soundAudio=SOUND_AUDIO_PATH.exec(path);
  if(method==='GET' && soundAudio)return getShutterSoundAudio(request,env,soundAudio[1]);
  const soundFavorite=/^\/v1\/shutter-sounds\/([A-Za-z0-9-]+)\/favorite$/.exec(path);
  if(method==='PUT' && soundFavorite)return setShutterSoundFavorite(request,env,soundFavorite[1]);
  const soundInstall=/^\/v1\/shutter-sounds\/([A-Za-z0-9-]+)\/install$/.exec(path);
  if(method==='POST' && soundInstall)return recordShutterSoundInstall(request,env,soundInstall[1]);
  const soundDelete=/^\/v1\/shutter-sounds\/([A-Za-z0-9-]+)$/.exec(path);
  if(method==='DELETE' && soundDelete)return deleteShutterSound(request,env,soundDelete[1]);
  if(method==='GET' && path===LOOK_STATS_PATH)return listLookStats(env);
  const lookFavorite=/^\/v1\/looks\/([0-9a-fA-F]{64})\/favorite$/.exec(path);
  if(method==='PUT' && lookFavorite)return setLookFavorite(request,env,lookFavorite[1]);
  const lookInstall=/^\/v1\/looks\/([0-9a-fA-F]{64})\/install$/.exec(path);
  if(method==='POST' && lookInstall)return recordLookInstall(request,env,lookInstall[1]);
  if(method==='POST' && path==='/v1/telemetry/events')return usageEvents(request,env);
  if(['POST','DELETE'].includes(method) && path==='/v1/telemetry/install')return telemetry(request,env);
  if(method==='POST' && path==='/v1/feedback')return upload(request,env);
  const image=/^\/v1\/feedback\/([a-f0-9-]+)\/images\/([a-f0-9-]+)$/.exec(path);
  if(method==='PUT' && image)return uploadImage(request,env,image[1],image[2]);
  const artifact=/^\/v1\/feedback\/([a-f0-9-]+)\/artifact$/.exec(path);
  if(method==='POST' && artifact)return uploadArtifact(request,env,artifact[1]);
  const deletion=/^\/v1\/feedback\/([a-f0-9-]+)$/.exec(path);
  if(method==='DELETE' && deletion)return removeFeedback(request,env,deletion[1]);
  fail(404,'not_found');
}
export default {
  async fetch(request:Request,env:Env):Promise<Response>{
    const id=crypto.randomUUID();let origin:string|null=null;
    const path=new URL(request.url).pathname;
    const publicSoundRead=request.method==='GET' && (path===SOUND_LIST_PATH || SOUND_AUDIO_PATH.test(path) || path===LOOK_STATS_PATH);
    try{
      const requested=request.headers.get('Origin');
      if(publicSoundRead){
        origin='*';
      }else if(requested){
        let allowed:unknown;try{allowed=JSON.parse(env.ALLOWED_ORIGINS || '[]');}catch{fail(503,'service_unconfigured');}
        if(!Array.isArray(allowed) || !allowed.includes(requested))fail(403,'origin_not_allowed');origin=requested;
      }
      let response:Response;
      if(request.method==='OPTIONS'){
        response=new Response(null,{status:204,headers:{'Access-Control-Allow-Methods':'GET, POST, PUT, DELETE, PATCH, OPTIONS','Access-Control-Allow-Headers':'Content-Type, X-Delete-Token, Authorization, If-None-Match','Access-Control-Max-Age':'600','Cache-Control':'no-store'}});
      }else response=await route(request,env);
      response.headers.set('X-Request-ID',id);
      if(origin){response.headers.set('Access-Control-Allow-Origin',origin);response.headers.set('Access-Control-Expose-Headers','ETag, X-Request-ID, Retry-After');}
      if(origin && origin!=='*')response.headers.set('Vary','Origin');
      return response;
    }catch(error){
      const budget=error instanceof Error && error.message.includes('budget_exhausted');
      const status=error instanceof ApiError?error.status:budget?429:503;
      const code=error instanceof ApiError?error.code:budget?'daily_budget_exceeded':'service_unavailable';
      const response=json({error:{code,request_id:id}},status);
      response.headers.set('X-Request-ID',id);
      if(error instanceof ApiError && error.retryAfter)response.headers.set('Retry-After',String(error.retryAfter));
      if(budget)response.headers.set('Retry-After',String(86400-now()%86400));
      if(origin)response.headers.set('Access-Control-Allow-Origin',origin);
      if(origin && origin!=='*')response.headers.set('Vary','Origin');
      // Deliberately no console logging of error objects, request data or secrets.
      return response;
    }
  },
  async scheduled(_event:ScheduledController,env:Env):Promise<void>{try{await cleanup(env);}catch{throw new Error('cleanup_failed');}}
};
