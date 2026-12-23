import type {webSummary} from '../telemetry/web';

const escape=(value:unknown)=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const names:Record<string,string>={discovery:'发现相机',connect:'连接相机',install:'安装',look_write:'外观写入',guide:'查看引导'};
export function webDashboard(data:Awaited<ReturnType<typeof webSummary>>) {
  const groups=new Map<string,{web:string;core:string;action:string;ok:number;error:number;codes:string[]}>();
  for(const row of data.counts){
    const web=String(row.web), core=String(row.core), action=String(row.action);
    const key=[web,core,action].join('/');
    const item=groups.get(key)??{web,core,action,ok:0,error:0,codes:[] as string[]};
    if(row.result==='ok')item.ok+=Number(row.total);
    else {item.error+=Number(row.total);item.codes.push(escape(row.code)+' × '+Number(row.total));}
    groups.set(key,item);
  }
  const rows=[...groups.values()].map(v=>`<tr><td>${escape(v.web)}</td><td>${escape(v.core)}</td><td>${escape(names[v.action]||v.action)}</td><td>${v.ok}</td><td>${v.error}</td><td>${v.codes.join(' · ')||'—'}</td></tr>`).join('');
  const reports=data.feedback.map(v=>`<li><strong>${escape(v.receipt)}</strong> · ${escape(v.core)} · ${escape(names[String(v.action)]||v.action)} · ${escape(v.code)}<pre>${escape(JSON.stringify(v.detail))}</pre></li>`).join('');
  return new Response(`<!doctype html><html lang="zh-CN"><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>PowerBox 网页统计</title>
    <style>body{max-width:980px;margin:auto;font:15px/1.6 system-ui;padding:5vw;color:#202733;background:#f6f7fa}h1{letter-spacing:-1px;margin:0}p{color:#525d70}div{overflow:auto}table{width:100%;border-collapse:collapse;white-space:nowrap}th,td,li{background:white;padding:12px;text-align:left;border-bottom:1px solid #dde3e8}th{background:#252931;color:white}td:nth-child(5){color:#ad3500}ul{padding:0;list-style:none}li{overflow-wrap:anywhere}pre{white-space:pre-wrap}</style>
    <h1>PowerBox 网页统计</h1><p>最近 ${data.days} 个 UTC 日 · 按操作计数 · 不统计人数 · 手动反馈单独列出</p>
    <div><table><thead><tr><th>网页</th><th>核心</th><th>操作</th><th>成功</th><th>失败</th><th>错误码与次数</th></tr></thead><tbody>${rows||'<tr><td colspan="6">暂无统计</td></tr>'}</tbody></table></div>
    <h2>最近反馈</h2><ul>${reports||'<li>暂无反馈</li>'}</ul></html>`,{headers:{
      'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
      'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",'Referrer-Policy':'no-referrer'}});
}
