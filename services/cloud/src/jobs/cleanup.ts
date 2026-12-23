import type {Env} from '../types';
import {digest,now} from '../contracts/http';
import {DAY} from '../types';
import {erase,FeedbackRow} from '../feedback/upload';
import {eraseShutterSound,ShutterSoundRow} from '../shutter_sounds/api';
export async function cleanup(env:Env):Promise<{checked:number}> {
  const at=now();
  const records=await env.DB.prepare("SELECT * FROM feedback WHERE (state='pending' AND created_at<?) OR state IN ('deleting','deleted') OR (state='ready' AND expires_at<=?) ORDER BY CASE WHEN state='deleted' THEN 1 ELSE 0 END,created_at LIMIT 100")
    .bind(at-3600,at).all<FeedbackRow>();
  for(const row of records.results){
    if(row.state==='pending' && row.expires_at>at){
      const object=await env.REPORTS.get(row.object_key);
      if(object && object.size===row.bytes && await digest(new Uint8Array(await object.arrayBuffer()))===row.body_sha256){
        await env.DB.prepare("UPDATE feedback SET state='ready' WHERE feedback_id=? AND state='pending'").bind(row.feedback_id).run();continue;
      }
      await erase(env,row);
    }else{
      await erase(env,row);
      if(row.state==='deleted' && row.expires_at<=at)await env.DB.prepare("DELETE FROM feedback WHERE feedback_id=? AND state='deleted' AND expires_at<=?").bind(row.feedback_id,at).run();
    }
  }
  const sounds=await env.DB.prepare("SELECT * FROM shutter_sounds WHERE (state='pending' AND created_at<?) OR state='deleting' ORDER BY created_at LIMIT 100")
    .bind(at-3600).all<ShutterSoundRow>();
  for(const row of sounds.results){
    if(row.state==='pending'){
      const object=await env.SHUTTER_SOUNDS.get(row.object_key);
      if(object && object.size===row.bytes && await digest(new Uint8Array(await object.arrayBuffer()))===row.wav_sha256){
        await env.DB.prepare("UPDATE shutter_sounds SET state='published',updated_at=? WHERE sound_id=? AND state='pending'").bind(at,row.sound_id).run();
        continue;
      }
      await eraseShutterSound(env,row);
    }else{
      await eraseShutterSound(env,row);
    }
  }
  await env.DB.batch([
    env.DB.prepare('DELETE FROM pb_web WHERE created_at<=?').bind(at-30*DAY),
    env.DB.prepare('DELETE FROM usage_events WHERE day<?').bind(new Date((at-35*DAY)*1000).toISOString().slice(0,10)),
    env.DB.prepare('DELETE FROM installation_days WHERE day<?').bind(new Date((at-35*DAY)*1000).toISOString().slice(0,10)),
    env.DB.prepare('DELETE FROM installations WHERE expires_at<=?').bind(at),
    env.DB.prepare('DELETE FROM admin_audit WHERE at<?').bind(at-90*DAY),
    env.DB.prepare('DELETE FROM daily_metrics WHERE day<?').bind(new Date((at-730*DAY)*1000).toISOString().slice(0,10)),
    env.DB.prepare('DELETE FROM budgets WHERE day<?').bind(new Date((at-35*DAY)*1000).toISOString().slice(0,10)),
    env.DB.prepare('DELETE FROM shutter_sound_budgets WHERE day<?').bind(new Date((at-35*DAY)*1000).toISOString().slice(0,10)),
    env.DB.prepare('DELETE FROM shutter_sound_installs WHERE day<?').bind(new Date((at-35*DAY)*1000).toISOString().slice(0,10)),
    env.DB.prepare('DELETE FROM look_installs WHERE day<?').bind(new Date((at-35*DAY)*1000).toISOString().slice(0,10))
  ]);
  return {checked:records.results.length+sounds.results.length};
}
