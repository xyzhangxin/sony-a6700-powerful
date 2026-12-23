// Shared by the public site and the paired console. Never pass camera request headers or raw exceptions.
(() => {
  const key = 'powerbox.web.usage.v1';
  const service = 'https://pb.susukele.com/v1/web/';
  const paired = window.__POWERBOX_SHELL__;
  if (paired?.guest || paired?.trialMarket || window.pbReports) return;
  const production = location.origin === 'https://pb.susukele.com' ||
    (location.port === '6700' && paired?.getBootstrap?.()?.remote_ui_base?.replace(/\/$/,'') === 'https://pb.susukele.com');
  if (!production) return;
  const fields = {block_access_ok:1,failed_sector:4096,flash_sectors_checked:4096,
    flash_sectors_written:4096,rollback_verified:1,rollback_attempted:1};
  const codes = ['ok','network','denied','not_found','readback','-5','-13','-16','-19','-22','-28','-34','-35','-74','-95','-116','-125'];
  const labels = (zh,en) => (paired?.getLang?.()==='en'||document.documentElement.lang==='en') ? en : zh;
  let recent, disabled=false;
  function enabled() {
    try { return !disabled && localStorage.getItem(key)!=='off'; } catch { return false; }
  }
  function receipt() {
    const b=crypto.getRandomValues(new Uint8Array(16));
    b[6]=(b[6]&15)|64; b[8]=(b[8]&63)|128;
    return Array.from(b,(v,i)=>([4,6,8,10].includes(i)?'-':'')+v.toString(16).padStart(2,'0')).join('');
  }
  async function post(route,row) {
    const abort=new AbortController(), timeout=setTimeout(()=>abort.abort(),6000);
    try {
      const res=await fetch(service+route,{method:'POST',credentials:'omit',referrerPolicy:'no-referrer',
        redirect:'error',cache:'no-store',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(row),signal:abort.signal});
      if(!res.ok || (await res.json()).receipt!==row.receipt)throw Error();
    } finally {clearTimeout(timeout);}
  }
  function record(action,raw,phase,info,plugin) {
    try {
      if(!['connect','discovery','install','guide','look_write'].includes(action))return;
      // The first onBeforeRender runs before the shell saves its status.
      const version=action==='connect' ? info?.core_version : paired?.getStatus?.()?.core_version;
      const core=/^1\.(0\.([0-9]|1[0-9]|2[0-4])|1\.[0-2])$/.test(version)?version:'unknown';
      const code=codes.includes(String(raw))?String(raw):'other';
      const event={schema_version:1,web:'1.1.2',core,action,result:code==='ok'?'ok':'error',code};
      if(code!=='ok') {
        const detail={phase};
        if(/^com\.powerbox\.(ftp|exposure|shutter_off|native_english|fl23|looks|custom_sound|cine_ei|look_names_zh|core)$/.test(plugin)){
          detail.plugin=plugin==='com.powerbox.looks'?'custom_lut':plugin.slice(13);
        }
        for(const [k,max] of Object.entries(fields)){
          const v=info?.[k]; if(Number.isSafeInteger(v)&&v>=0&&v<=max)detail[k]=v;
        }
        recent={...event,detail,receipt:receipt(),consent_version:'web-feedback-v1'};
      }
      if(enabled())void post('events',{...event,receipt:receipt(),consent_version:'web-usage-v1'}).catch(()=>{});
    } catch { /* Never affect a camera operation. */ }
  }
  function controls(parent) {
    const panel=document.createElement('details');
    panel.className='pb-web-privacy';
    function add(tag,text,host=panel){
      const el=document.createElement(tag);el.textContent=text;host.append(el);return el;
    }
    const summary=add('summary','');
    const label=add('label','');
    const toggle=document.createElement('input');toggle.type='checkbox';label.append(toggle);
    const caption=add('span','',label);
    const explanation=add('p','');
    const preview=add('button','');preview.type='button';
    const body=add('div','');
    function refresh(){
      summary.textContent=labels('统计与故障反馈','Usage and feedback');
      caption.textContent=labels(' 开启匿名统计',' Anonymous usage reports');
      toggle.checked=enabled();
      explanation.textContent=labels('仅记录版本、发现相机、连接、安装、外观写入和引导使用的结果及错误码。设置只对当前网站或相机地址生效。故障详情需另行确认，保留 30 天。','Reports include versions, action results and error codes. Preferences apply to this site or camera address. Details require confirmation and expire after 30 days.');
      preview.textContent=labels('预览最近一次故障','Preview last failure');
    }
    panel.ontoggle=refresh;
    toggle.onchange=()=>{
      disabled=!toggle.checked;
      try {localStorage.setItem(key,disabled?'off':'on');} catch {disabled=true;}
      refresh();
    };
    preview.onclick=()=>{
      body.replaceChildren();
      const snapshot=recent;
      if(!snapshot){body.textContent=labels('此页面没有可提交的故障。','No failure on this page.');return;}
      const pre=add('pre',JSON.stringify(snapshot,null,2),body);
      pre.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere;user-select:text';
      const send=add('button',labels('确认提交以上内容','Submit shown details'),body);
      send.type='button';
      const result=add('p','',body);result.role='status';
      send.onclick=async()=>{
        if(send.disabled)return;
        send.disabled=true;
        try {
          await post('feedback',snapshot);
          result.textContent=labels('反馈编号 ','Receipt ')+snapshot.receipt;
          if(recent===snapshot)recent=null;
        } catch {result.textContent=labels('未确认收到。可复制上方内容，或稍后重试。','No receipt. Copy the details or retry later.');send.disabled=false;}
      };
    };
    refresh();parent.prepend(panel);
    return panel;
  }
  window.pbReports={enabled,record,controls};
  if(!paired){
    const footer=document.querySelector('footer');
    if(footer)controls(footer);
    document.addEventListener('toggle',e=>{
      if(e.target.open&&e.target.matches('details:not(.pb-web-privacy):not(#plugin-kit details)'))record('guide','ok');
    },true);
    document.querySelector('a[href="#guide"]')?.addEventListener('click',()=>record('guide','ok'));
  }
})();
