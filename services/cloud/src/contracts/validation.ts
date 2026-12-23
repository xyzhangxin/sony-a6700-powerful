import schemas from './api.schema.json';
import {fail} from './http';
import type {Obj} from '../types';
export const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
export const SHA256_HEX=/^[0-9a-f]{64}$/;
export function object(value:unknown,required:string[],optional:string[]=[]): Obj {
  if(!value || typeof value!=='object' || Array.isArray(value))fail(400,'invalid_schema');
  const row=value as Obj; const allowed=new Set([...required,...optional]);
  if(required.some(k=>!Object.hasOwn(row,k)) || Object.keys(row).some(k=>!allowed.has(k)))fail(400,'invalid_schema');
  return row;
}
export function text(value:unknown,max:number,pattern?:RegExp): string {
  if(typeof value!=='string' || !value.length || value.length>max || (pattern && !pattern.test(value)))fail(400,'invalid_schema');
  return value;
}
export function choice(value:unknown,allowed:string[]): string {const s=text(value,100);if(!allowed.includes(s))fail(400,'invalid_schema');return s;}
export function integer(value:unknown,max:number): number {
  if(typeof value!=='number' || !Number.isSafeInteger(value) || value<0 || value>max)fail(400,'invalid_schema');return value;
}
export function list(value:unknown,max:number):unknown[]{if(!Array.isArray(value) || value.length>max)fail(400,'invalid_schema');return value;}
interface Schema {
  $ref?:string;type?:string;const?:unknown;enum?:unknown[];pattern?:string;
  minLength?:number;maxLength?:number;minimum?:number;maximum?:number;
  required?:string[];properties?:Record<string,Schema>;additionalProperties?:boolean;
  maxItems?:number;items?:Schema;
}
export const apiSchema=schemas;
const definitions=schemas.$defs as unknown as Record<string,Schema>;
function validate(value:unknown,schema:Schema):void {
  if(schema.$ref){const name=schema.$ref.replace('#/$defs/','');const target=definitions[name];if(!target)fail(503,'contract_unavailable');return validate(value,target);}
  if(Object.hasOwn(schema,'const') && value!==schema.const)fail(400,'invalid_schema');
  if(schema.enum && !schema.enum.includes(value))fail(400,'invalid_schema');
  if(schema.type==='string'){
    if(typeof value!=='string' || value.length>(schema.maxLength ?? 4096) || value.length<(schema.minLength ?? 1))fail(400,'invalid_schema');
    if(schema.pattern && !new RegExp(schema.pattern).test(value))fail(400,'invalid_schema');
  }else if(schema.type==='boolean'){
    if(typeof value!=='boolean')fail(400,'invalid_schema');
  }else if(schema.type==='integer'){
    const n=integer(value,schema.maximum ?? Number.MAX_SAFE_INTEGER);if(n<(schema.minimum ?? 0))fail(400,'invalid_schema');
  }else if(schema.type==='object'){
    const props=schema.properties ?? {};const required=schema.required ?? [];
    const row=object(value,required,Object.keys(props).filter(k=>!required.includes(k)));
    for(const [k,v] of Object.entries(row))validate(v,props[k]);
  }else if(schema.type==='array'){
    for(const item of list(value,schema.maxItems ?? 2000))validate(item,schema.items!);
  }
}
const USAGE_NOTICES = ['usage-v1','usage-default-on-v1'];
function document(value:unknown,name:string,consent?:readonly string[]):Obj {
  if(value && typeof value==='object' && !Array.isArray(value)){
    const row=value as Obj;if(row.schema_version!==1)fail(400,'unsupported_schema');
    if(consent && !consent.includes(String(row.consent_version)))fail(400,'consent_required');
  }
  validate(value,definitions[name]);return value as Obj;
}
export function webSubmission(value:unknown,feedback:boolean):Obj {
  return feedback ? document(value,'WebFeedback',['web-feedback-v1']) : document(value,'WebEvent',['web-usage-v1']);
}
export function installation(value:unknown,removing=false):Obj {return document(value,removing?'DeleteInstallation':'Installation',removing?undefined:USAGE_NOTICES);}
export function feedback(value:unknown):Obj {return document(value,'Feedback',['feedback-v1']);}
// Scan structure before JSON.parse: reject duplicate keys, excessive depth and
// malformed tokens rather than letting different clients interpret them differently.
export function parseStrictJSON(raw:string):unknown {
  let i=0;const ws=()=>{while(/\s/.test(raw[i] || '') && i<raw.length)i++;};
  function string():string {
    const begin=i++;while(i<raw.length){const c=raw[i++];if(c==='\\'){i++;continue;}if(c==='"')return JSON.parse(raw.slice(begin,i));}
    return fail(400,'invalid_json');
  }
  function scan(depth:number):void {
    if(depth>12)fail(400,'json_too_deep');ws();const c=raw[i];
    if(c==='"'){string();return;}
    if(c==='{' || c==='['){i++;ws();const end=c==='{'?'}':']';const keys=new Set<string>();
      if(raw[i]===end){i++;return;}
      while(i<raw.length){if(c==='{'){if(raw[i]!=='"')fail(400,'invalid_json');const key=string();
        if(keys.has(key))fail(400,'duplicate_key');keys.add(key);ws();if(raw[i++]!==':')fail(400,'invalid_json');}
        scan(depth+1);ws();if(raw[i]===end){i++;return;}if(raw[i++]!==',')fail(400,'invalid_json');ws();
      }fail(400,'invalid_json');
    }
    const start=i;while(i<raw.length && !/[\s,\]}]/.test(raw[i]))i++;if(start===i)fail(400,'invalid_json');
    JSON.parse(raw.slice(start,i));
  }
  try {scan(0);ws();if(i!==raw.length)fail(400,'invalid_json');return JSON.parse(raw);}
  catch(e){if(e instanceof Error && e.name==='SyntaxError')fail(400,'invalid_json');throw e;}
}

export function usageEvent(value:unknown):Obj {return document(value,'UsageEvent',USAGE_NOTICES);}
export function shutterSoundUpload(value:unknown):Obj {return document(value,'ShutterSoundUpload',['shutter-sound-share-v1']);}
export function shutterSoundFavorite(value:unknown):Obj {return document(value,'ShutterSoundFavorite');}
export function shutterSoundInstall(value:unknown):Obj {return document(value,'ShutterSoundInstall');}
export function lookFavorite(value:unknown):Obj {return document(value,'LookFavorite');}
export function lookInstall(value:unknown):Obj {return document(value,'LookInstall');}
