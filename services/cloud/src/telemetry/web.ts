import type {Env} from '../types';
import {day,fail,json,now,readJson} from '../contracts/http';
import {webSubmission} from '../contracts/validation';

export async function submitWeb(request:Request, env:Env, feedback:boolean) {
  if ((feedback ? env.FEEDBACK_ENABLED : env.TELEMETRY_ENABLED) !== 'true') fail(503,'reporting_paused');
  const kind=feedback?'feedback':'event';
  if(!env.INGRESS_LIMITER) fail(503,'service_unconfigured');
  // Bound ingress without recording a client address or allocating a persistent visitor ID.
  const row=webSubmission((await readJson(request,1024)).value,feedback);
  const {receipt,web,core,action,result,code}=row;
  if((result==='ok') !== (code==='ok')) fail(400,'invalid_result');
  if(!(await env.INGRESS_LIMITER.limit({key:'pb-web:'+kind+':'+action})).success) fail(429,'rate_limited');
  const detail=feedback ? JSON.stringify(row.detail) : null;
  const at=now();
  const write=await env.DB.prepare(
    'INSERT INTO pb_web(receipt,day,created_at,kind,web,core,action,result,code,detail) VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(receipt) DO NOTHING'
  ).bind(receipt,day(at),at,kind,web,core,action,result,code,detail).run();
  if(!write.meta.changes){
    const same=await env.DB.prepare(
      'SELECT 1 FROM pb_web WHERE receipt=? AND kind=? AND web=? AND core=? AND action=? AND result=? AND code=? AND detail IS ?'
    ).bind(receipt,kind,web,core,action,result,code,detail).first();
    if(!same)fail(409,'receipt_conflict');
  }
  return json({receipt},write.meta.changes?201:200);
}

export async function webSummary(env:Env,url:URL){
  const days=url.searchParams.get('days')||'7';
  if(!['1','7','30'].includes(days)||[...url.searchParams].length>1||
      [...url.searchParams.keys()].some(k=>k!=='days'))fail(400,'invalid_query');
  const since=day(now()-(Number(days)-1)*86400);
  const [counts,failures]=await env.DB.batch<Record<string, unknown>>([
    env.DB.prepare("SELECT web,core,action,result,code,COUNT(*) AS total FROM pb_web WHERE day>=? AND kind='event' GROUP BY web,core,action,result,code ORDER BY web DESC,core,action,total DESC").bind(since),
    env.DB.prepare("SELECT receipt,created_at,web,core,action,code,detail FROM pb_web WHERE day>=? AND kind='feedback' ORDER BY created_at DESC, receipt LIMIT 50").bind(since)
  ]);
  return {days:Number(days),timezone:'UTC',counts:counts.results,
    feedback:failures.results.map(r=>({receipt:r.receipt,created_at:r.created_at,web:r.web,core:r.core,action:r.action,code:r.code,detail:JSON.parse(String(r.detail))}))};
}
