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

/* PowerBox Online Extension — Zero-Duplication Plug-in for Shared Camera Shell
 *
 * Reuses the shell's Top Rail, Auth Gate, KPI Strip, Tab Bar, 01 相机管理 Home,
 * System Settings, Toast, Confirm Dialog, Theme & I18N.
 * Provides ONLY online-exclusive views:
 *   - 02 功能市场 (Feature Market + pure-JS SHA-256 verification)
 *   - 03 快门声市场 (Shutter Sound Market modeled after Powerful6700)
 *   - 日志与开发 (Structured Boot Logs + Developer RAM Sandbox)
 */
const shell = window.__POWERBOX_SHELL__;
if (!shell) throw new Error('PowerBox bootstrap shell missing');

/* ---- Pure-JS SHA-256 (works on plain HTTP LAN where crypto.subtle is unavailable) ---- */
const SHA_K = new Uint32Array([
  0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
  0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
  0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
  0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
  0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
  0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
  0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
  0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2,
]);
const SHA_W = new Uint32Array(64);
function sha256Hex(u8) {
  const len = u8.length, bitLen = len * 8;
  const padLen = ((len + 9 + 63) & ~63), buf = new Uint8Array(padLen);
  buf.set(u8); buf[len] = 0x80;
  const dv = new DataView(buf.buffer);
  dv.setUint32(padLen - 8, Math.floor(bitLen / 0x100000000), false);
  dv.setUint32(padLen - 4, bitLen >>> 0, false);
  let h0 = 0x6a09e667, h1 = 0xbb67ae85, h2 = 0x3c6ef372, h3 = 0xa54ff53a;
  let h4 = 0x510e527f, h5 = 0x9b05688c, h6 = 0x1f83d9ab, h7 = 0x5be0cd19;
  const w = SHA_W;
  for (let o = 0; o < padLen; o += 64) {
    for (let i = 0; i < 16; i++) w[i] = dv.getUint32(o + i * 4, false);
    for (let i = 16; i < 64; i++) {
      const s0 = ((w[i - 15] >>> 7) | (w[i - 15] << 25)) ^ ((w[i - 15] >>> 18) | (w[i - 15] << 14)) ^ (w[i - 15] >>> 3);
      const s1 = ((w[i - 2] >>> 17) | (w[i - 2] << 15)) ^ ((w[i - 2] >>> 19) | (w[i - 2] << 13)) ^ (w[i - 2] >>> 10);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
    }
    let a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
    for (let i = 0; i < 64; i++) {
      const S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
      const ch = (e & f) ^ (~e & g);
      const t1 = (h + S1 + ch + SHA_K[i] + w[i]) >>> 0;
      const S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const t2 = (S0 + maj) >>> 0;
      h = g; g = f; f = e; e = (d + t1) >>> 0; d = c; c = b; b = a; a = (t1 + t2) >>> 0;
    }
    h0 = (h0 + a) >>> 0; h1 = (h1 + b) >>> 0; h2 = (h2 + c) >>> 0; h3 = (h3 + d) >>> 0;
    h4 = (h4 + e) >>> 0; h5 = (h5 + f) >>> 0; h6 = (h6 + g) >>> 0; h7 = (h7 + h) >>> 0;
  }
  return [h0, h1, h2, h3, h4, h5, h6, h7].map((v) => v.toString(16).padStart(8, '0')).join('');
}

/* ---- Compact DOM Helper ---- */
function append(target, ...children) {
  target.append(...children.flat().filter(ch => ch !== undefined && ch !== null && ch !== false));
}
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k in el && k !== 'list' && k !== 'role' && !k.startsWith('aria-') && !k.startsWith('data-')) el[k] = v;
    else el.setAttribute(k, String(v));
  }
  for (const ch of children.flat()) {
    if (ch === undefined || ch === null || ch === false) continue;
    el.append(typeof ch === 'string' || typeof ch === 'number' ? document.createTextNode(String(ch)) : ch);
  }
  return el;
}

/* ---- WAV Synth & Browser Audio Decoder (24kHz / 16-bit / Mono) ---- */
function encodePcmToWav(pcm, sr = 24000) {
  const buf = new ArrayBuffer(44 + pcm.byteLength), dv = new DataView(buf);
  const ws = (o, s) => { for (let i = 0; i < s.length; i++) dv.setUint8(o + i, s.charCodeAt(i)); };
  ws(0, 'RIFF'); dv.setUint32(4, 36 + pcm.byteLength, true); ws(8, 'WAVE');
  ws(12, 'fmt '); dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true);
  dv.setUint32(24, sr, true); dv.setUint32(28, sr * 2, true); dv.setUint16(32, 2, true); dv.setUint16(34, 16, true);
  ws(36, 'data'); dv.setUint32(40, pcm.byteLength, true);
  new Int16Array(buf, 44).set(pcm);
  return new Uint8Array(buf);
}

function synthSound(profile, durationMs, name) {
  const sr = 24000, durMs = Math.max(40, Math.min(2000, Number(durationMs || 140)));
  const frames = Math.floor(sr * durMs / 1000), pcm = new Int16Array(frames);
  for (let i = 0; i < frames; i++) {
    const t = i / sr, noise = ((Math.sin(i * 12.9898) * 43758.5453) % 1);
    let s = 0;
    if (profile === 'a1') s = Math.exp(-t * 95) * (0.65 * Math.sin(2 * Math.PI * 3100 * t) + 0.35 * Math.sin(2 * Math.PI * 1550 * t));
    else if (profile === 'rangefinder') s = Math.exp(-t * 82) * (0.55 * Math.sin(2 * Math.PI * 2250 * t) + 0.3 * Math.sin(2 * Math.PI * 760 * t) + 0.15 * noise);
    else if (profile === 'slr') {
      const e1 = Math.exp(-t * 58), e2 = t > 0.045 ? Math.exp(-(t - 0.045) * 65) : 0;
      s = e1 * (0.55 * Math.sin(2 * Math.PI * 1180 * t) + 0.45 * noise) + e2 * (0.45 * Math.sin(2 * Math.PI * 1620 * (t - 0.045)) + 0.3 * noise);
    } else if (profile === 'leaf') s = Math.exp(-t * 115) * (0.6 * Math.sin(2 * Math.PI * 2850 * t) + 0.4 * noise);
    else if (profile === 'whisper') s = Math.exp(-t * 110) * 0.45 * Math.sin(2 * Math.PI * 2600 * t);
    else if (profile === 'coin') {
      const f = t < 0.075 ? 987.77 : 1318.51;
      s = (t < 0.075 ? Math.exp(-t * 12) : Math.exp(-(t - 0.075) * 14)) * 0.72 * Math.sin(2 * Math.PI * f * t);
    } else if (profile === 'wind') {
      const shutter = Math.exp(-t * 75) * (0.6 * Math.sin(2 * Math.PI * 1400 * t) + 0.4 * noise);
      const motor = t > 0.08 ? Math.min(1, (t - 0.08) * 18) * Math.exp(-(t - 0.08) * 3.8) * (0.28 * Math.sin(2 * Math.PI * (240 + 90 * Math.sin(2 * Math.PI * 18 * t)) * t) + 0.14 * noise) : 0;
      s = shutter + motor;
    } else if (profile === 'duck') {
      const freq = 520 + 260 * Math.exp(-t * 18);
      s = Math.exp(-t * 13) * (0.6 * Math.sin(2 * Math.PI * freq * t) + 0.3 * Math.sin(2 * Math.PI * freq * 2.1 * t));
    } else if (profile === 'slap') s = Math.exp(-t * 48) * (0.55 * Math.sin(2 * Math.PI * 420 * t) + 0.45 * noise);
    else s = Math.exp(-t * 34) * 0.7 * Math.sin(2 * Math.PI * 1760 * t);
    pcm[i] = Math.max(-32767, Math.min(32767, Math.round(s * 26000)));
  }
  return { name: name || (profile + '.wav'), bytes: encodePcmToWav(pcm, sr), pcm, sr, durMs };
}

async function decodeAudioSource(file) {
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) throw new Error('当前浏览器不支持音频解码');
  if (file.size > 100 * 1024 * 1024) throw new Error('请选择 100 MB 以内的音频');
  const ctx = new AC();
  try {
    const buffer = await ctx.decodeAudioData(await file.arrayBuffer());
    if (buffer.duration < 0.01) throw new Error('音频不足 10 毫秒');
    return { buffer, name: file.name.replace(/\.[^.]+$/, '') };
  } finally { ctx.close().catch(() => {}); }
}
async function renderAudioClip(source, start, end) {
  const sr = 24000, frames = Math.round((end - start) * sr);
  if (!Number.isFinite(start) || start < 0 || end > source.buffer.duration + 0.00001 || frames < 240 || frames > 48000) {
    throw new Error('请选择 10 毫秒至 2 秒的片段');
  }
  const off = new OfflineAudioContext(1, frames, sr);
  const node = off.createBufferSource(); node.buffer = source.buffer; node.connect(off.destination);
  node.start(0, start, end - start);
  const samples = (await off.startRendering()).getChannelData(0), pcm = new Int16Array(samples.length);
  let peak = 0;
  for (let i = 0; i < samples.length; i++) {
    pcm[i] = Math.max(-32768, Math.min(32767, Math.round(samples[i] * 32767)));
    peak = Math.max(peak, Math.abs(pcm[i]));
  }
  if (!peak) throw new Error('所选片段没有声音，请调整选区');
  return { name: source.name, bytes: encodePcmToWav(pcm, sr), pcm, sr, durMs: Math.round(frames / 24) };
}

/* ---- Online-Only Text Dictionary ---- */
const M = {
  zh: {
    secAcc: '待人工实机验收', accClear: '全部已确认',
    secFeat: '功能市场 · ILCE-6700 固件 2.00', refresh: '刷新目录', searchFeatPh: '搜索功能名称、描述或包名…',
    featCats: [['all', '全部'], ['installed', '已安装'], ['upgradable', '可升级'], ['favorites', '收藏']],
    sorts: [['popular', '下载最多'], ['favorites', '收藏最多'], ['recent', '最新发布']],
    btnUpgrade: '升级', btnDetail: '详情', btnInstall: '安装',
    secSounds: '快门声市场', searchSndPh: '搜索声音名称、作者或标签…',
    sndCats: [['all', '全部声音'], ['community', '社区分享'], ['favorites', '收藏'], ['mine', '我的音频']],
    sndImport: '导入音频', sndShare: '上传分享', sndWrite: '写入槽位',
    sndReady: '自定义快门声已安装', sndNeedMod: '尚未安装「自定义快门声」模块，暂不可写入槽位',
    sndGoUnlock: '去功能市场安装 →',
    prevPage: '← 上一页', nextPage: '下一页 →', perPage: '每页',
    rangeText: (a, b, n) => `第 ${a}–${b} 项，共 ${n} 项`,
    secLogs: '结构化开机与运行日志', secDevLab: '开发者实验室（无线 RAM 沙盒）',
    close: '关闭', cancel: '取消',
  },
  en: {
    secAcc: 'Pending Manual Acceptance', accClear: 'Dismiss All',
    secFeat: 'Feature Market · ILCE-6700 FW 2.00', refresh: 'Refresh', searchFeatPh: 'Search feature title, description, or ID…',
    featCats: [['all', 'All'], ['installed', 'Installed'], ['upgradable', 'Updatable'], ['favorites', 'Favorites']],
    sorts: [['popular', 'Most Installed'], ['favorites', 'Most Favorited'], ['recent', 'Newest']],
    btnUpgrade: 'Upgrade', btnDetail: 'Details', btnInstall: 'Install',
    secSounds: 'Shutter Sound Market', searchSndPh: 'Search sound title, author, or tags…',
    sndCats: [['all', 'All Sounds'], ['community', 'Community'], ['favorites', 'Favorites'], ['mine', 'My Audio']],
    sndImport: 'Import Audio', sndShare: 'Share Sound', sndWrite: 'Write Slot',
    sndReady: 'Custom Shutter Sound Installed', sndNeedMod: 'Install "Custom Shutter Sound" in Feature Market to write slots',
    sndGoUnlock: 'Install in Features →',
    prevPage: '← Prev', nextPage: 'Next →', perPage: 'Per page',
    rangeText: (a, b, n) => `${a}–${b} of ${n}`,
    secLogs: 'Structured Boot & Runtime Logs', secDevLab: 'Developer Lab (Wireless RAM Sandbox)',
    close: 'Close', cancel: 'Cancel',
  },
};

function loadSet(key) { try { return new Set(JSON.parse(localStorage.getItem(key) || '[]')); } catch (_) { return new Set(); } }

/* Shared styled dropdown: no platform-native popup or edge-aligned native arrow. */
let closeActiveSelect = null;
function selectMenu({ id, label, value, options, onChange }) {
  const selected = options.find(option => String(option[0]) === String(value));
  const trigger = h('button', { type: 'button', class: 'sel pb-select-trigger', id, value: String(value),
    'aria-label': label, 'aria-haspopup': 'listbox', 'aria-expanded': 'false', 'aria-controls': id + '-options' },
    h('span', { class: 'pb-select-label' }, selected?.[1] ?? String(value)),
    h('span', { class: 'pb-select-arrow', 'aria-hidden': 'true' }, h('span', { class: 'pb-select-chevron' })));
  trigger.addEventListener('change', () => onChange(trigger.value));
  const open = (last = false) => {
    if (trigger.disabled) return;
    closeActiveSelect?.(false);
    const menu = h('div', { class: 'pb-select-menu', id: id + '-options', role: 'listbox', 'aria-label': label, popover: 'manual' });
    const current = Math.max(0, options.findIndex(option => String(option[0]) === trigger.value));
    let index = last ? options.length - 1 : current;
    const close = (restore = false) => {
      if (menu.hidePopover && menu.matches(':popover-open')) menu.hidePopover();
      menu.remove(); trigger.setAttribute('aria-expanded', 'false');
      document.removeEventListener('pointerdown', outside, true);
      window.removeEventListener('resize', onResize);
      document.removeEventListener('scroll', onScroll, true);
      if (closeActiveSelect === close) closeActiveSelect = null;
      if (restore && trigger.isConnected) trigger.focus({ preventScroll: true });
    };
    const choose = next => {
      trigger.value = String(options[next][0]); close(false);
      onChange(trigger.value);
      document.getElementById(id)?.focus({ preventScroll: true });
    };
    const buttons = options.map(([optionValue, text], next) => h('button', { type: 'button', class: 'pb-select-option', role: 'option', tabIndex: -1,
      'aria-selected': String(String(optionValue) === trigger.value),
      onClick: () => choose(next) }, h('span', {}, text), h('span', { 'aria-hidden': 'true' }, String(optionValue) === trigger.value ? '✓' : '')));
    menu.append(...buttons);
    const focus = next => { index = (next + buttons.length) % buttons.length; buttons[index].focus({ preventScroll: true }); buttons[index].scrollIntoView({ block: 'nearest' }); };
    menu.addEventListener('keydown', event => {
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') { event.preventDefault(); focus(index + (event.key === 'ArrowDown' ? 1 : -1)); }
      else if (event.key === 'Home' || event.key === 'End') { event.preventDefault(); focus(event.key === 'Home' ? 0 : buttons.length - 1); }
      else if (event.key === 'Escape') { event.preventDefault(); close(true); }
      else if (event.key === 'Tab') close(true);
      else if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); choose(index); }
    });
    const outside = event => { if (!menu.contains(event.target) && !trigger.contains(event.target)) close(false); };
    const onResize = () => close(false);
    const onScroll = event => { if (!menu.contains(event.target)) close(false); };
    document.body.append(menu);
    if (menu.showPopover) menu.showPopover();
    const rect = trigger.getBoundingClientRect(), width = Math.min(innerWidth - 24, Math.max(144, rect.width));
    const below = innerHeight - rect.bottom - 12, above = rect.top - 12;
    menu.style.width = width + 'px';
    menu.style.maxHeight = Math.min(280, Math.max(below, above)) + 'px';
    menu.style.left = Math.max(12, Math.min(rect.left, innerWidth - width - 12)) + 'px';
    const height = menu.getBoundingClientRect().height;
    menu.style.top = (below >= height || below >= above ? rect.bottom + 4 : rect.top - height - 4) + 'px';
    trigger.setAttribute('aria-expanded', 'true'); closeActiveSelect = close;
    document.addEventListener('pointerdown', outside, true);
    window.addEventListener('resize', onResize);
    document.addEventListener('scroll', onScroll, true);
    focus(index);
  };
  trigger.addEventListener('click', () => trigger.getAttribute('aria-expanded') === 'true' ? closeActiveSelect?.(true) : open());
  trigger.addEventListener('keydown', event => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') { event.preventDefault(); open(event.key === 'ArrowUp'); }
  });
  return trigger;
}

/* ---- Generic Reusable Paginator (2-col: 10/20/50, 3-col LUT: 9/18/36) ---- */
const PAGE_SIZES = [10, 20, 50];
function createPaginator(onChange, defaultSize = 10, sizes = PAGE_SIZES) {
  const p = { page: 1, size: defaultSize };
  const go = (nextPage) => {
    p.page = nextPage;
    onChange();
    const bar = document.querySelector('.pb-market-toolbar');
    if (bar && bar.getBoundingClientRect().top < 0) bar.scrollIntoView({ block: 'start' });
  };
  return {
    reset() { p.page = 1; },
    slice(list) {
      const total = list.length;
      const totalPages = Math.max(1, Math.ceil(total / p.size));
      p.page = Math.min(Math.max(1, p.page), totalPages);
      const start = (p.page - 1) * p.size;
      return { items: list.slice(start, start + p.size), page: p.page, totalPages, total, start: total ? start + 1 : 0, end: Math.min(total, start + p.size) };
    },
    renderBar(pg) {
      if (pg.total === 0) return '';
      const s = m(), pages = [];
      for (let i = 1; i <= pg.totalPages; i++) {
        if (i === 1 || i === pg.totalPages || Math.abs(i - pg.page) <= 1) pages.push(i);
        else if (pages[pages.length - 1] !== '…') pages.push('…');
      }
      const pageSuffix = pg.totalPages > 1
        ? (isEn() ? ` · Page ${pg.page}/${pg.totalPages}` : ` · 第 ${pg.page}/${pg.totalPages} 页`)
        : '';
      return h('div', { class: 'pb-pager' },
        h('div', { class: 'row' },
          h('span', { class: 'mut mono' }, s.rangeText(pg.start, pg.end, pg.total) + pageSuffix),
          h('label', { class: 'row mut', style: { gap: '5px' } },
            s.perPage,
            selectMenu({ id: 'pb-market-size', label: isEn() ? 'Items per page' : '每页条数', value: p.size,
              options: sizes.map(size => [String(size), String(size)]),
              onChange: value => { p.size = Number(value); p.page = 1; onChange(); } }),
          ),
        ),
        pg.totalPages > 1 && h('div', { class: 'pb-pg-btns', role: 'navigation', 'aria-label': '翻页导航' },
          h('button', { type: 'button', class: 'bt sm', disabled: pg.page <= 1, onClick: () => go(pg.page - 1) }, s.prevPage),
          ...pages.map((n) => n === '…'
            ? h('span', { class: 'pb-pg-gap mut mono', 'aria-hidden': 'true' }, '…')
            : h('button', { type: 'button', class: 'bt sm mono pb-pg-num', 'aria-label': (isEn() ? 'Page ' : '第 ') + n + (isEn() ? '' : ' 页'), 'aria-current': n === pg.page ? 'page' : null, onClick: () => go(n) }, String(n))),
          h('button', { type: 'button', class: pg.page < pg.totalPages ? 'bt sm pri' : 'bt sm', disabled: pg.page >= pg.totalPages, onClick: () => go(pg.page + 1) }, s.nextPage),
        ),
      );
    },
  };
}

const featPager = createPaginator(() => shell.rerender());
const soundPager = createPaginator(() => shell.rerender());

const st = {
  catalog: null,
  catalogRaw: '',
  catalogLoaded: false,
  soundCatalog: null,
  soundCatalogLoaded: false,
  soundCatalogError: false,
  lookCloudStats: null,
  lookCloudStatsLoaded: false,
  personalSounds: [],
  featFavs: loadSet('pb_feat_favs'),
  soundFavs: loadSet('pb_snd_favs'),
  featFilter: 'all',
  featSort: 'popular',
  search: '',
  soundCat: 'all',
  soundSort: 'popular',
  soundQuery: '',
  playingSoundId: null,
  selectedSlot: 1,
  logs: null,
  services: null,
  devLoadedGen: null,
  devLoadedMode: null,
  devDirty: false,
  booted: false,
  activeTab: 'manage',
  memResult: null,
  pendingAcceptance: [],
};

const NATIVE_FW_IDS = new Set([
  'com.powerbox.shutter_off',
  'com.powerbox.ftp',
  'com.powerbox.native_english',
  'com.powerbox.exposure',
]);
function isNativeFwApp(app) {
  if (!app) return false;
  return NATIVE_FW_IDS.has(app.app_id) || (st.catalog?.native_packages || []).some((p) => p.app_id === app.app_id);
}

const postJson = (path, data) => shell.api(path, {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
});
const isEn = () => shell.getLang() === 'en';
const disconnected = () => isEn() ? 'Camera not connected' : '相机未连接';
const m = () => M[isEn() ? 'en' : 'zh'];
const FEATURE_EN = {
  'com.powerbox.fl23': {
    name: 'FL2 / FL3 Creative Look',
    tagline: 'Adds FL2 and FL3 to Creative Look with optional Chinese look names.',
    compat: 'PB 1.0.13+ · Cold reboot to apply',
  },
  'com.powerbox.looks': {
    name: 'Custom LUT',
    tagline: 'Manage 10 LUT slots and fine-tune independently in Custom 1–6.',
    compat: 'PB 1.0.10 / 1.0.13+ · FL23 1.6.9 / 1.6.10',
  },
  'com.powerbox.look_names_zh': {
    name: 'Chinese Look Names',
    tagline: 'Shows full Chinese names for stock Creative Looks (ST–SE), FL23, and LUTs. Standalone.',
    compat: 'PB 1.0.13+ · Standalone · Hot toggle',
  },
  'com.powerbox.custom_sound': {
    name: 'Custom Shutter Sound',
    tagline: 'Import up to 10 custom 2s WAV shutter sounds from the browser or sound market.',
    compat: 'PB 1.0.13+ · Standalone',
  },
  'com.powerbox.cine_ei': {
    name: 'Cine EI / EI Quick',
    tagline: 'Enables Cine EI & EI Quick in Movie Log Shooting. Standalone, compatible with FL23.',
    compat: 'PB 1.0.10+ · 0 sectors · Standalone',
  },
  'com.powerbox.shutter_off': {
    name: 'Shutter When Power Off',
    tagline: 'Enables Anti-Dust Shutter When Power Off with Silent Mode linkage.',
    compat: 'PB 1.0.13+ · Firmware · Cold reboot required',
  },
  'com.powerbox.ftp': {
    name: 'FTP Transfer',
    tagline: 'Enables built-in camera FTP transfer, playback custom key, and transfer status.',
    compat: 'PB 1.0.13+ · Firmware · Cold reboot required',
  },
  'com.powerbox.native_english': {
    name: 'English Menu',
    tagline: 'Unlocks English in camera Setup → Area/Date → Language while keeping region identity.',
    compat: 'PB 1.0.13+ · Firmware · Cold reboot required',
  },
  'com.powerbox.exposure': {
    name: 'Flexible Exposure',
    tagline: 'Enables Flexible Exposure Mode in Movie Exposure Ctrl Type with in-place updates.',
    compat: 'PB 1.0.19+ · Firmware · Cold reboot required',
  },
};
const pkgName = (p) => isEn() ? (p.name_en || FEATURE_EN[p.app_id]?.name || p.name) : p.name;
const pkgTagline = (p) => isEn() ? (p.tagline_en || FEATURE_EN[p.app_id]?.tagline || p.tagline || '') : (p.tagline || '');
// Keep the original catalog intact when showing pre-1.1 wording.
const compatText = text => text.replace(/ · (需|安装后)重启$/, ' · $1冷重启');
const pkgCompat = (p) => isEn() ? (p.compatibility_en || FEATURE_EN[p.app_id]?.compat || shell.fmtBytes(p.bytes || 0)) : compatText(p.compatibility || shell.fmtBytes(p.bytes || 0));
const pkgAuthor = (p) => isEn() ? (p.author_en || (p.author === 'PowerBox 官方' ? 'PowerBox Official' : p.author || 'PowerBox Official')) : (p.author || 'PowerBox 官方');
const appDisplayName = (a) => isEn() ? (a.display_name_en || FEATURE_EN[a.app_id]?.name || a.display_name || a.app_id) : (a.display_name || a.app_id);
const sndTitle = (s) => (isEn() && s.title_en) ? s.title_en : s.title;
const sndSub = (s) => (isEn() && s.subtitle_en) ? s.subtitle_en : (s.subtitle || (s.tags || []).join(' · '));
const sndAuthor = (s) => (isEn() && s.author_en) ? s.author_en : (s.author || (s.personal ? (isEn() ? 'Local' : '仅本机') : ''));

function installedMap() {
  const mp = new Map();
  for (const a of (shell.getStatus()?.apps || [])) mp.set(a.app_id, a);
  return mp;
}

const CAT_CACHE_KEY = 'pb_cat_v1';
let catInflight = null, soundInflight = null, devInflight = null;
function catalogEndpoints() {
  const boot = shell.getBootstrap() || {};
  const base = (boot.remote_ui_base || '').replace(/\/+$/, '');
  return { base, featUrl: boot.catalog_url || (base ? base + '/catalog/a6700-2.00.json' : '') };
}
function hydrateCachedCatalog() {
  if (shell.guest || shell.trialMarket || st.catalog) return;
  const { featUrl } = catalogEndpoints();
  if (!featUrl || featUrl.startsWith('/catalog/')) return;
  try {
    const saved = JSON.parse(sessionStorage.getItem(CAT_CACHE_KEY) || 'null');
    if (saved?.url === featUrl && typeof saved.raw === 'string') {
      st.catalog = JSON.parse(saved.raw);
      st.catalogRaw = saved.raw;
    }
  } catch (_) {}
}
hydrateCachedCatalog();

async function loadFeatureCatalog(force = false) {
  if (shell.trialMarket) {
    st.catalog = await shell.trialMarket.loadCatalog();
    st.catalogLoaded = true;
    return true;
  }
  if (!force && catInflight) return catInflight;
  const { featUrl } = catalogEndpoints();
  if (!featUrl || featUrl.startsWith('/catalog/')) { st.catalogLoaded = true; return false; }
  const job = (async () => {
    try {
      const r = await fetch(featUrl, { cache: 'no-cache' });
      if (!r.ok) throw Error();
      const raw = await r.text();
      const changed = raw !== st.catalogRaw;
      if (changed || !st.catalog) {
        st.catalog = JSON.parse(raw);
        st.catalogRaw = raw;
        try { sessionStorage.setItem(CAT_CACHE_KEY, JSON.stringify({ url: featUrl, raw })); } catch (_) {}
      }
      st.catalogLoaded = true;
      return changed;
    } catch (_) {
      if (!st.catalog) st.catalogLoaded = true;
      if (shell.guest) throw Error(isEn() ? 'Market unavailable. Please refresh.' : '市场加载失败，请刷新重试。');
      return false;
    } finally {
      if (catInflight === job) catInflight = null;
    }
  })();
  catInflight = job;
  return job;
}

async function ensureSoundCatalog(force = false) {
  if (!force && st.soundCatalogLoaded) return;
  if (!force && soundInflight) return soundInflight;
  const job = (async () => {
    if (!st.catalog && !st.catalogLoaded) await loadFeatureCatalog();
    const { base } = catalogEndpoints();
    const soundApi = st.catalog?.shutter_sound_api;
    st.soundCatalogError = false;
    if (soundApi) {
      try { st.soundCatalog = await loadCommunitySounds(soundApi); }
      catch (_) { st.soundCatalog = null; st.soundCatalogError = true; }
    } else if (base) {
      try {
        const r = await fetch(base + '/catalog/shutter-sounds.json', { cache: 'no-cache' });
        if (r.ok) st.soundCatalog = await r.json();
      } catch (_) {}
    }
    st.soundCatalogLoaded = true;
  })().finally(() => { if (soundInflight === job) soundInflight = null; });
  soundInflight = job;
  return job;
}

let lookStatsInflight = null;
async function ensureLookCloudStats(force = false) {
  if (simulatedLooks()) return null;
  if (!force && st.lookCloudStatsLoaded) return st.lookCloudStats;
  if (!force && lookStatsInflight) return lookStatsInflight;
  const job = (async () => {
    if (!st.catalog && !st.catalogLoaded) await loadFeatureCatalog();
    const api = st.catalog?.shutter_sound_api;
    if (!api) return null;
    try {
      const origin = new URL(api);
      if (origin.protocol !== 'https:' || origin.username || origin.password || origin.pathname !== '/' || origin.search || origin.hash) return null;
      const r = await fetch(new URL('/v1/looks/stats', origin), { credentials: 'omit', redirect: 'error', cache: 'no-cache', signal: AbortSignal.timeout(10000) });
      if (!r.ok) return null;
      const body = await r.json();
      if (body && body.items && typeof body.items === 'object' && !Array.isArray(body.items)) {
        st.lookCloudStats = body.items;
        st.lookCloudStatsLoaded = true;
      }
    } catch (_) {}
    return st.lookCloudStats;
  })().finally(() => { if (lookStatsInflight === job) lookStatsInflight = null; });
  lookStatsInflight = job;
  return job;
}

async function loadCatalogs(force = true) {
  await loadFeatureCatalog(force);
  if (st.activeTab === 'sounds' || st.soundCatalogLoaded) await ensureSoundCatalog(force);
  if (st.activeTab === 'looks' || st.lookCloudStatsLoaded) await ensureLookCloudStats(force);
}

async function ensureDevData(cam, force = false) {
  if (shell.guest || shell.trialMarket || !cam) return;
  if (!force && !st.devDirty && st.logs && st.devLoadedGen === cam.boot_gen && st.devLoadedMode === cam.dev_mode) return;
  if (!force && devInflight) return devInflight;
  const job = (async () => {
    const [logs, services] = await Promise.all([
      shell.api('/api/logs').catch(() => st.logs),
      cam.dev_mode ? shell.api('/api/dev/services').catch(() => null) : Promise.resolve(null),
    ]);
    st.logs = logs;
    st.services = services;
    st.devLoadedGen = cam.boot_gen;
    st.devLoadedMode = cam.dev_mode;
    st.devDirty = false;
  })().finally(() => { if (devInflight === job) devInflight = null; });
  devInflight = job;
  return job;
}

async function loadCommunitySounds(api) {
  const source = new URL(api);
  if (source.protocol !== 'https:' || source.username || source.password ||
      source.pathname !== '/' || source.search || source.hash) throw new Error('Invalid sound market origin');
  const list = new URL('/v1/shutter-sounds?limit=100', source);
  const response = await fetch(list, { credentials: 'omit', redirect: 'error', cache: 'no-cache' });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const { items, total } = await response.json();
  if (!Array.isArray(items) || !Number.isSafeInteger(total)) throw new Error('Invalid sound catalog');
  const sounds = items.filter(item => item &&
    /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(item.sound_id) &&
    typeof item.title === 'string' && /^[\da-f]{64}$/.test(item.wav_sha256) &&
    Number.isInteger(item.bytes) && item.bytes >= 524 && item.bytes <= 96044 && item.bytes % 2 === 0 &&
    item.sample_rate === 24000 && item.channels === 1 && item.bit_depth === 16
  ).map(item => ({
    ...item, subtitle: item.description,
    tags: Array.isArray(item.tags) ? item.tags.filter(x => typeof x === 'string') : [],
    personal: false, is_official: false, community: true, _wav: null,
    url: new URL(`/v1/shutter-sounds/${item.sound_id}/audio`, source).href,
  }));
  return { sounds, hasMore: total > items.length };
}

/* ---- Audio Preview & HiDPI Waveform ---- */
let audioCtx = null, audioSrc = null;
function stopAudio() {
  if (audioSrc) { try { audioSrc.stop(); } catch (_) {} audioSrc = null; }
  if (audioCtx) { try { audioCtx.close(); } catch (_) {} audioCtx = null; }
  if (st.playingSoundId) { st.playingSoundId = null; shell.rerender(); }
}
function parseWav24kBytes(u8, name) {
  if (!u8 || u8.length < 46) return null;
  const dv = new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
  const sr = dv.getUint32(24, true);
  const frames = Math.floor((u8.byteLength - 44) / 2);
  const pcm = new Int16Array(frames);
  for (let i = 0; i < frames; i++) pcm[i] = dv.getInt16(44 + i * 2, true);
  return { name, bytes: u8, pcm, sr, durMs: Math.max(10, Math.round(frames * 1000 / sr)) };
}
function getSoundWav(snd) { return snd._wav || synthSound(snd.synth || 'a1', snd.duration_ms || 130, snd.title); }
async function ensureSoundWav(snd) {
  if (snd._wav) return snd._wav;
  if (snd.community) {
    const r = await fetch(snd.url, { credentials: 'omit', redirect: 'error' });
    if (!r.ok || r.headers.get('content-type')?.split(';')[0] !== 'audio/wav') throw new Error('Audio unavailable');
    const bytes = new Uint8Array(await r.arrayBuffer());
    if (bytes.length !== snd.bytes || sha256Hex(bytes) !== snd.wav_sha256) throw new Error('Audio checksum mismatch');
    const header = new DataView(bytes.buffer);
    if (header.getUint32(0) !== 0x52494646 || header.getUint32(4, true) !== bytes.length - 8 ||
        header.getUint32(8) !== 0x57415645 || header.getUint32(12) !== 0x666d7420 ||
        header.getUint32(16, true) !== 16 || header.getUint16(20, true) !== 1 ||
        header.getUint16(22, true) !== 1 || header.getUint32(24, true) !== 24000 ||
        header.getUint32(28, true) !== 48000 || header.getUint16(32, true) !== 2 ||
        header.getUint16(34, true) !== 16 || header.getUint32(36) !== 0x64617461 ||
        header.getUint32(40, true) !== bytes.length - 44) throw new Error('Invalid PCM WAV');
    snd._wav = parseWav24kBytes(bytes, snd.title);
    return snd._wav;
  }
  if (snd.url) {
    const base = (shell.getBootstrap()?.remote_ui_base || '').replace(/\/+$/, '');
    const u = snd.url.startsWith('http') ? snd.url : (base ? base + '/' + snd.url.replace(/^\/+/, '') : '');
    if (u) {
      try {
        const r = await fetch(u, { cache: 'no-store' });
        if (r.ok) {
          const parsed = parseWav24kBytes(new Uint8Array(await r.arrayBuffer()), snd.title);
          if (parsed) { snd._wav = parsed; return parsed; }
        }
      } catch (_) {}
    }
  }
  return getSoundWav(snd);
}
function playWav(wav, trackId = null) {
  stopAudio();
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) return shell.toast('当前浏览器不支持 Web Audio 试听', 'wn');
  const ctx = new AC(), buf = ctx.createBuffer(1, wav.pcm.length, wav.sr), ch = buf.getChannelData(0);
  for (let i = 0; i < wav.pcm.length; i++) ch[i] = wav.pcm[i] / 32768;
  const src = ctx.createBufferSource(); src.buffer = buf; src.connect(ctx.destination);
  audioCtx = ctx; audioSrc = src;
  if (trackId) {
    st.playingSoundId = trackId;
    src.onended = () => { if (st.playingSoundId === trackId) { st.playingSoundId = null; shell.rerender(); } };
    shell.rerender();
  }
  src.start();
}
function drawWave(canvas, pcm) {
  const ctx = canvas.getContext('2d'), dpr = window.devicePixelRatio || 1;
  const w = canvas.width = Math.max(300, Math.round((canvas.clientWidth || 520) * dpr));
  const ht = canvas.height = Math.max(74, Math.round((canvas.clientHeight || 74) * dpr)), mid = ht / 2;
  ctx.clearRect(0, 0, w, ht);
  ctx.strokeStyle = 'rgba(132, 137, 152, 0.35)'; ctx.lineWidth = Math.max(1, dpr);
  ctx.beginPath(); ctx.moveTo(0, mid); ctx.lineTo(w, mid); ctx.stroke();
  if (!pcm || !pcm.length) return;
  const stride = Math.max(2, Math.round(dpr * 3)), barW = Math.max(1, Math.round(dpr * 1.5));
  ctx.fillStyle = '#ff5500';
  for (let x = 0; x < w; x += stride) {
    const i0 = Math.floor((x / w) * pcm.length), i1 = Math.max(i0 + 1, Math.min(pcm.length, Math.floor(((x + stride) / w) * pcm.length)));
    let mn = 0, mx = 0;
    for (let j = i0; j < i1; j++) { const v = pcm[j] / 32768; if (v < mn) mn = v; if (v > mx) mx = v; }
    const yT = mid - Math.max(Math.abs(mx), 0.015) * mid * 0.9, yB = mid + Math.max(Math.abs(mn), 0.015) * mid * 0.9;
    ctx.fillRect(x, yT, barW, Math.max(dpr, yB - yT));
  }
}

/* ---- Shared Native Wireframe Modal ---- */
const modalDlg = h('dialog', { closedby: 'any', 'aria-labelledby': 'pb-modal-t' });
document.body.append(modalDlg);
if (!('closedBy' in HTMLDialogElement.prototype)) {
  const out = (e) => { const r = modalDlg.getBoundingClientRect(); return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom; };
  let down = false;
  modalDlg.addEventListener('pointerdown', (e) => { down = out(e); });
  modalDlg.addEventListener('pointerup', (e) => { if (down && out(e) && !modalDlg.querySelector('.dlg-ft button:disabled:first-child')) modalDlg.close(); });
}

/* Only this client understands the shared-CP admission checks. */
const LOOK_ID = 'com.powerbox.looks';
const RETIRED_EDITOR='com.powerbox.c1_nc_trial';
const lutRelease={version_code:30300,bytes:169858,sha256:'e73b5c7ec750c5e41d21904ce7407e8697a876fce43e3c5f7269dc93dc30488a'};
const isLutPart=p=>p.app_id===LOOK_ID || p.app_id===RETIRED_EDITOR;
const lutPatch={version_code:30301,bytes:170138,sha256:'b1bd4fbaf2b36ba8321c3947870a41b5dd2598534794ebb0eabfcfcee3ded5b5'};
const lutWake={version_code:30302,bytes:178474,sha256:'4d22d49b8ae7d398915ad04b4605725858671e1d36f6b9b7ae13f511fdd644cd'};
const lutCleanup={version_code:30303,bytes:179498,sha256:'c63a60edad1f42c1bf6f20d81c1e1c1fe554c54d2f42d70c17f20a9917a8d64e'};
const lutPins=[lutRelease,lutPatch,lutWake,lutCleanup];
const lutUpdates=lutPins.slice(1).map(pin=>pin.version_code);
const supportedLut=a=>lutPins.some(pin=>pin.version_code===a?.version_code);
const isLutRelease=p=>p?.app_id===LOOK_ID && lutPins.some(pin=>Object.keys(pin).every(k=>p[k]===pin[k]));
const supportedFl23=a=>[10609,10610].includes(a?.version_code);
const flCleanup=p=>p?.version_code===10610 && p.version==='1.6.10' && p.bytes===969954 &&
  p.sha256==='b628fa2f923f759f77cc78aa8a7fd137ef55791d6389ba8b424a8b95597d68d7';
// Optional Chinese usage/removal fallback copy for catalog entries that omit them.
// Package version, size, SHA-256, URL, and sector counts are read dynamically from catalog JSON
// (on-camera PB Core enforces Ed25519 maintainer signature + full pre-image sector SHA-256).
const nativeCopyFallback = new Map([
  ['com.powerbox.shutter_off', {
    usage:'在设置 → 设置选项 → 防尘功能中切换。关闭菜单并等待保存。正常关机闭帘与开机释放待现场验证。',
    removal:'卸载前请将关机时快门及静音模式下对应的联动细项都设为关。'}],
  ['com.powerbox.ftp', {
    usage:'在网络 → 传输/远程中设置。打开前请先核对目标服务器与自动传输选项，避免误发照片。上传、标记与筛选待验证。',
    removal:'卸载前请停止传输、断开连接、关闭 FTP，并解除拍照、视频及回放中的全部 FTP 按键绑定。'}],
  ['com.powerbox.native_english', {
    usage:'在设置 → 区域/日期 → 语言中可选择 English，保留原地区身份与语言设置。',
    removal:'卸载前请先在相机语言菜单切回简体中文并等待保存。'}],
  ['com.powerbox.exposure', {
    usage:'在视频拍摄模式中开放曝光控制类型（P/A/S/M 与灵活曝光）、10 个视频自定义键的 Av/Tv/ISO 自动/手动切换，并补全视频「主 > 主1」灵活曝光快门/光圈/ISO 半格显示（与 Cine EI 自动兼容）。升级至 PB 1.0.15 及以上可与 FTP、关机快门帘同时安装。',
    removal:'卸载前请停止录像、退出存储调用，解除视频自定义键的 Av/Tv/ISO 切换绑定，并将曝光控制类型切回 P/A/S/M 模式。'}]
]);

const SHA256_RE = /^[0-9a-f]{64}$/;
const PB_ART_RE = /^artifacts\/[\w.+-]+\.pb$/;

function parseCoreCode(ver, code) {
  if (Number.isInteger(code) && code >= 10000) return code;
  const m = /^(\d+)\.(\d+)\.(\d+)$/.exec(String(ver || '').replace(/-.*$/, ''));
  return m ? (+m[1]) * 10000 + (+m[2]) * 100 + (+m[3]) : 0;
}

function isSupportedCore(cam, minCode = 10013) {
  const c = parseCoreCode(cam?.core_version, cam?.core_version_code);
  return c >= minCode;
}

function nativePkgSet(feed = st.catalog) {
  return new Set(nativePackages(feed).map((p) => p.app_id));
}

function nativePackages(feed) {
  if (feed?.channel!=='compatibility' || feed.model!=='ILCE-6700' || feed.firmware!=='2.00' ||
      !Array.isArray(feed.native_packages)) return [];
  const seen = new Set();
  return feed.native_packages.filter((p) => {
    if (!p?.app_id || seen.has(p.app_id)) return false;
    if (!Number.isInteger(p.version_code) || p.version_code < 20000 || !p.version || !p.name) return false;
    if (p.publication_status!=='published' || p.signing_profile!=='legacy-test-key') return false;
    if (!Number.isSafeInteger(p.bytes) || p.bytes <= 0 || !SHA256_RE.test(p.sha256) || !PB_ART_RE.test(p.url)) return false;
    if (p.requires_base_mask!==224 || p.capabilities_mask!==40) return false;
    if (!Number.isInteger(p.flash_sectors) || p.flash_sectors <= 0 || p.flash_sectors > 256) return false;
    if (!Number.isInteger(p.changed_sectors) || p.changed_sectors <= 0 || p.changed_sectors > p.flash_sectors) return false;
    if (p.guard_sectors!==p.flash_sectors - p.changed_sectors) return false;
    if (p.flash_tx!==true || p.restart_required!==true || p.hot_stop!==false || p.default_auto!==false ||
        p.native_control!==true || !Array.isArray(p.dependencies) || p.dependencies.length) return false;
    seen.add(p.app_id);
    return true;
  });
}

function nativeInventory(cam, skip, expectedCaps=null, allowQuarantined=false) {
  const capsOk = expectedCaps===null
    ? (Number.isInteger(cam?.base_caps_mask) && cam.base_caps_mask>=224 && cam.base_caps_mask<=255 && (cam.base_caps_mask & 224)===224)
    : cam?.base_caps_mask===expectedCaps;
  if (cam?.ok!==true || cam.model!=='ILCE-6700' || cam.firmware!=='2.00' || !isSupportedCore(cam, 10013) || !capsOk)
    throw Error('需要 ILCE-6700 固件 2.00 和 PowerBox 1.0.13 或以上版本。');
  if (!Number.isSafeInteger(cam.boot_gen) || cam.boot_gen<1 || cam.safe_mode!==0 || cam.safe_next_boot!==0 ||
      cam.pending_core_status!=='none' || cam.pending_core_version || cam.pending_menu_version_code!==0 ||
      cam.menu_mounted!==1 || cam.menu_rc!==0 || cam.menu_quarantined!==0 || cam.factory_uninstalled!==0 ||
      !Array.isArray(cam.apps) || new Set(cam.apps.map(a=>a.app_id)).size!==cam.apps.length)
    throw Error('请核对基座、菜单和已安装功能的状态。');
  const nativeIds = new Set([...NATIVE_FW_IDS, ...nativePkgSet()]);
  const quarantined = [];
  for (const a of cam.apps) {
    if (!a.app_id)
      throw Error('请先检查异常功能状态。');
    if (a.quarantined!==0 && !allowQuarantined)
      quarantined.push(a.display_name || a.app_id);
    if (nativeIds.has(a.app_id) && (a.kind!==2 || !Number.isInteger(a.version_code) || a.version_code<20000 ||
        a.mode!==2 || a.hot_stop!==0 || a.running!==0)) throw Error('检测到其他版本，请勿覆盖或接管。');
  }
  if (quarantined.length)
    throw Error(`检测到已隔离/异常功能（${quarantined.join('、')}），请先在「01 相机管理」解除隔离或卸载后再试。`);
  return JSON.stringify([cam.boot_gen,cam.apps.filter(a=>a.app_id!==skip).map(a=>
    [a.app_id,a.kind,a.version_code,a.mode,a.running,a.hot_stop,a.quarantined,a.needs_reboot]).sort()]);
}

async function nativeRequest(pkg, bytes, remove, dry, upgrade=false) {
  const path=remove?'/api/app/uninstall':'/api/install'+(dry?'?dry_run=1':'');
  const response=await shell.api(path,{method:'POST',
    headers:{'Content-Type':remove?'application/json':'application/octet-stream'},
    body:remove?JSON.stringify({app_id:pkg.app_id,dry_run:Number(dry)}):bytes});
  const tot=pkg.flash_sectors, chg=pkg.changed_sectors;
  let match=false;
  if (remove) {
    match = Number.isInteger(response?.flash_sectors_checked) && response.flash_sectors_checked > 0 &&
      response.flash_sectors_checked <= tot &&
      Number.isInteger(response.flash_sectors_to_restore) && response.flash_sectors_to_restore > 0 &&
      response.flash_sectors_already === response.flash_sectors_checked - response.flash_sectors_to_restore &&
      response.flash_sectors_restored === (dry ? 0 : response.flash_sectors_to_restore);
  } else if (upgrade) {
    match = response?.flash_sectors_checked === tot &&
      Number.isInteger(response.flash_sectors_already) && response.flash_sectors_already >= 0 &&
      Number.isInteger(response.flash_sectors_to_write) && response.flash_sectors_to_write >= 0 &&
      response.flash_sectors_already + response.flash_sectors_to_write === tot &&
      response.flash_sectors_written === (dry ? 0 : response.flash_sectors_to_write);
  } else {
    match = response?.flash_sectors_checked === tot &&
      response.flash_sectors_already === tot - chg &&
      response.flash_sectors_to_write === chg &&
      response.flash_sectors_written === (dry ? 0 : chg);
  }
  const wantRestart = !dry && (remove || !upgrade || (response?.flash_sectors_written || 0) > 0);
  if (response?.ok!==true || response.flash_tx!==true || response.dry_run!==Number(dry) ||
      !match || (!!response.restart_required !== wantRestart && !(upgrade && !dry && response.restart_required===true)) ||
      response.rollback_attempted || response.rollback_verified ||
      (!remove && (response.app_id!==pkg.app_id || response.kind!==2 || response.version_code!==pkg.version_code ||
        response.ephemeral!==0 || response.block_access_ok!==1)))
    throw Error('机身回执与预期操作范围不一致。');
  return response;
}

// Older camera shells expose only the error string. The market builder supplies
// the same translator used by the offline shell for those clients.
const uninstallReason = (...args) => coldRebootMessage(
  (shell.removalHint || (function removalHint(a, rc, state, en, detail = {}) {
    const say = (zh, english) => en ? english : zh;
    const id = a.app_id;
    if (detail.rollback_attempted && !detail.rollback_verified)
      return say('回滚尚未核实。保持供电，保存日志并联系维护人员，请勿重试。','Rollback is unconfirmed. Keep power on, save logs and contact support. Do not retry.');
    if (id === 'com.powerbox.meta_repair' && a.version_code === 3)
      return say('这是旧版元数据修复工具，不支持普通卸载。请保持禁用并联系维护人员核对修复记录。','This legacy repair tool cannot be removed normally. Keep it disabled and ask support to verify the repair records.');
    if (a.needs_reboot) return say('上次更改尚未生效。请重启相机，刷新状态后再卸载。','Restart the camera and refresh before removing this app.');
    if (a.running && !['com.powerbox.ftp','com.powerbox.shutter_off','com.powerbox.exposure'].includes(id)) {
      if (a.hot_stop) return say('功能仍在运行。请先点击「停止」，确认未运行后再卸载。','Click Stop and wait for the app to stop before uninstalling.');
      return a.mode === 0 ? say('已禁用，但本次开机仍在运行。请重启相机，刷新后再卸载。','Disabled but still running. Restart the camera, refresh, then uninstall.')
        : say('功能仍在运行。请先选择「禁用」，重启相机后再卸载。','Disable this app, restart the camera, then uninstall.');
    }
    if (rc === -16 && (state?.idle === 0 || state?.recall_inactive === 0))
      return say('请停止录制并退出存储调用，等待相机空闲。','Stop recording, exit memory recall and wait for the camera to be idle.');
    const ei = id === 'com.powerbox.cine_ei';
    if ((ei || id === 'com.powerbox.exposure') && [-34,-35].includes(rc)) {
      const live = ei ? state?.log_live : state?.mode_live;
      const saved = ei ? state?.log_saved : state?.mode_saved;
      const count = state?.keys_bound;
      const steps = [];
      // The native guard reports mode first. Also show every key conflict in this snapshot.
      if (rc === -34) {
        if (state && (live !== saved || (ei ? [0,1].includes(live) : live === 0)))
          return say((ei ? 'Log 拍摄设置' : '曝光控制类型')+'尚未保存或同步，请稍后刷新。','Settings are still being saved or synchronized. Refresh shortly.');
        if (ei) {
          const mode = ({2:'Cine EI Quick',3:'Cine EI'})[live];
          steps.push((mode ? mode+' · ' : '') + say('请在视频模式将「Log 拍摄」设为「关」。原厂「灵活 ISO」也可保留。','Set Log Shooting to Off in Movie mode. Flexible ISO can be kept.'));
        } else {
          steps.push(say('请在视频模式将「曝光控制类型」改回 P/A/S/M 模式。','Set Exposure Ctrl Type to P/A/S/M Mode in Movie mode.'));
        }
      }
      if (rc === -35 || count > 0) {
        const n = Number.isInteger(count) && count > 0 && count <= 10 ? count : null;
        const mask = state?.conflict_mask;
        if (a.version_code===20101 && Number.isInteger(mask) && mask>0 && mask<1024) {
          const keys = ['C1','C2','C3',say('中央键','Center'),say('左键','Left'),say('右键','Right'),say('下键','Down'),'AF-ON','MOVIE',say('对焦保持键','Focus hold')].filter((_,i)=>mask & (1<<i));
          if (keys.length===n) steps.push(say('冲突键为 ','Conflicting keys are ')+keys.join(en?', ':'、')+say('。','.'));
        }
        const label = ei ? say('Base ISO 切换','Base ISO Switch') : say('光圈、快门或 ISO 自动/手动切换','aperture, shutter or ISO auto/manual switching');
        steps.push(say('将绑定「'+label+'」的'+(n ? ' '+n+' 个' : '')+'视频自定义键改为与拍照模式相同，或选择其他可用功能。',
          'Reassign '+(n ? n+' ' : '')+'movie custom keys using '+label+' to match still photography or choose another available function.'));
      }
      return steps.join(' ') + say('等待保存后再卸载。',' Wait for settings to save before uninstalling.');
    }
    if (id === 'com.powerbox.native_english' && rc === -34) return say('请将相机语言切回简体中文并等待保存。','Select Simplified Chinese on the camera and wait for it to save.');
    if (id === 'com.powerbox.ftp' && [-16,-34,-35].includes(rc)) return rc === -35 ? say('请解除所有 FTP 自定义按键绑定。','Unassign FTP from all custom keys.') : say('请停止传输、断开 FTP 连接并关闭 FTP，等待存储卡空闲。','Stop transfers, disconnect and disable FTP, then wait for the card to be idle.');
    if (id === 'com.powerbox.shutter_off' && [-34,-35].includes(rc)) return rc === -35 ? say('请先关闭静音模式下的快门帘联动。','Disable silent mode shutter linkage.') : say('请先关闭「关机时快门」。','Turn off Shutter When Power OFF.');
    if (rc === -16) return say('相机忙或其他功能仍在使用此项。请结束当前操作并检查依赖功能，再刷新状态。','Camera busy or a dependency is in use. Finish active operations and check dependent apps.');
    if (rc === -11) return say('机身设置正在变化。等待保存完成后刷新状态。','Settings are changing. Wait for saving to finish and refresh.');
    if (rc === -95) return say('当前版本不支持此卸载操作。请核对功能版本并联系维护人员。','Removal is unsupported. Check the app version and contact support.');
    if (rc === -74 || rc === -125) return say('机身状态或上次写入记录未通过校验。请保留日志，暂停操作并联系维护人员。','Device or transaction verification failed. Stop and save the logs for support.');
    return '';
  }))(...args) || '');
// The signed camera shell is immutable. Only update its rendered system labels.
function coldRebootMessage(text) {
  return text
    .replace('请重启相机，刷新', '请冷重启相机，刷新')
    .replace('「禁用」，重启相机后再卸载', '「禁用」，冷重启相机后再卸载')
    .replace(/移除后须重启相机。$/, '移除后须冷重启相机。')
    .replace('Restart the camera and refresh before removing this app.', 'Cold reboot the camera and refresh before removing this app.')
    .replace('Restart the camera, refresh, then uninstall.', 'Cold reboot the camera, refresh, then uninstall.')
    .replace('Disable this app, restart the camera, then uninstall.', 'Disable this app, cold reboot the camera, then uninstall.')
    .replace(/ Restart after removal\.$/, ' Cold reboot after removal.');
}
const checkRemoval = shell.removalCheck || (async function removalCheck(app, live, read, en, hint) {
    const ei = app.app_id === 'com.powerbox.cine_ei' && app.version_code >= 20100;
    const exposure = app.app_id === 'com.powerbox.exposure' && [20000,20100,20101].includes(app.version_code);
    if (!ei && !exposure) return {};
    const unknown = {message: en ? 'Cannot verify settings. Refresh camera status.' : '无法确认本次开机的设置，请刷新相机状态后重试。'};
    const info = await read('/api/app/asset?app_id='+app.app_id+'&name=status', {cache:'no-store'});
    if (!Number.isInteger(live.boot_gen) || !Number.isInteger(info?.preflight_rc)) return unknown;
    if (exposure) {
      // Exposure schema 2 omits boot. Verify the same boot and version after reading.
      const after = await read('/api/status', {cache:'no-store'});
      if (after.boot_gen !== live.boot_gen || info.schema !== 2 || info.verified !== 1 ||
          !after.apps.some(x => x.app_id === app.app_id && x.version_code === app.version_code)) return unknown;
    } else if (info.boot !== live.boot_gen) return unknown;
    const mode = ei ? info.log_live : info.mode_live;
    const saved = ei ? info.log_saved : info.mode_saved;
    const needMode = ei ? [2,3].includes(mode) && saved === mode : mode === 1 && saved === mode;
    const safeMode = ei ? [0,1].includes(mode) && saved === mode : mode === 0 && saved === mode;
    const mask = Number.isInteger(info.conflict_mask) && info.conflict_mask >= 0 && info.conflict_mask < 1024 ? info.conflict_mask : -1;
    const keyLabels = ['C1','C2','C3',en?'Center':'中央键',en?'Left':'左键',en?'Right':'右键',en?'Down':'下键','AF-ON','MOVIE',en?'Focus hold':'对焦保持键'];
    const conflictKeys = mask >= 0 ? keyLabels.filter((_,i)=>mask & (1<<i)) : [];
    if (app.version_code === 20101 && info.prepare_mode === 1 && [-34,-35].includes(info.preflight_rc) &&
        info.idle === 1 && info.recall_inactive === 1 && (needMode || safeMode) &&
        mask >= 0 && conflictKeys.length === info.keys_bound && (needMode || conflictKeys.length > 0)) {
      const actions = [];
      if (needMode) actions.push(ei ? (en ? 'turn Log Shooting off' : '将「Log 拍摄」设为「关」')
        : (en ? 'restore Exposure Ctrl Type to P/A/S/M' : '将「曝光控制类型」恢复为 P/A/S/M'));
      if (conflictKeys.length > 0) actions.push(en
        ? 'reset conflicting movie custom keys (' + conflictKeys.join(', ') + ') to Follow Custom (Still)'
        : '将冲突视频自定义键（' + conflictKeys.join('、') + '）恢复为「遵照自定义（相机图标）」');
      const name = ei ? 'Cine EI' : (en ? 'Flexible Exposure' : '灵活曝光');
      const prompt = en
        ? actions[0][0].toUpperCase() + actions[0].slice(1) + (actions[1] ? ' and ' + actions[1] : '') + ', then uninstall ' + name + '?'
        : actions.join('，并') + '，再卸载' + name + '？';
      const expectedMode = needMode ? 0 : mode;
      const prepare = async () => {
        const same = async () => {
          const st = await read('/api/status',{cache:'no-store'});
          const now = st.apps.find(x=>x.app_id===app.app_id);
          if (st.boot_gen!==live.boot_gen || !now || now.version_code!==app.version_code ||
              now.mode!==app.mode || now.running || now.needs_reboot || now.quarantined) throw Error(unknown.message);
        };
        await same();
        const data = new DataView(new ArrayBuffer(16));
        [20101,live.boot_gen,mode,mask].forEach((x,i)=>data.setUint32(i*4,x,true));
        const path = '/api/app/asset?app_id='+app.app_id+'&name=';
        const stopped = en ? 'Settings not confirmed. Uninstall stopped. Refresh before retrying.' : '未确认设置已恢复，已停止卸载。请刷新核对设置，勿重复提交。';
        try {
          await read(path+(ei?'prepare-ei-off':'prepare-pasm'),{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:data.buffer});
        } catch (e) {
          if (e.code !== -115) throw Error(stopped);
        }
        for (let i=0; i<6; i++) {
          if (i) await new Promise(r=>setTimeout(r,300));
          const result = await read(path+'status',{cache:'no-store'});
          await same();
          if (result.preflight_rc===0 && result.keys_bound===0 && (result.conflict_mask ?? 0)===0 &&
              result.idle===1 && result.recall_inactive===1 &&
              (ei ? result.boot===live.boot_gen && result.log_live===expectedMode && result.log_saved===expectedMode :
               result.schema===2 && result.verified===1 && result.mode_live===expectedMode && result.mode_saved===expectedMode)) return;
          if (![0,-34,-35,-11].includes(result.preflight_rc)) break;
        }
        throw Error(stopped);
      };
      return {info,prompt,prepare};
    }
    if (!info.preflight_rc) return {info};
    return {info, message: hint(app,info.preflight_rc,info,en) ||
      (en ? 'Check camera settings. Code ' : '请核对机身设置，预检返回码 ') + info.preflight_rc};
  });
function requiresFL(app) {
  // Legacy depends_on contains both required dependencies and start ordering.
  const known = {
    'com.powerbox.looks': lutUpdates,
    'com.powerbox.custom_sound': [10017,10018],
    'com.powerbox.cine_ei': [20100,20101],
    'com.powerbox.look_names_zh': [20100],
  };
  if (known[app.app_id]?.includes(app.version_code)) return false;
  return app.depends_on?.includes(FL_ID) || app.app_id===LOOK_ID ||
    (app.app_id==='com.powerbox.custom_sound' && app.version_code<10017) ||
    (app.app_id==='com.powerbox.cine_ei' && app.version_code<20100);
}
function missingStartDependency(target,apps) {
  if (!Array.isArray(target?.depends_on)) return null;
  for (const id of target.depends_on) {
    if (id===target.app_id || (id===FL_ID && !requiresFL(target))) continue;
    const dep=apps.find(a=>a.app_id===id);
    if (dep && dep.running!==1) return dep;
  }
  return null;
}
let nativeUncertain=false;
let lastApiErr=null;
let connectionCounted=false;
function installReport(input, init, response, data) {
  if (!window.pbReports || init?.method!=='POST' || !/^\/api\/install(?:\?|$)/.test(input))return;
  const preview=new URLSearchParams(input.split('?')[1]).get('dry_run')==='1';
  if (preview && response?.ok) return;
  const code=!response?'network':response.ok && data?.ok===true?'ok':data?.code ?? 'other';
  window.pbReports.record('install',code,preview?'preflight':'submit',data);
}
if (!shell.guest && typeof window.fetch==='function' && !window.__PB_ERR_WATCH__) {
  window.__PB_ERR_WATCH__=true;
  const origFetch=window.fetch.bind(window);
  window.fetch=async function(input, init) {
    const url=typeof input==='string'?input:(input?.url||'');
    const isCamApi=/^\/api\//.test(url);
    if (isCamApi) lastApiErr=null;
    let removal;
    if (url==='/api/app/uninstall' && String(init?.method||'GET').toUpperCase()==='POST' && typeof init?.body==='string') {
      try {
        const req=JSON.parse(init.body);
        removal=shell.getStatus?.()?.apps?.find(a=>a.app_id===req.app_id);
      } catch (_) {}
    }
    // Older camera shells submit directly. Native market removals also have a dry run.
    if (removal && checkRemoval && (!shell.removalCheck || JSON.parse(init.body).dry_run === 1) &&
        ['com.powerbox.cine_ei','com.powerbox.exposure','com.powerbox.meta_repair'].includes(removal.app_id)) {
      let message;
      try {
        const live=await shell.api('/api/status',{cache:'no-store'});
        const app=live.apps.find(a=>a.app_id===removal.app_id);
        if (!app || live.boot_gen!==shell.getStatus().boot_gen || app.version_code!==removal.version_code) throw Error();
        message=uninstallReason(app,null,null,isEn());
        if (!message) {
          const plan=await checkRemoval(app,live,shell.api,isEn(),uninstallReason);
          message=plan.message;
          if (plan.prepare) {
            // Never turn a trial request into a setting write.
            if (JSON.parse(init.body).dry_run) message=isEn()?'Restore settings before uninstalling.':'需先恢复设置，预演不会修改机身。';
            else if (!window.confirm(plan.prompt)) message=isEn()?'Cancelled.':'已取消卸载。';
            else await plan.prepare();
          }
        }
      } catch (_) {
        message=isEn()?'Cannot verify settings. Refresh camera status.':'无法核实机身设置，请刷新相机状态再试。';
      }
      if (message) {
        lastApiErr={error:message,removal:true,http:409};
        return new Response(JSON.stringify(lastApiErr),{status:409,headers:{'Content-Type':'application/json'}});
      }
    }
    const method=String(init?.method||'GET').toUpperCase();
    let res;
    try {
      res=await origFetch(input, init);
    } catch (netErr) {
      installReport(url,init,null,null);
      if (isCamApi && method==='GET' && !init?.signal?.aborted) {
        await new Promise((r)=>setTimeout(r, 350));
        res=await origFetch(input, init);
      } else {
        throw netErr;
      }
    }
    if (window.pbReports && method==='POST' && /^\/api\/install(?:\?|$)/.test(url)) {
      try { installReport(url,init,res,await res.clone().json()); } catch { installReport(url,init,res,null); }
    }
    if (removal && !res.ok && res.status !== 401) {
      try {
        const data=await res.clone().json();
        const hint=uninstallReason(removal, data.code, null, isEn(), data);
        if (hint) {
          const payload={...data,error:hint,reason:data.error,removal:true};
          lastApiErr={...payload,http:res.status};
          return new Response(JSON.stringify(payload),{status:res.status,headers:{'Content-Type':'application/json'}});
        }
      } catch (_) { /* Preserve the original response when details are unavailable. */ }
    }
    if (url==='/api/app/start' && !res.ok && typeof init?.body==='string') {
      try {
        const req=JSON.parse(init.body), cam=shell.getStatus?.();
        const target=(cam?.apps||[]).find(a=>a.app_id===req?.app_id);
        const missingDep=missingStartDependency(target,cam?.apps||[]);
        if (missingDep) {
          const msg=`请先将前置依赖「${missingDep.display_name||missingDep.app_id}」设为「自启」并点「启动」，再启动此功能`;
          const payload={ok:false,code:-2,error:msg};
          lastApiErr={...payload, http:res.status};
          return new Response(JSON.stringify(payload), {status:res.status,headers:{'Content-Type':'application/json'}});
        }
      } catch (_) {}
    }
    if (isCamApi && !res.ok) {
      try {
        const d=await res.clone().json();
        if (d && typeof d==='object') lastApiErr={...d, http:res.status};
      } catch (_) {}
    }
    return res;
  };
}

function formatApiErr(err) {
  const msg=String(err?.message || err || '');
  const info=(lastApiErr && (!lastApiErr.error || msg===lastApiErr.error)) ? lastApiErr : null;
  if (info?.removal) return msg;
  const code=Number.isSafeInteger(info?.code)?info.code:(Number.isSafeInteger(err?.code)?err.code:null);
  const reasons=new Map([
    [-125, '上次写入事务未正常闭合。请保持供电并保留日志，联系维护人员核对，勿重复提交。'],
    [-16, '机身忙，或与已装功能存在扇区/状态冲突（在 PB 1.0.13/1.0.14 上灵活曝光与 FTP/关机快门帘共用扇区，升级至 PB 1.0.15 即可同时安装）。'],
    [-74, '包签名、校验、开机准入残留或机身扇区前态不匹配；可先到「日志与开发」核对开机准入日志。'],
    [-22, '安装包格式或参数校验未通过。'],
    [-19, '缺少前置基础能力（例如需先安装 FL23 并冷重启后再安装依赖项）。'],
    [-13, '签名或权限校验未通过。'],
    [-28, '机身空间或插件名额不足。'],
    [-34, '卸载前请先将机身对应开关/设置切回默认值并等待保存。'],
    [-35, '卸载前请先解除机身自定义按键绑定或联动细项并等待保存。'],
    [-5, '闪存读写异常，请检查供电并核对机身状态。'],
  ]);
  if (code!==null) {
    if (code===-74 && info?.error==='flash_tx_install_failed' && info.failed_sector===0 && info.flash_sectors_checked===0) {
      if(info.block_access_ok===0)return lutText('安装检查未通过（-74）。尚未读取插件目标，请在「日志与开发」中预览故障。','Install check failed (-74) before reading plugin targets. Preview the failure under Logs.');
      if(info.block_access_ok===1)return lutText('安装检查未通过（-74）。插件第 1 项与机身状态不符，请在「日志与开发」中预览故障。','Install check failed (-74). The first plugin target did not match. Preview the failure under Logs.');
    }
    const extra=Number.isSafeInteger(info?.failed_sector)?'（扇区 #'+info.failed_sector+'）':'';
    const detail=reasons.get(code)||'';
    return msg+'（code='+code+extra+'）'+(detail?' '+detail:'');
  }
  return msg+nativeErrHint(err);
}

function nativeErrHint(err) {
  const msg = String(err?.message || err || '');
  if (/(?:409|flash_tx|扇区|conflict|guard|-16|-74)/i.test(msg))
    return ' 若机身曾用桌面端 Powerful6700 改过固件，或与其他功能共用扇区，请先核对后再试。';
  return '';
}

function openNative(pkg, forceRemove=false) {
  const id=pkg.app_id, fb=nativeCopyFallback.get(id) || {}, baseline=shell.getStatus();
  const usage=pkg.usage || fb.usage || pkg.tagline || '';
  const removal=(pkg.removal || fb.removal || '').replace('完成后重启相机生效','完成后冷重启生效');
  const installed=installedMap().get(id);
  const upgrade=!forceRemove && !!installed && Number(pkg.version_code) > Number(installed.version_code);
  const remove=!!installed && !upgrade;
  const verb=upgrade?'更新':remove?'卸载':'安装';
  const minCore=parseCoreCode(pkg.min_core_version || pkg.core_version || '1.0.13', pkg.min_core_code);
  const close=h('button',{type:'button',class:'bt',onClick:()=>modalDlg.close()},m().close);
  const action=h('button',{type:'button',class:'bt pri'},shell.guest?'连接相机':verb);
  const note=h('p',{role:'status',class:'mut'},'');
  const read=()=>shell.api('/api/status',{cache:'no-store'});
  const check=async()=>{
    if (nativeInventory(await read())!==nativeInventory(baseline)) throw Error('机身状态已变更，请刷新后核对。');
  };
  if (!shell.guest) {
    try {
      if (nativeUncertain) throw Error('上一笔结果尚未确认，请先检查机身状态，切勿重复提交或断电。');
      if (installed?.needs_reboot) throw Error('已安装，请冷重启相机后检查菜单。');
      nativeInventory(baseline);
      if (upgrade && baseline?.native_upgrade_supported !== 1)
        throw Error('当前核心 '+baseline.core_version+' 暂不支持原地增量升级，请先在「01 相机管理」一键升级 PowerBox 核心至 1.0.19+（升级后可直接原地更新并保留当前所有相机设置）。');
      if (!remove && minCore > 10013 && !isSupportedCore(baseline, minCore))
        throw Error('此版本需要 PowerBox 核心 '+(pkg.min_core_version || '1.0.19')+' 及以上，请先在「01 相机管理」一键升级核心。');
    } catch (e) { note.textContent=e.message; action.disabled=true; }
  }
  action.onclick=async event=>{
    if (shell.guest) { modalDlg.close(); return shell.requireCamera(); }
    if (action.disabled || event.detail>1 || nativeUncertain) return;
    action.disabled=close.disabled=true;
    const cancel=e=>e.preventDefault();
    modalDlg.addEventListener('cancel',cancel);
    let sent=false;
    try {
      const base=shell.getBootstrap().remote_ui_base;
      if (new URL(base).origin!=='https://pb.susukele.com') throw Error('请使用 PowerBox 线上市场。');
      const res=await fetch(new URL('/'+pkg.url,base),{cache:'no-store',credentials:'omit',redirect:'error'});
      if (!res.ok) throw Error('功能包下载失败。');
      const bytes=new Uint8Array(await res.arrayBuffer());
      if (bytes.length!==pkg.bytes || sha256Hex(bytes)!==pkg.sha256) throw Error('功能包完整性校验失败。');
      await check();
      if (remove && id==='com.powerbox.exposure' && checkRemoval) {
        const plan=await checkRemoval(installed,baseline,shell.api,isEn(),uninstallReason);
        if (plan.message) throw Error(plan.message);
        if (plan.prepare) {
          if (!window.confirm(plan.prompt)) { action.disabled=false; return; }
          await plan.prepare();
          await check();
        }
      }
      const dryResp=await nativeRequest(pkg,bytes,remove,true,upgrade);
      await check();
      note.textContent=upgrade
        ? `正在原地增量更新（保留原有 ${dryResp.flash_sectors_already} 个扇区，补写 ${dryResp.flash_sectors_to_write} 个新扇区）并回读，请勿断电或关闭页面…`
        : '正在'+verb+'并回读，请勿断电或关闭页面…';
      sent=nativeUncertain=true;
      const applyResp=await nativeRequest(pkg,bytes,remove,false,upgrade);
      const wantReboot = remove ? false : (!upgrade || !!applyResp.restart_required);
      for (let i=0;i<2;i++) {
        const cam=await read(), found=cam.apps?.find(a=>a.app_id===id);
        if (nativeInventory(cam,id)!==nativeInventory(baseline,id) ||
            (remove ? !!found : (!found || (wantReboot && found.needs_reboot!==1) || found.version_code!==pkg.version_code)))
          throw Error('写后状态与预期不符。');
        if (i===0 && !upgrade) await nativeRequest(pkg,bytes,!remove,true,false);
      }
      nativeUncertain=false;
      action.textContent='已'+verb;
      note.textContent=upgrade
        ? (wantReboot
            ? `原地更新与全量回读通过（保留当前设置，仅增量补写 ${dryResp.flash_sectors_to_write} 个扇区）。冷重启后生效。`
            : '原地更新与全量回读通过（0 扇区改动，已即时生效，无需重启相机）。')
        : verb+'与回读通过。可继续安装其他功能，全部完成后统一冷重启一次即可。';
      await shell.refresh().catch(()=>shell.toast('请刷新功能列表。','wn'));
      if ((remove || wantReboot) && shell.getStatus()?.cold_reboot_supported===1) {
        action.textContent='立即冷重启';
        action.disabled=false;
        action.onclick=()=>triggerColdReboot(action, note);
      }
    } catch(e) {
      note.textContent=formatApiErr(e)+(sent?' 结果待核实，请勿重发或断电。':' 未提交变更。');
      if (!sent) action.disabled=false;
    } finally {
      modalDlg.removeEventListener('cancel',cancel);
      close.disabled=false;
    }
  };
  const notice=upgrade
    ? '原地增量更新：直接补写新增扇区，无需关闭当前功能或解绑自定义键，更新完成后冷重启生效，写入期间请保持供电。'
    : remove
      ? (removal ? removal+' ' : '')+'卸载后需冷重启才能生效，操作期间请保持供电。'
      : '安装后需冷重启才能生效，日常在机身菜单中开关，写入期间请保持供电。'+(removal || '');
  const badge=upgrade ? '原地更新' : remove ? '已安装' : '需冷重启';
  modalDlg.replaceChildren(
    h('div',{class:'dlg-hd'},h('strong',{id:'pb-modal-t'},pkg.name+' · '+pkg.version),h('span',{class:'tag '+(remove?'ok':'wn')},badge)),
    h('div',{class:'dlg-bd'},h('b',{},'ILCE-6700 · 固件 2.00 · PB '+(baseline?.core_version || pkg.min_core_version || '1.0.13+')),
      h('p',{},usage),
      h('p',{class:'mut'},'注意事项：'+notice),note),
    h('div',{class:'dlg-ft'},close,action));
  modalDlg.showModal();
}

// Appearance packages (FL23 + look_names_zh) read dynamically from catalog JSON.
const FL_ID='com.powerbox.fl23', ZH_ID='com.powerbox.look_names_zh';
const APPEARANCE_IDS=new Set([FL_ID, ZH_ID]);

function appearancePackages(feed){
  if (feed?.channel!=='compatibility' || feed.model!=='ILCE-6700' || feed.firmware!=='2.00' ||
      !Array.isArray(feed.appearance_packages)) return [];
  const seen=new Set();
  return feed.appearance_packages.filter((p)=>{
    if (!p?.app_id || !APPEARANCE_IDS.has(p.app_id) || seen.has(p.app_id)) return false;
    const hot=p.app_id===ZH_ID;
    if (!hot && p.version_code===10610 && !flCleanup(p)) return false;
    if (!Number.isInteger(p.version_code) || p.version_code<=0 || !p.version ||
        !SHA256_RE.test(p.sha256) || !Number.isSafeInteger(p.bytes) || p.bytes<=0 ||
        p.signing_profile!=='legacy-test-key' || p.publication_status!=='published' ||
        !PB_ART_RE.test(p.url) ||
        p.requires_base_mask!==(hot?32:flCleanup(p)?33:1) || p.flash_sectors!==(hot?0:62) || p.hot_stop!==hot ||
        p.default_auto!==true || p.restart_required!==!hot || !Array.isArray(p.dependencies) || p.dependencies.length)
      return false;
    seen.add(p.app_id);
    return true;
  });
}

function lookInventory(cam,id,after=false) {
  const caps=cam?.base_caps_mask;
  if (!Number.isInteger(caps) || caps<248 || caps>255 || !isSupportedCore(cam, 10013))
    throw Error('需要 PB 1.0.13+ 及完整的基础能力。');
  const apps=cam.apps||[], target=apps.find(a=>a.app_id===id);
  const others=nativeInventory(cam,after?id:undefined,caps,id===ZH_ID);
  if (apps.some(a=>a.app_id===RETIRED_EDITOR || (a.app_id===LOOK_ID && !supportedLut(a))))
    throw Error('请先核对自定义 LUT 版本。此组合仅支持单包 3.3.0 至 3.3.3。');
  for (const a of apps.filter(a=>APPEARANCE_IDS.has(a.app_id))) {
    if (a.kind!==2 || !Number.isInteger(a.version_code) || a.version_code<=0 ||
        a.hot_stop!==Number(a.app_id===ZH_ID) ||
        ![0,1].includes(a.running) || ![0,1,2].includes(a.mode))
      throw Error('当前已有其他版本或异常状态，请勿覆盖。');
  }
  // A standalone LUT still occupies shared sectors even when it can start without FL23.
  if (!after && id===FL_ID && !target && ((caps&3)!==0 ||
      apps.some(a=>a.app_id===LOOK_ID || requiresFL(a))))
    throw Error('已有共用组件，请先核对归属。');
  // Older cores report startup ordering in depends_on. Recheck the decision
  // on each fresh status, including changes without an app version change.
  const dependencies=id===FL_ID ? apps.filter(a=>a.app_id!==id && requiresFL(a)).map(a=>a.app_id).sort() : [];
  return JSON.stringify([others,dependencies,after && id===FL_ID ? caps&~3 : caps]);
}

async function readLookSwitch(cam, expected) {
  const s=await shell.api('/api/app/asset?app_id='+ZH_ID+'&name=status',{cache:'no-store'});
  const fl=cam.apps.some(a=>a.app_id===FL_ID && a.running===1);
  const n=fl?12:(s?.layout===17?10:0);
  if (s?.schema!==2 || s.running!==expected || s.enabled!==expected || s.boot_gen!==cam.boot_gen ||
      s.verified!==1 || s.rollbacks!==0 || (fl ? s.layout!==19 : (s.layout!==17 && s.layout!==0)) ||
      s.full!==n*expected || s.short!==n*(1-expected))
    throw Error('中文开关与菜单回读不一致。');
}

function openAppearance(pkg){
  const id=pkg.app_id, zh=id===ZH_ID;
  const status=shell.getStatus();
  const initial=status && JSON.parse(JSON.stringify(status));
  const app=initial?.apps?.find(a=>a.app_id===id);
  const flUpdate=!zh && app?.version_code===10609 && flCleanup(pkg);
  const upgrade=flUpdate || (zh && !!app && app.version_code<pkg.version_code);
  const remove=!!app && !upgrade, verb=upgrade?'升级':remove?'卸载':'安装';
  const sharedLut=initial?.apps?.some(a=>a.app_id===LOOK_ID && lutUpdates.includes(a.version_code));
  const note=h('p',{role:'status',id:'pb-look-status',class:'mut'});
  const close=h('button',{type:'button',class:'bt',onClick:()=>modalDlg.close()},m().close);
  const action=h('button',{type:'button',class:'bt pri','data-look-op':remove?'uninstall':'install'},shell.guest?'连接相机':verb);
  const footer=h('div',{class:'dlg-ft',style:{flexWrap:'wrap'}},close,action);
  const detail=zh
    ? '为原厂 10 项创意外观（ST～SE）以及已启用的 FL23 / 自定义 LUT 切换中文全称，独立运行无需前置安装 FL23，保留用户自填名称。'
    : '在创意外观中增加 FL2 和 FL3，同时作为自定义 LUT 的基础能力。';
  const notice=zh
    ? (remove ? '卸载后自动恢复默认简称，不改动固件扇区。' : '不改动固件扇区，支持独立运行，安装后立即生效且下次开机自动启动，可在相机管理中随时启停。')
    : flUpdate ? '仅更新插件并保留设置。运行中需先关闭自启并冷重启，再升级。升级后请按需重新启用 FL23。'
    : (remove ? '请先禁用 FL23 并冷重启相机。卸载会清理 FL23 私有状态，完成后需再次冷重启，请保持供电。'
              : '安装前会自动校验 62 个扇区前提，安装完成后需冷重启才能生效，写入期间请保持供电。');
  const read=()=>shell.api('/api/status',{cache:'no-store'});
  let locked=false;
  const check=async()=>{
    const cam=await read();
    if (lookInventory(cam,id)!==lookInventory(initial,id)) throw Error('设备状态或启动代次发生变化，请刷新。');
    if (zh && app) await readLookSwitch(cam,app.running);
    return cam;
  };
  async function request(op,dry,bytes,cleanupOnly=false){
    const install=op==='install',rem=op==='uninstall';
    const body=install?bytes:JSON.stringify({app_id:id,...(rem?{dry_run:Number(dry)}:
      op==='mode'?{mode:0}:{})});
    const path=install?'/api/install'+(dry?'?dry_run=1':''):'/api/app/'+op;
    const r=await shell.api(path,{method:'POST',body,
      headers:{'Content-Type':install?'application/octet-stream':'application/json'}});
    if (r?.ok!==true || r.rollback_attempted || r.rollback_verified) throw Error('操作回执异常。');
    if (!install && !rem) return;
    if (r.dry_run!==Number(dry) || (install && (r.app_id!==id || r.version_code!==pkg.version_code ||
        r.kind!==2 || r.ephemeral!==0))) throw Error('安装包回执异常。');
    if (zh) {
      if (r.restart_required || Object.keys(r).some(k=>k.startsWith('flash_') && r[k]))
        throw Error('名称开关不得修改固件。');
    } else {
      // In-place updates keep all 62 sectors. A remaining LUT holds 49 on removal.
      // A failed private-file cleanup can leave the package installed after
      // the sector restore. Only a complete zero-change preview may enter
      // recovery. A partial restore is never accepted.
      const restored=rem && dry && remove && flCleanup(pkg) && app?.version_code===10610 &&
        app.running===0 && r.flash_sectors_to_restore===0;
      const keep=flUpdate || cleanupOnly || restored ? 62 : sharedLut ? 49 : 0;
      const delta=62-keep;
      if (r.flash_tx!==true || r.flash_sectors_checked!==62 || r.flash_sectors_already!==keep ||
          r.restart_required!==(!dry && delta>0) || (rem ?
            r.flash_sectors_to_restore!==delta || r.flash_sectors_restored!==(dry?0:delta) :
            r.block_access_ok!==1 || r.flash_sectors_to_write!==delta || r.flash_sectors_written!==(dry?0:delta)))
        throw Error('FL23 的 62 个扇区未全部符合预期，已停止。');
      return restored;
    }
  }
  const flDeps = !zh && app ? (initial?.apps||[]).filter(a=>a.app_id!==FL_ID && requiresFL(a)) : [];
  if (!shell.guest) {
    try{
      if(nativeUncertain)throw Error('上一笔操作尚未核实，请勿重复提交。');
      if(app?.needs_reboot)throw Error('已安装，请冷重启相机后检查。');
      lookInventory(initial,id);
      if (!zh && app && app.version_code!==pkg.version_code && !flUpdate)
        throw Error('FL23 已安装版本和目录不匹配，请刷新核对。');
      if (flUpdate && (initial.base_caps_mask&3)!==3) throw Error('请先核对 FL23 基础能力。');
      if(remove && flDeps.length)throw Error('请先卸载依赖 FL23 的功能（'+flDeps.map(a=>a.display_name||a.app_id).join('、')+'）后再卸载。');
    }catch(e){note.textContent=e.message;action.disabled=true;}
  }
  action.onclick=async e=>{
    if (shell.guest) { modalDlg.close(); return shell.requireCamera(); }
    if (locked || nativeUncertain || action.disabled || e.detail>1) return;
    locked=true;
    action.disabled=close.disabled=true;
    const cancel=ev=>ev.preventDefault();
    modalDlg.addEventListener('cancel',cancel);
    let sent=false;
    try{
      note.textContent=remove?'正在自动校验卸载前提…':'正在下载并自动校验安装前提…';
      await check();
      if ((remove || flUpdate) && !zh && app.running===1) {
        if (app.mode!==0) {
          await request('mode',false);
          note.textContent='已关闭 FL23 开机自启，请冷重启相机后再点击「'+verb+'」。';
          action.textContent='请冷重启后'+verb;
          await shell.refresh().catch(()=>{});
          return;
        }
        note.textContent='FL23 当前仍在本次开机中运行，请冷重启相机后再点击「'+verb+'」。';
        action.textContent='请冷重启后'+verb;
        return;
      }
      let bytes;
      if (!remove || !zh) {
        const base=new URL(shell.getBootstrap().remote_ui_base);
        if (base.origin!=='https://pb.susukele.com') throw Error('请使用 PowerBox 线上市场。');
        const res=await fetch(new URL('/'+pkg.url,base.origin),{cache:'no-store',credentials:'omit',redirect:'error'});
        if (!res.ok) throw Error('下载失败。');
        bytes=new Uint8Array(await res.arrayBuffer());
        if(bytes.length!==pkg.bytes || sha256Hex(bytes)!==pkg.sha256)throw Error('包摘要不符。');
        await check();
      }
      if ((remove || upgrade) && zh && app.running===1) {
        note.textContent='正在停用中文名称…';
        sent=nativeUncertain=true;
        await request('stop',false);
        const mid=await read(), ma=mid.apps?.find(x=>x.app_id===id);
        if(!ma || ma.running!==0) throw Error('停用回读不符。');
        await readLookSwitch(mid,0);
        nativeUncertain=false;
        sent=false;
      }
      const op=remove?'uninstall':'install';
      const cleanupOnly=await request(op,true,bytes);
      if ((!remove && !upgrade) || !zh || app.running===0) await check();
      if (cleanupOnly) {
        // Read both directions. The signed package must see exactly the
        // expected 13 or 62 sectors absent, including any retained LUT.
        await request('install',true,bytes);
        await check();
        if (!await shell.confirm('继续清理 FL23？',
            '机身已恢复 FL23 专属扇区。仅清理剩余的插件和私有设置，保留其他功能。','继续清理',true)) {
          note.textContent='已取消清理，未提交变更。';
          action.disabled=false;
          return;
        }
        await check();
        if (!await request(op,true,bytes,true)) throw Error('清理范围已变化，请刷新后核对。');
        await check();
      }
      sent=nativeUncertain=true;
      note.textContent='正在'+verb+'并回读，请勿关闭页面或断电…';
      await request(op,false,bytes,cleanupOnly);
      for (let i=0;i<2;i++){
        const cam=await read(),a=cam.apps?.find(x=>x.app_id===id);
        if(lookInventory(cam,id,true)!==lookInventory(initial,id,true) ||
           (remove?!!a:(!a || a.version_code!==pkg.version_code || a.mode!==(flUpdate?app.mode:1) ||
             a.running!==0 || a.needs_reboot!==Number(!zh && !flUpdate))))
          throw Error('应用清单回读不符。');
        if (zh && !remove) await readLookSwitch(cam,0);
        if (!zh && i===0) await request(remove||flUpdate?'install':'uninstall',true,bytes);
      }
      const flPending = zh && (initial?.apps||[]).some(x=>x.app_id===FL_ID && x.needs_reboot);
      if (zh && !remove && !flPending) {
        await request('start',false);
        const cam=await read();
        await readLookSwitch(cam,1);
      }
      nativeUncertain=false;
      note.textContent=cleanupOnly?'FL23 剩余文件清理与回读通过。请冷重启相机。':verb+'与回读通过。'+(flUpdate?'已保留原启动模式，请按需重新启用 FL23。':!zh?'可继续安装其他功能，全部完成后统一冷重启一次即可。':remove?'已恢复简称。':flPending?'已设为开机自启，请随 FL23 一起冷重启生效。':'中文名称已开启，下次开机自动启动。');
      action.textContent='已'+verb;
      await shell.refresh().catch(()=>shell.toast('请刷新功能列表。','wn'));
      if (!zh && shell.getStatus()?.cold_reboot_supported===1) {
        action.textContent='立即冷重启';
        action.disabled=false;
        action.onclick=()=>triggerColdReboot(action, note);
      }
    }catch(err){
      note.textContent=formatApiErr(err)+(sent?' 结果待核实，请勿重发或断电。':' 未提交变更。');
      if (!sent) action.disabled=false;
    }finally{
      close.disabled=false;
      locked=false;
      modalDlg.removeEventListener('cancel',cancel);
    }
  };
  modalDlg.replaceChildren(h('div',{class:'dlg-hd'},h('strong',{id:'pb-modal-t'},pkg.name+' · '+pkg.version),
    h('span',{class:'tag '+(remove?'ok':zh?'':'wn')},remove?'已安装':zh?'独立开关':'需冷重启')),
    h('div',{class:'dlg-bd'},h('b',{},'ILCE-6700 · 固件 2.00 · PB '+(initial?.core_version||'1.0.13+')),h('p',{},detail),h('p',{class:'mut'},'注意事项：'+notice),note),footer);
  modalDlg.showModal();
}

function featurePackages(inst){
  const feed=st.catalog, verified=feed?.verified_features||[];
  const rows=shell.guest && verified.length
    ? verified.map(row=>({...row,tagline:row.description,is_official:true}))
    : [...(feed?.packages||[])];
  const feature=verified.find(x=>x.app_id===LOOK_ID);
  const first=rows.findIndex(isLutPart);
  const nativeIds = nativePkgSet(feed);
  const result=rows.filter(p=>!isLutPart(p) && (shell.trialMarket || !nativeIds.has(p.app_id)));
  if (!shell.trialMarket) result.push(...nativePackages(feed));
  if(feature || first>=0){
    const installed=inst.get(LOOK_ID), legacy=inst.has(RETIRED_EDITOR);
    const complete=!!installed && !legacy && supportedLut(installed);
    const matches=complete && lutReady(installed);
    const pendingReboot=complete && lutInstalledReady(installed) && !!installed.needs_reboot;
    const packages=feed.packages?.filter(isLutPart)||[], pkg=packages[0];
    const upgrade=matches && lutUpdates.includes(pkg?.version_code) && installed.version_code<pkg.version_code;
    const plan=!shell.guest && !legacy && (!installed || upgrade) && feature?.components?.length===1 &&
      feature.components[0]?.sha256===pkg?.sha256 &&
      isLutRelease(feature.components[0]) && packages.length===1 && isLutRelease(pkg) &&
      pkg.publication_status==='published' && /^artifacts\/[\w.+-]+\.pb$/.test(pkg.url) ? pkg : null;
    result.splice(first<0?0:first,0,{...feature,app_id:LOOK_ID,name:'自定义LUT',name_en:'Custom LUT',
      tagline:feature?.description || '管理 10 个 LUT，在自订 1～6 中选用并独立微调。',
      tagline_en:'Store 10 LUTs and fine-tune each of the six custom looks.',
      version:feature?.version||'3.3.0',version_code:plan?.version_code,is_official:true,compatibility:'PB 1.0.10 / 1.0.13+ · FL23 1.6.9 / 1.6.10',
      group:{conflict:legacy||!!installed&&!complete,complete,pendingReboot,ready:matches&&installed.running===1,matches,plan,upgrade:upgrade&&!!plan}});
  }
  if (!shell.trialMarket && feed?.appearance_packages) {
    const exact=appearancePackages(feed);
    const list=result.filter(p=>!APPEARANCE_IDS.has(p.app_id));
    for(const pkg of exact) list.splice(pkg.app_id===FL_ID?0:3,0,pkg);
    return list;
  }
  return result;
}

function lutGroupStatus(g){
  if(g.upgrade){const v='3.3.'+(g.plan.version_code-30300);return lutText('可升级 '+v,'Update to '+v);}
  if(g.conflict)return lutText('请核对已装版本','Check installed version');
  if(!g.complete)return '';
  if(g.pendingReboot)return lutText('待冷重启生效','Cold reboot required');
  if(!g.matches)return lutText('需核对状态','Check status');
  return g.ready?lutText('已安装','Installed'):lutText('已安装 · 未运行','Installed · Inactive');
}

function fl23PrereqIssue(cam, {allowPending = true} = {}) {
  const fl = (cam?.apps || []).find((a) => a.app_id === FL_ID);
  if (!fl) return '缺少前置依赖「FL23」：当前未安装 FL23，请先在功能市场安装「FL23」（安装后可立即连续安装自定义LUT，最后统一冷重启一次即可）。';
  if (!supportedFl23(fl)) return '前置依赖「FL23」版本不匹配（需要 1.6.9 或 1.6.10），请先更新 FL23 并冷重启相机。';
  if (fl.quarantined) return '前置依赖「FL23」处于异常状态，请先在「01 相机管理」处理后再试。';
  if (fl.needs_reboot) {
    if (allowPending) return null;
    return '前置依赖「FL23」已安装但尚未生效，请先冷重启相机，再升级此功能。';
  }
  if (fl.running !== 1) return '前置依赖「FL23」当前未运行，请先在「01 相机管理」启用 FL23 并冷重启相机，再安装此功能。';
  return null;
}

function openLutGroup(pkg){
  const g=pkg.group, status=lutGroupStatus(g);
  const curCam = shell.getStatus();
  const flCur = (curCam?.apps || []).find((a) => a.app_id === FL_ID);
  const flPending = !g.upgrade && !!flCur?.needs_reboot;
  const flIssue = !shell.guest && g.plan ? fl23PrereqIssue(curCam, {allowPending: !g.upgrade}) : null;
  const canAct = !!g.plan && !flIssue;
  const close=h('button',{type:'button',class:'bt',onClick:()=>modalDlg.close()},m().close);
  const note=h('p',{role:'status',class:'mut',style:flIssue?{color:'var(--wn)'}:undefined},
    flIssue ? flIssue : g.plan?
    g.upgrade?'请先退出预览与编辑。升级将短暂停用 LUT，保留素材和微调。':
    flPending?'已检测到 FL23 待冷重启：现在可直接安装自定义LUT，全部装完后统一冷重启一次生效。':'包含 LUT 素材管理和机身编辑功能。':g.conflict?'检测到分开安装的版本。请先备份素材和自订设置，暂不覆盖。':
    g.pendingReboot?'已安装并设为开机自启，请随 FL23 一起冷重启相机后生效。':
    g.complete?'请在相机管理中核对运行状态。':'当前目录没有可用的安装包。');
  const action=h('button',{type:'button',class:'bt pri',disabled:!canAct},
    flIssue?'需先安装 FL23':g.upgrade?'升级自定义LUT':g.plan?'安装自定义LUT':g.pendingReboot?'待冷重启生效':'暂不可安装');
  if (g.pendingReboot && curCam?.cold_reboot_supported === 1) {
    action.textContent = '立即冷重启';
    action.disabled = false;
    action.onclick = () => triggerColdReboot(action, note);
  } else action.onclick=async()=>{
    if(!canAct||action.disabled)return;
    action.disabled=close.disabled=true;
    const block=e=>e.preventDefault();
    modalDlg.addEventListener('cancel',block);
    let outcome=null;
    try{outcome=await installLut(g.plan,note,g.upgrade);}
    catch(err){note.textContent=err.message+' 请刷新核对当前安装状态。';}
    finally{
      modalDlg.removeEventListener('cancel',block);
      close.disabled=false;
      await shell.refresh();
      if (outcome?.needsReboot && shell.getStatus()?.cold_reboot_supported === 1) {
        action.textContent = '立即冷重启';
        action.disabled = false;
        action.onclick = () => triggerColdReboot(action, note);
      }
    }
  };
  modalDlg.replaceChildren(
    h('div',{class:'dlg-hd'},h('strong',{id:'pb-modal-t'},pkgName(pkg)),status&&h('span',{class:'tag'},status)),
    h('div',{class:'dlg-bd'},
      h('p',{},pkg.tagline),
      h('p',{class:'mut'},flPending
        ? '安装依赖：已检测到 FL23（待冷重启），支持同一次开机连续安装，全部完成后统一冷重启一次即可。'
        : '安装依赖：需先安装「FL23 1.6.9 或 1.6.10」（支持同一次开机连续安装，装完后统一冷重启生效）。'),
      h('ul',{class:'pb-ul'},...(pkg.highlights||[]).map(x=>h('li',{},x))),note),
    h('div',{class:'dlg-ft'},close,action));
  modalDlg.showModal();
}

function supportsLutCore(cam){
  return cam.core_version==='1.0.10' ||
    (isSupportedCore(cam, 10013) && Number.isSafeInteger(cam.base_caps_mask) &&
     cam.base_caps_mask>=0 && (cam.base_caps_mask & 0xe0)===0xe0);
}

async function installLut(pkg,note,upgrade=false){
  if(!isLutRelease(pkg)||upgrade&&!lutUpdates.includes(pkg.version_code))throw Error('未知的 LUT 安装包。');
  let initial, assets;
  const resource=name=>shell.api('/api/app/asset?app_id='+LOOK_ID+'&name='+name,{cache:'no-store'});
  const change=async op=>{
    const reply=await shell.api('/api/app/'+op,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({app_id:LOOK_ID})});
    if(reply?.ok!==true)throw Error('启停回执异常，已停止。');
  };
  const boot=shell.getStatus()?.boot_gen;
  let baseline;
  const check=async (installed,running)=>{
    const cam=await shell.api('/api/status',{cache:'no-store'});
    const apps=new Map(cam.apps?.map(a=>[a.app_id,a])),fl=apps.get('com.powerbox.fl23');
    const flPending = !upgrade && !!fl?.needs_reboot;
    const flIssue = fl23PrereqIssue(cam, {allowPending: !upgrade});
    if (flIssue) throw Error(flIssue);
    if(!Number.isInteger(boot)||cam.boot_gen!==boot||cam.model!=='ILCE-6700'||cam.firmware!=='2.00'||
       !supportsLutCore(cam)||cam.safe_mode!==0||cam.safe_next_boot!==0||cam.pending_core_status!=='none'||
       cam.pending_menu_version_code!==0||cam.menu_mounted!==1||cam.menu_rc!==0||cam.menu_quarantined!==0||
       apps.size!==cam.apps.length)
      throw Error('请核对机身和 PowerBox 基座版本及运行状态。');
    const a=apps.get(LOOK_ID);
    const others=JSON.stringify(cam.apps.filter(x=>x.app_id!==LOOK_ID).map(x=>[x.app_id,x.version_code]).sort());
    if(baseline===undefined)baseline=others;
    const readyOk = installed && flPending ? lutInstalledReady(a) : lutReady(a);
    if(others!==baseline || apps.has(RETIRED_EDITOR)||!!a!==(installed||upgrade)||a&&(
       (installed?a.version_code!==pkg.version_code:(initial?a.version_code!==initial.version_code:!supportedLut(a)||a.version_code>=pkg.version_code))||a.display_name!=='自定义LUT'||!readyOk))
      throw Error('机身安装状态与计划不符，已停止。');
    if(upgrade){
      if(!initial){initial=a;assets=JSON.stringify(a.assets);}
      if(a.hot_stop!==1||![1,2].includes(a.mode)||a.mode!==initial.mode||![0,1].includes(a.running)||
         a.running!==(running??initial.running)||!Array.isArray(a.assets)||JSON.stringify(a.assets)!==assets)
        throw Error('LUT 模式、运行状态或素材发生变化。');
    }
  };
  note.textContent='正在核对机身和安装包…';
  await check(false);
  const base=new URL(shell.getBootstrap().remote_ui_base);
  const resp=await fetch(new URL('/'+pkg.url,base.origin),{cache:'no-store',credentials:'omit',redirect:'error'});
  if(!resp.ok)throw Error('安装包下载失败。');
  const body=new Uint8Array(await resp.arrayBuffer());
  if(body.length!==pkg.bytes||sha256Hex(body)!==pkg.sha256)throw Error('安装包摘要不符。');
  if(upgrade){
    if(!await shell.confirm('升级自定义LUT','保留原有素材与设置。升级时暂停 LUT，完成后恢复原运行状态。','确认升级')){
      note.textContent='已取消，未升级。';return {needsReboot:false};
    }
    const preview=await resource('preview_slot'),ed=await resource('c1_nc_status');
    if(preview.preview_slot!==0||ed.version!=='3.2.26'||ed.editor_open!==0)throw Error('请先退出预览与机身编辑。');
    await check(false);
    if(initial.running)await change('stop');
  }
  const post=async dry=>{
    await check(false,0);
    const r=await shell.api('/api/install'+(dry?'?dry_run=1':''),{
      method:'POST',headers:{'Content-Type':'application/octet-stream'},body});
    const expected={ok:true,app_id:LOOK_ID,version_code:pkg.version_code,kind:2,dry_run:Number(dry),
      ephemeral:0,flash_tx:true,block_access_ok:1,flash_sectors_checked:49,flash_sectors_already:49,
      flash_sectors_written:0,flash_sectors_to_write:0,restart_required:false};
    const key=Object.keys(expected).find(k=>r?.[k]!==expected[k]);
    if(key)throw Error('自定义LUT'+(dry?'预检':'安装')+'回执不符（'+key+'）。'+(dry?'未提交安装。':'已停止，请勿重复安装。'));
  };
  await post(true);
  note.textContent='正在安装自定义LUT…';
  await post(false);
  await check(true,0);
  if(upgrade){
    await check(true,0);
    if(initial.running)await change('start');
    await check(true);
    await check(true);
    note.textContent='自定义LUT已升级，素材清单和运行状态回读通过。';
    return {needsReboot:false};
  }
  const postCam=await shell.api('/api/status',{cache:'no-store'});
  const liveLut=postCam?.apps?.find(a=>a.app_id===LOOK_ID);
  if(liveLut && Number(liveLut.mode)!==1) await postJson('/api/app/mode',{app_id:LOOK_ID,mode:1});
  const liveNeedsReboot = !!liveLut?.needs_reboot || !!(postCam?.apps?.find(a=>a.app_id===FL_ID)?.needs_reboot);
  if(liveNeedsReboot) {
    note.textContent='自定义LUT已安装并回读，已设为开机自启，可继续安装其他功能，全部完成后统一冷重启相机生效。';
    return {needsReboot:true};
  }
  if(liveLut && !liveLut.running) await change('start');
  note.textContent='自定义LUT已安装并回读，已默认设为开机自启并立即启用。';
  return {needsReboot:false};
}

function openPkgModal(pkg) {
  if (!shell.trialMarket && APPEARANCE_IDS.has(pkg.app_id) && st.catalog?.appearance_packages) {
    if (!appearancePackages(st.catalog).includes(pkg)) return shell.toast('请刷新市场目录。','wn');
    return openAppearance(pkg);
  }
  if (!shell.trialMarket && nativePkgSet().has(pkg.app_id)) return openNative(pkg);
  if (!shell.guest && pkg.group) {
    if(pkg.group.ready && !pkg.group.upgrade)return shell.openTab('looks');
    return openLutGroup(pkg);
  }
  if (!shell.guest && pkg.app_id === 'com.powerbox.look_names_zh') {
    if (shell.trialMarket) return shell.trialMarket.openPackage(pkg);
    return shell.toast('此功能仅在本地验收市场提供。', 'wn');
  }
  if (!shell.guest && isLutPart(pkg)) return;
  const s = m(), inst = installedMap().get(pkg.app_id);
  const isUp = inst && Number(pkg.version_code) > Number(inst.version_code);
  const isLat = inst && Number(pkg.version_code) <= Number(inst.version_code);
  const unavailable = pkg.publication_status === 'unpublished';
  const unavailableText = isEn() ? 'Package not yet published' : '安装包待发布';
  const base = ((shell.getBootstrap() || {}).remote_ui_base || '').replace(/\/+$/, '');
  const pkgUrl = shell.guest ? null : pkg.url.startsWith('http') ? pkg.url : (base + '/' + pkg.url.replace(/^\/+/, ''));

  const needsFl23 = (pkg.dependencies || []).includes(FL_ID);
  const flIssue = !shell.guest && !isLat && needsFl23 ? fl23PrereqIssue(shell.getStatus()) : null;
  const statusNote = h('p', { role: 'status', class: 'mut', style: { marginTop: '10px', marginBottom: 0, ...(flIssue ? { color: 'var(--wn)' } : {}) } }, flIssue || '');
  const actBtn = h('button', {
    type: 'button', class: 'bt pri', disabled: unavailable || !!flIssue,
    onClick: async () => {
      if (shell.guest) {
        modalDlg.close();
        return shell.requireCamera();
      }
      actBtn.disabled = true;
      if (isLat) {
        try {
          if (inst.running && !inst.hot_stop) {
            if (inst.mode !== 0) {
              actBtn.textContent = isEn() ? 'Disabling auto-start…' : '正在关闭自启…';
              await postJson('/api/app/mode', { app_id: pkg.app_id, mode: 0 });
              statusNote.textContent = isEn()
                ? 'Auto-start disabled. Cold reboot the camera, then click Uninstall again.'
                : '已关闭开机自启，请冷重启相机后再点击「卸载」即可完成移除。';
              actBtn.textContent = isEn() ? 'Cold reboot to uninstall' : '请冷重启后卸载';
              await shell.refresh().catch(() => {});
              return;
            }
            statusNote.textContent = isEn()
              ? 'Still running in this boot. Cold reboot the camera, then click Uninstall again.'
              : '该功能仍在本次开机中运行，请冷重启相机后再点击「卸载」。';
            actBtn.textContent = isEn() ? 'Cold reboot to uninstall' : '请冷重启后卸载';
            return;
          }
          if (inst.running && inst.hot_stop) {
            actBtn.textContent = isEn() ? 'Stopping…' : '正在停用…';
            await postJson('/api/app/stop', { app_id: pkg.app_id });
          }
          actBtn.textContent = isEn() ? 'Uninstalling…' : '正在卸载…';
          const liveApps = shell.getStatus()?.apps || [];
          const revDeps = liveApps.filter(a=>a.app_id!==pkg.app_id &&
            (pkg.app_id===FL_ID ? requiresFL(a) : a.depends_on?.includes(pkg.app_id)));
          if (revDeps.length) {
            throw Object.assign(Error(`请先卸载依赖此项的功能（${revDeps.map((a) => a.display_name || a.app_id).join('、')}）后再卸载。`), { code: -16 });
          }
          await postJson('/api/app/uninstall', { app_id: pkg.app_id, dry_run: 0 });
          modalDlg.close();
          shell.toast(`${pkgName(pkg)} 已卸载`, 'ok');
          await shell.refresh();
        } catch (e) {
          actBtn.disabled = false;
          actBtn.textContent = isEn() ? 'Uninstall' : '卸载';
          const hint = formatApiErr(e);
          statusNote.textContent = hint;
          shell.toast(hint, 'er');
        }
        return;
      }
      actBtn.textContent = isEn() ? 'Downloading & verifying…' : '正在下载并校验…';
      try {
        const resp = await fetch(pkgUrl, { cache: 'no-store' });
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        const bytes = new Uint8Array(await resp.arrayBuffer());
        if (pkg.sha256 && pkg.sha256 !== 'demo-computed-at-serve' && sha256Hex(bytes) !== pkg.sha256) throw new Error('安装包完整性校验失败');
        actBtn.textContent = isEn() ? 'Installing to camera…' : '正在安装并验签…';
        const instRes = await shell.api('/api/install', {
          method: 'POST',
          headers: { 'Content-Type': 'application/octet-stream', 'X-PB-Filename': encodeURIComponent(pkg.filename) },
          body: bytes,
        });
        let autoStarted = false;
        let needsReboot = Boolean(instRes?.needs_reboot || instRes?.restart_required || pkg.restart_required);
        try {
          const postCam = await shell.api('/api/status', { cache: 'no-store' });
          const liveApp = postCam?.apps?.find((a) => a.app_id === pkg.app_id);
          if (liveApp && !isNativeFwApp(liveApp)) {
            if (Number(liveApp.mode) !== 1) {
              actBtn.textContent = isEn() ? 'Enabling auto-start…' : '正在设为开机自启…';
              await postJson('/api/app/mode', { app_id: pkg.app_id, mode: 1 });
            }
            needsReboot = Boolean(needsReboot || liveApp.needs_reboot);
            if (!liveApp.running && !needsReboot) {
              actBtn.textContent = isEn() ? 'Starting…' : '正在自动启用…';
              await postJson('/api/app/start', { app_id: pkg.app_id });
              autoStarted = true;
            }
          }
        } catch (_) {}
        st.pendingAcceptance = [
          { name: pkgName(pkg), restart: needsReboot, checks: pkg.acceptance_checks || [] },
          ...st.pendingAcceptance.filter((x) => x.name !== pkgName(pkg)),
        ];
        pkg.install_count = (pkg.install_count || 0) + 1;
        modalDlg.close();
        shell.toast(`${pkgName(pkg)} (v${pkg.version}) ` + (autoStarted
          ? (isEn() ? 'installed, auto-start enabled & running' : '已安装并自动启用（默认开机自启）')
          : needsReboot
            ? (isEn() ? 'installed & set to auto-start (cold reboot to activate)' : '已安装并设为开机自启（冷重启后生效）')
            : (isEn() ? 'installed' : '安装成功')), 'ok');
        await shell.refresh();
      } catch (e) {
        actBtn.disabled = false;
        actBtn.textContent = isEn() ? 'Retry' : '重试安装';
        const messages = isEn()
          ? { base_capability_missing: 'The camera does not meet this package’s declared prerequisites.',
              execution_capability_unsupported: 'This PowerBox version cannot execute a capability declared by the package.' }
          : { base_capability_missing: '相机当前缺少此功能包声明的安装前提（如 PB 1.0.13 或 FL23）。',
              execution_capability_unsupported: '当前 PowerBox 底座不支持此包声明的执行能力。' };
        const msg = messages[e.message] || ('安装失败：' + formatApiErr(e));
        statusNote.textContent = msg;
        shell.toast(msg, 'er');
      }
    },
  }, shell.guest ? (isEn()?'Connect camera':'连接相机') : unavailable ? unavailableText :
    flIssue ? (isEn() ? 'Install FL23 first' : '需先安装 FL23') :
    isUp ? `升级至 v${pkg.version}` : isLat ? (isEn() ? 'Uninstall' : '卸载') : (isEn() ? 'Install' : '安装'));

  modalDlg.textContent = '';
  append(modalDlg,
    h('div', { class: 'dlg-hd' },
      h('strong', { id: 'pb-modal-t' }, pkgName(pkg)),
      h('span', { class: 'tag ' + (isUp ? 'ac' : isLat ? 'ok' : '') },
        isUp ? `可升级 v${pkg.version}` : isLat ? `已装 v${pkg.version}` : `v${pkg.version}`),
    ),
    h('div', { class: 'dlg-bd' },
      h('div', { class: 'row sp', style: { marginBottom: '10px' } },
        h('span', { class: 'mut mono' }, `${pkg.app_id} · ${compatText(pkg.compatibility || shell.fmtBytes(pkg.bytes))}`),
        h('div', { class: 'row', style: { gap: '5px' } },
          pkg.restart_required && h('span', { class: 'tag wn' }, isEn() ? 'Cold reboot to activate' : '安装后需冷重启'),
          pkg.hot_stop && h('span', { class: 'tag ok' }, isEn() ? 'Hot start/stop' : '支持热启停'),
        ),
      ),
      h('p', { style: { margin: '0 0 12px', color: 'var(--tx)' } }, (isEn() && pkg.tagline_en) ? pkg.tagline_en : pkg.tagline),
      needsFl23 && h('p', { class: 'mut', style: { margin: '0 0 10px' } }, isEn() ? 'Requires: FL23 1.6.9 or 1.6.10 installed and running (cold reboot after installing FL23).' : '安装依赖：需先安装「FL23 1.6.9 或 1.6.10」并冷重启相机使其正常运行。'),
      pkg.highlights?.length > 0 && h('strong', { style: { fontSize: '12px' } }, isEn() ? 'Notes & Highlights' : '功能与注意事项'),
      h('ul', { class: 'pb-ul' }, ...(pkg.highlights || []).map((x) => h('li', {}, x))),
      pkg.asset_spec && h('div', { class: 'code', style: { marginBottom: '12px' } }, `资源目录：${pkg.asset_spec.target_dir}\n${pkg.asset_spec.hint}`),
      pkg.acceptance_checks?.length > 0 && h('strong', { style: { fontSize: '12px' } }, isEn() ? 'Manual Acceptance Checklist' : '安装后机内验收清单'),
      h('ul', { class: 'pb-ul', style: { marginBottom: 0 } }, ...(pkg.acceptance_checks || []).map((x) => h('li', {}, x))),
      statusNote,
    ),
    h('div', { class: 'dlg-ft' }, h('button', { type: 'button', class: 'bt', onClick: () => modalDlg.close() }, s.close), actBtn),
  );
  modalDlg.showModal();
}

function openAudioTrim(source, existing = null) {
  stopAudio();
  const duration = source.buffer.duration;
  let start = existing?._trim?.start || 0;
  let end = existing?._trim?.end || Math.min(2, duration);
  let drag = null, busy = false, previewing = false;
  const canvas = h('canvas', { class: 'pb-wave', 'aria-label': '原音频波形' });
  const selection = h('div', { class: 'pb-trim-selection' }, h('span', {}), h('span', {}));
  const timeline = h('div', { class: 'pb-trim-timeline' }, canvas, selection);
  const startInput = h('input', { type: 'number', class: 'inp mono', id: 'pb-trim-start', min: 0, max: duration - 0.01, step: 0.001 });
  const endInput = h('input', { type: 'number', class: 'inp mono', id: 'pb-trim-end', min: 0.01, max: duration, step: 0.001 });
  const nameInput = h('input', { type: 'text', class: 'inp', id: 'pb-trim-name', value: existing?.title || source.name, maxLength: 60 });
  const time = h('p', { class: 'mut mono', id: 'pb-trim-duration', role: 'status' });
  const error = h('p', { class: 'mut pb-slot-status', role: 'status' });
  const update = () => {
    startInput.value = start.toFixed(3); endInput.value = end.toFixed(3);
    selection.style.left = (start / duration * 100) + '%';
    selection.style.width = ((end - start) / duration * 100) + '%';
    time.textContent = `${start.toFixed(3)} – ${end.toFixed(3)} s · ${Math.round((end - start) * 1000)} ms / 2000 ms`;
  };
  const setRange = (nextStart, nextEnd) => {
    if (busy || !Number.isFinite(nextStart) || !Number.isFinite(nextEnd)) return update();
    stopAudio(); previewing = false; preview.textContent = isEn() ? '▶ Preview Clip' : '▶ 试听片段';
    start = Math.max(0, Math.min(duration - 0.01, nextStart));
    end = Math.min(duration, start + 2, Math.max(start + 0.01, nextEnd));
    error.textContent = ''; update();
  };
  startInput.addEventListener('change', () => { const next = Math.max(0, Math.min(duration - 0.01, Number(startInput.value))); setRange(next, Math.min(duration, next + end - start)); });
  endInput.addEventListener('change', () => {
    const value = Number(endInput.value);
    setRange(Math.max(0, value - 2, Math.min(start, value - 0.01)), value);
  });
  const position = event => Math.max(0, Math.min(duration, (event.clientX - timeline.getBoundingClientRect().left) / timeline.getBoundingClientRect().width * duration));
  timeline.addEventListener('pointerdown', event => {
    if (busy) return;
    const value = position(event), tolerance = 12 / timeline.clientWidth * duration;
    const kind = Math.abs(value - start) < tolerance ? 'start' : Math.abs(value - end) < tolerance ? 'end' : 'move';
    drag = { kind, offset: value >= start && value <= end ? value - start : 0, length: end - start };
    timeline.setPointerCapture(event.pointerId);
    if (kind === 'move') setRange(Math.max(0, Math.min(duration - drag.length, value - drag.offset)), Math.min(duration, value - drag.offset + drag.length));
  });
  timeline.addEventListener('pointermove', event => {
    if (!drag || busy) return;
    const value = position(event);
    if (drag.kind === 'start') setRange(Math.max(end - 2, Math.min(end - 0.01, value)), end);
    else if (drag.kind === 'end') setRange(start, Math.min(start + 2, Math.max(start + 0.01, value)));
    else {
      const next = Math.max(0, Math.min(duration - drag.length, value - drag.offset));
      setRange(next, next + drag.length);
    }
  });
  timeline.addEventListener('pointerup', () => { drag = null; });
  timeline.addEventListener('pointercancel', () => { drag = null; });
  const preview = h('button', { type: 'button', class: 'bt', id: 'pb-trim-preview', onClick: async () => {
    if (previewing) { stopAudio(); previewing = false; preview.textContent = isEn() ? '▶ Preview Clip' : '▶ 试听片段'; return; }
    preview.disabled = true;
    try {
      const wav = await renderAudioClip(source, start, end);
      if (!modalDlg.open) return;
      playWav(wav); previewing = true;
      preview.textContent = isEn() ? '■ Stop' : '■ 停止试听';
      if (audioSrc) audioSrc.onended = () => { previewing = false; preview.textContent = isEn() ? '▶ Preview Clip' : '▶ 试听片段'; };
      error.textContent = isEn() ? 'Playing selected clip.' : '正在试听所选片段。';
    } catch (e) { error.textContent = e.message; }
    finally { preview.disabled = false; }
  } }, isEn() ? '▶ Preview Clip' : '▶ 试听片段');
  const save = h('button', { type: 'button', class: 'bt pri', id: 'pb-trim-save', onClick: async () => {
    if (busy) return;
    busy = true; save.disabled = true; preview.disabled = true;
    try {
      const wav = await renderAudioClip(source, start, end);
      const title = nameInput.value.trim() || source.name;
      const sound = { sound_id: existing?.sound_id || 'mine-' + Date.now(), title,
        subtitle: `本地裁剪 · ${wav.durMs} ms`, author: isEn() ? 'My Audio' : '我的音频',
        tags: ['本地'], personal: true, is_official: false, duration_ms: wav.durMs,
        install_count: 0, favorite_count: 0, created_at: new Date().toISOString(),
        _wav: wav, _source: source, _trim: { start, end } };
      if (existing) Object.assign(existing, sound); else st.personalSounds.unshift(sound);
      st.soundCat = 'mine'; soundPager.reset(); modalDlg.close();
      shell.toast(`已保存「${title}」· ${wav.durMs} ms`, 'ok'); shell.rerender();
    } catch (e) { error.textContent = e.message; }
    finally { busy = false; save.disabled = false; preview.disabled = false; }
  } }, isEn() ? 'Save & Import' : '保存并导入');
  modalDlg.textContent = '';
  append(modalDlg,
    h('div', { class: 'dlg-hd' }, h('strong', { id: 'pb-modal-t' }, isEn() ? 'Trim Shutter Sound' : '裁剪快门声'), h('span', { class: 'tag' }, `${duration.toFixed(2)} s`)),
    h('div', { class: 'dlg-bd' },
      h('p', { class: 'mut' }, isEn() ? 'Drag the window or its edges. Select 10–2000 ms.' : '拖动选区或两侧边缘，选择 10 毫秒至 2 秒片段。'),
      timeline,
      h('div', { class: 'pb-trim-fields' },
        h('label', {}, isEn() ? 'Start (s)' : '起点（秒）', startInput),
        h('label', {}, isEn() ? 'End (s)' : '终点（秒）', endInput)),
      time, h('label', { class: 'pb-field' }, isEn() ? 'Name' : '音频名称', nameInput), error,
      h('p', { class: 'mut' }, isEn() ? 'Converted locally to 24 kHz / 16-bit mono WAV.' : '在本地转换为 24 kHz / 16-bit 单声道 WAV。')),
    h('div', { class: 'dlg-ft' }, preview, h('button', { type: 'button', class: 'bt', onClick: () => { if (!busy) modalDlg.close(); } }, m().cancel), save));
  const preventBusyClose = event => { if (busy) event.preventDefault(); };
  modalDlg.addEventListener('cancel', preventBusyClose);
  modalDlg.addEventListener('close', () => { stopAudio(); modalDlg.removeEventListener('cancel', preventBusyClose); }, { once: true });
  modalDlg.showModal(); update();
  const peaks = new Int16Array(1200);
  for (let channel = 0; channel < source.buffer.numberOfChannels; channel++) {
    const data = source.buffer.getChannelData(channel);
    for (let bin = 0; bin < peaks.length; bin++) {
      let peak = peaks[bin] / 32767;
      for (let i = Math.floor(bin * data.length / peaks.length); i < Math.ceil((bin + 1) * data.length / peaks.length); i++) peak = Math.max(peak, Math.abs(data[i]));
      peaks[bin] = Math.min(32767, Math.round(peak * 32767));
    }
  }
  drawWave(canvas, peaks);
}

function openSlotModal(slot) {
  const app = installedMap().get('com.powerbox.custom_sound');
  const current = app?.assets?.find(asset => asset.slot === slot);
  const label = String(slot).padStart(2, '0');
  st.selectedSlot = slot;
  stopAudio();
  modalDlg.textContent = '';
  const canvas = h('canvas', { class: 'pb-wave', 'aria-label': '槽位音频波形', hidden: true });
  const status = h('p', { class: 'mut pb-slot-status', role: 'status' },
    current ? `${current.duration_ms} ms · ${shell.fmtBytes(current.bytes)}` : (isEn() ? 'This slot is empty.' : '此槽位为空。'));
  let slotWav = null, active = true;
  const loading = new AbortController();
  const preview = h('button', { type: 'button', class: 'bt', disabled: true, onClick: () => {
    if (!active || !slotWav) return;
    playWav(slotWav);
    status.textContent = isEn() ? 'Playing the audio stored on this camera.' : '正在试听相机中保存的音频。';
  } }, isEn() ? '▶ Preview' : '▶ 试听');
  let deleting = false;
  const remove = h('button', { type: 'button', class: 'bt er', disabled: !current, onClick: async () => {
    if (deleting) return;
    deleting = true;
    remove.disabled = true;
    try {
      const ok = await shell.confirm(
        isEn() ? `Delete slot ${label} audio?` : `删除槽 ${label} 的音频？`,
        current.name,
        isEn() ? 'Delete Audio' : '删除音频', true,
      );
      if (!ok) return;
      await shell.api('/api/app/asset/delete', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ app_id: 'com.powerbox.custom_sound', slot }),
      });
      modalDlg.close();
      shell.toast(isEn() ? 'Audio deleted. Power-cycle camera to apply.' : '音频已删除，断电重启相机后生效。', 'ok');
      await shell.refresh();
    } catch (error) { status.textContent = error.message; }
    finally { deleting = false; remove.disabled = false; }
  } }, isEn() ? 'Delete Audio' : '删除音频');
  append(modalDlg,
    h('div', { class: 'dlg-hd' }, h('strong', { id: 'pb-modal-t' }, `${isEn() ? 'Slot' : '槽'} ${label}`)),
    h('div', { class: 'dlg-bd' },
      h('strong', {}, current?.name || (isEn() ? 'Empty slot' : '空槽位')),
      status, canvas, h('div', { class: 'pb-slot-actions' }, preview, remove)),
    h('div', { class: 'dlg-ft' },
      h('button', { type: 'button', class: 'bt', onClick: () => modalDlg.close() }, m().close),
      h('button', { type: 'button', class: 'bt pri', onClick: () => {
        modalDlg.close();
        shell.toast(isEn() ? `Select a sound to write to slot ${label}.` : `已选槽 ${label}，在下方选择要写入的声音。`);
      } }, isEn() ? 'Choose Sound' : '选择声音')),
  );
  modalDlg.addEventListener('close', () => { active = false; loading.abort(); stopAudio(); }, { once: true });
  modalDlg.showModal();
  if (current) {
    canvas.hidden = false; canvas.setAttribute('aria-busy', 'true'); drawWave(canvas, []);
    status.textContent = isEn() ? 'Loading slot audio…' : '正在读取槽位音频…';
    shell.api(`/api/app/asset?app_id=com.powerbox.custom_sound&slot=${slot}`, { responseType: 'bytes', signal: loading.signal })
      .then(bytes => {
        if (!active) return;
        if (!(bytes instanceof Uint8Array)) throw new Error('需要支持槽位试听的 PowerBox 核心');
        const wav = parseWav24kBytes(bytes, current.name);
        if (!wav) throw new Error('无法读取槽位音频');
        slotWav = wav; drawWave(canvas, wav.pcm); canvas.setAttribute('aria-busy', 'false');
        status.textContent = `${wav.durMs} ms · ${shell.fmtBytes(wav.bytes.length)}`;
        preview.disabled = false;
      }).catch(error => {
        if (!active) return;
        canvas.hidden = true; canvas.setAttribute('aria-busy', 'false'); status.textContent = error.message;
      });
  }
}

async function openSoundInstallModal(sound) {
  if (shell.guest) return shell.requireCamera();
  const s = m(), csApp = installedMap().get('com.powerbox.custom_sound');
  if (!csApp) return shell.toast(s.sndNeedMod, 'wn');
  let wav;
  try { wav = await ensureSoundWav(sound); }
  catch (_) { return shell.toast(isEn() ? 'Unable to download or verify audio' : '音频下载或校验失败', 'er'); }
  let targetSlot = st.selectedSlot || 1;
  const bySlot = new Map((csApp.assets || []).map((x) => [x.slot, x]));
  const nameInp = h('input', {
    type: 'text', class: 'inp', style: { width: '100%' },
    value: sndTitle(sound).replace(/\.wav$/i, ''),
    placeholder: isEn() ? 'Camera slot label (no .wav needed)' : '写入相机槽位名称（支持中英文，无需 .wav）',
  });
  const canvas = h('canvas', { class: 'pb-wave', 'aria-label': '音频波形' });

  const drawModal = () => {
    modalDlg.textContent = '';
    const writeBtn = h('button', {
      type: 'button', class: 'bt pri',
      onClick: async () => {
        const cleanName = (nameInp.value.trim() || sndTitle(sound)).replace(/\.wav$/i, '').trim() || ('slot' + targetSlot);
        writeBtn.disabled = true;
        try {
          await shell.api(`/api/app/asset?app_id=com.powerbox.custom_sound&slot=${targetSlot}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/octet-stream', 'X-PB-Filename': encodeURIComponent(cleanName) },
            body: wav.bytes,
          });
          if (!sound.community) sound.install_count = (sound.install_count || 0) + 1;
          else void reportSoundInstall(sound);
          st.selectedSlot = targetSlot;
          modalDlg.close();
          shell.toast(`已写入「${cleanName}」至槽 ${String(targetSlot).padStart(2, '0')}（断电重启相机后生效）`, 'ok');
          await shell.refresh();
        } catch (e) { writeBtn.disabled = false; shell.toast('写入失败：' + e.message, 'er'); }
      },
    }, `${isEn() ? 'Write to Slot' : '写入槽'} ${String(targetSlot).padStart(2, '0')} →`);

    append(modalDlg,
      h('div', { class: 'dlg-hd' },
        h('strong', { id: 'pb-modal-t' }, `${isEn() ? 'Write Shutter Sound' : '写入相机快门声槽位'} · ${sndTitle(sound)}`),
        h('span', { class: 'tag mono' }, `${wav.durMs} ms · ${shell.fmtBytes(wav.bytes.length)}`),
      ),
      h('div', { class: 'dlg-bd' },
        h('div', { class: 'row sp', style: { marginBottom: '6px' } },
          h('span', { class: 'mut' }, isEn() ? 'Waveform preview (24kHz / 16-bit / Mono)' : '波形预览（24000 Hz · 16-bit · 单声道）'),
          h('button', { type: 'button', class: 'bt sm', onClick: () => playWav(wav) }, isEn() ? '▶ Audition' : '▶ 试听波形'),
        ),
        canvas,
        h('div', { style: { marginBottom: '12px' } },
          h('div', { class: 'mut', style: { marginBottom: '5px' } }, isEn() ? 'Camera Slot Label' : '写入相机槽位名称'),
          nameInp,
        ),
        h('div', { class: 'mut', style: { marginBottom: '6px' } }, isEn() ? 'Select Target Slot (01–10)' : '选择目标槽位（01–10，橙框为当前目标）'),
        h('div', { class: 'pb-slot-grid' },
          ...Array.from({ length: 10 }, (_, idx) => {
            const sl = idx + 1, cur = bySlot.get(sl);
            return h('button', {
              type: 'button', class: 'pb-slot', 'data-sel': targetSlot === sl ? '1' : '0',
              onClick: () => { targetSlot = sl; drawModal(); },
            },
              h('div', { class: 'row sp' },
                h('strong', { class: 'mono' }, String(sl).padStart(2, '0')),
                h('span', { class: 'tag ' + (cur ? 'ok' : '') }, cur ? cur.duration_ms + 'ms' : (isEn() ? 'Empty' : '空')),
              ),
              h('span', { class: 'mut', style: { overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' } }, cur ? cur.name : (isEn() ? 'Select' : '点击选中')),
            );
          }),
        ),
      ),
      h('div', { class: 'dlg-ft' }, h('button', { type: 'button', class: 'bt', onClick: () => modalDlg.close() }, s.cancel), writeBtn),
    );
    requestAnimationFrame(() => drawWave(canvas, wav.pcm));
  };
  drawModal();
  modalDlg.showModal();
}

function readSoundUploads() {
  try {
    const value = JSON.parse(localStorage.getItem('pb_sound_uploads') || '{}');
    return value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  } catch (_) { return {}; }
}
function saveSoundUploads(uploads) { localStorage.setItem('pb_sound_uploads', JSON.stringify(uploads)); }
function randomHex(length) {
  return Array.from(crypto.getRandomValues(new Uint8Array(length)), byte => byte.toString(16).padStart(2, '0')).join('');
}
function randomUuid() {
  const bytes = crypto.getRandomValues(new Uint8Array(16)); bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`;
}
function getMarketInstallationId() {
  try {
    let id = localStorage.getItem('pb_sound_installation');
    if (!id || !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(id)) {
      id = randomUuid();
      localStorage.setItem('pb_sound_installation', id);
    }
    return id;
  } catch (_) { return randomUuid(); }
}
async function reportSoundInstall(sound) {
  if (window.pbReports?.enabled()===false || shell.guest || !sound?.community || !sound.sound_id || !st.catalog?.shutter_sound_api) return;
  try {
    const res = await soundMarketRequest(`/v1/shutter-sounds/${encodeURIComponent(sound.sound_id)}/install`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ schema_version: 1, event_id: randomUuid(), installation_id: getMarketInstallationId() }),
    });
    if (typeof res?.install_count === 'number' && Number.isSafeInteger(res.install_count)) {
      sound.install_count = res.install_count;
      if (st.activeTab === 'sounds') shell.rerender();
    }
  } catch (_) {}
}
async function reportSoundFavorite(sound, favorited) {
  if (shell.guest || !sound?.community || !sound.sound_id || !st.catalog?.shutter_sound_api) return;
  try {
    const res = await soundMarketRequest(`/v1/shutter-sounds/${encodeURIComponent(sound.sound_id)}/favorite`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ schema_version: 1, installation_id: getMarketInstallationId(), favorited: Boolean(favorited) }),
    });
    if (typeof res?.favorite_count === 'number' && Number.isSafeInteger(res.favorite_count)) {
      sound.favorite_count = res.favorite_count;
      if (st.activeTab === 'sounds') shell.rerender();
    }
  } catch (_) {}
}
async function soundMarketRequest(path, options = {}) {
  const origin = new URL(st.catalog?.shutter_sound_api || '');
  if (origin.protocol !== 'https:' || origin.username || origin.password || origin.pathname !== '/' || origin.search || origin.hash) throw new Error('市场地址无效');
  const response = await fetch(new URL(path, origin), { ...options, credentials: 'omit', redirect: 'error', cache: 'no-store', signal: AbortSignal.timeout(20000) });
  let body = {}; try { body = await response.json(); } catch (_) {}
  if (!response.ok) {
    const code = typeof body.error?.code === 'string' ? body.error.code : typeof body.error === 'string' ? body.error : String(response.status);
    const messages = { duplicate_audio: '市场中已有完全相同的音频，无需重复分享。', rate_limited: '上传频率较高，请稍后再试。', invalid_title: '请调整音频名称。', silent_wav: '片段没有声音，请重新裁剪。' };
    const error = new Error(messages[code] || `请求未完成（${String(code || response.status)}）`);
    error.httpStatus = response.status;
    throw error;
  }
  return body;
}
function openShareModal(preselected = null, retry = null) {
  if (shell.guest) return shell.requireCamera();
  if (!st.catalog?.shutter_sound_api) return shell.toast('当前未连接社区市场', 'wn');
  const sound = preselected;
  if (!retry && (!sound || !st.personalSounds.includes(sound) || sound.sharedId)) return shell.toast('请先导入并裁剪音频，再从音频卡片上传。', 'wn');
  const initial = retry?.payload;
  const title = h('input', { type: 'text', class: 'inp', id: 'pb-share-title', maxLength: 60, value: initial?.title || sound?.title || '', disabled: Boolean(retry) });
  const author = h('input', { type: 'text', class: 'inp', id: 'pb-share-author', maxLength: 40, value: initial?.author || '', disabled: Boolean(retry) });
  const description = h('input', { type: 'text', class: 'inp', id: 'pb-share-description', maxLength: 200, value: initial?.description || '', disabled: Boolean(retry) });
  const tags = h('input', { type: 'text', class: 'inp', id: 'pb-share-tags', placeholder: '机械，电子，趣味', value: initial?.tags?.join('，') || '', disabled: Boolean(retry) });
  const status = h('p', { class: 'mut pb-slot-status', role: 'status' });
  let busy = false;
  const publish = h('button', { type: 'button', class: 'bt pri', id: 'pb-share-publish', disabled: !title.value.trim(), onClick: async () => {
    if (busy || !title.value.trim()) return;
    busy = true; publish.disabled = true; publish.textContent = '上传中…';
    try {
      const uploads = readSoundUploads();
      let draft = retry || Object.values(uploads).find(item => item.status === 'pending' && item.source_id === sound?.sound_id);
      if (!draft) {
        if (!sound) throw new Error('请先导入并裁剪音频');
        if (!title.value.trim()) throw new Error('请填写音频名称');
        const wav = await ensureSoundWav(sound);
        let installation = localStorage.getItem('pb_sound_installation');
        if (!installation) { installation = randomUuid(); localStorage.setItem('pb_sound_installation', installation); }
        let binary = ''; for (const byte of wav.bytes) binary += String.fromCharCode(byte);
        draft = { status: 'pending', source_id: sound.sound_id, delete_token: randomHex(32),
          payload: { schema_version: 1, sound_id: randomUuid(), installation_id: installation, consent_version: 'shutter-sound-share-v1',
            title: title.value.trim(), description: description.value.trim(), author: author.value.trim(),
            tags: [...new Set(tags.value.split(/[,，]/).map(tag => tag.trim()).filter(Boolean))].slice(0,8), license: 'CC0-1.0', wav_base64: btoa(binary) } };
        uploads[draft.payload.sound_id] = draft;
        saveSoundUploads(uploads);
      }
      status.textContent = isEn() ? 'Uploading…' : '正在上传…';
      const item = await soundMarketRequest('/v1/shutter-sounds', { method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Delete-Token': draft.delete_token }, body: JSON.stringify(draft.payload) });
      if (item.sound_id !== draft.payload.sound_id) throw new Error('上传结果待确认，可使用原凭证重试');
      uploads[item.sound_id] = { status: 'published', title: item.title, delete_token: draft.delete_token, source_id: draft.source_id };
      saveSoundUploads(uploads);
      if (sound) sound.sharedId = item.sound_id;
      modalDlg.close(); await ensureSoundCatalog(true); st.soundCat = 'mine'; shell.rerender();
      shell.toast(isEn() ? 'Published to the shared sound market.' : '已分享到社区快门声市场。', 'ok');
    } catch (error) {
      if ([400,403,409,413,415,422].includes(error.httpStatus)) {
        const uploads = readSoundUploads();
        for (const [id, draft] of Object.entries(uploads)) if (draft.status === 'pending' && (draft.source_id === sound?.sound_id || id === retry?.payload?.sound_id)) delete uploads[id];
        saveSoundUploads(uploads);
        status.textContent = error.message;
      } else status.textContent = error.message + ' 上传凭证已保留，可重试确认。';
    }
    finally { busy = false; publish.disabled = !title.value.trim(); publish.textContent = retry ? '重试上传' : '上传'; }
  } }, retry ? '重试上传' : '上传');
  title.addEventListener('input', () => { publish.disabled = busy || !title.value.trim(); });
  modalDlg.textContent = '';
  append(modalDlg,
    h('div', { class: 'dlg-hd' }, h('strong', { id: 'pb-modal-t' }, isEn() ? 'Upload Shutter Sound' : '上传快门声')),
    h('div', { class: 'dlg-bd pb-share-fields' },
      h('p', { class: 'mut' }, `${sound?.title || initial?.title || ''}${sound ? ' · ' + sound.duration_ms + ' ms' : ''}`),
      h('p', { class: 'mut' }, '上传后将在社区快门声市场公开展示。'),
      h('label', { class: 'pb-field' }, '名称', title), h('label', { class: 'pb-field' }, '作者（选填）', author),
      h('label', { class: 'pb-field' }, '简介（选填）', description), h('label', { class: 'pb-field' }, '标签（逗号分隔，最多 8 个）', tags),
      h('p', { class: 'mut' }, '撤回凭证保存在当前地址的浏览器数据中，清除数据后将无法自行撤回。'), status),
    h('div', { class: 'dlg-ft' }, h('button', { type: 'button', class: 'bt', onClick: () => { if (!busy) modalDlg.close(); } }, m().cancel), publish));
  const preventBusyClose = event => { if (busy) event.preventDefault(); };
  modalDlg.addEventListener('cancel', preventBusyClose);
  modalDlg.addEventListener('close', () => modalDlg.removeEventListener('cancel', preventBusyClose), { once: true });
  modalDlg.showModal();
}
async function withdrawSound(sound, button) {
  if (shell.guest) return shell.requireCamera();
  const uploads = readSoundUploads(), owned = uploads[sound.sound_id];
  if (!owned?.delete_token) return;
  button.disabled = true;
  try {
    if (!await shell.confirm('撤回分享？', `「${sndTitle(sound)}」将从社区市场下架，已写入相机的音频保留。`, '撤回分享', true)) return;
    await soundMarketRequest('/v1/shutter-sounds/' + sound.sound_id, { method: 'DELETE', headers: { 'X-Delete-Token': owned.delete_token } });
    delete uploads[sound.sound_id]; saveSoundUploads(uploads);
    const local = st.personalSounds.find(item => item.sharedId === sound.sound_id); if (local) delete local.sharedId;
    await ensureSoundCatalog(true); shell.rerender(); shell.toast('已撤回分享。', 'ok');
  } catch (error) { shell.toast(error.message, 'er'); }
  finally { button.disabled = false; }
}

function marketToolbar({ categories, selected, onCategory, sort, onSort, query, onQuery, placeholder, count, kind, counts = {}, sorts = m().sorts }) {
  const s = m();
  const search = h('input', { id: 'pb-market-search', type: 'search', class: 'inp pb-market-search',
    placeholder, 'aria-label': placeholder, value: query });
  const updateSearch = () => {
    if (!search.isConnected) return;
    const focused = document.activeElement === search;
    const start = search.selectionStart, end = search.selectionEnd;
    onQuery(search.value);
    shell.rerender();
    const replacement = document.getElementById('pb-market-search');
    if (focused && replacement) {
      replacement.focus({ preventScroll: true });
      if (start !== null && end !== null) replacement.setSelectionRange(start, end);
    }
  };
  search.addEventListener('input', event => { if (!event.isComposing) updateSearch(); });
  search.addEventListener('compositionend', updateSearch);
  return h('div', { class: 'pb-bar-pad pb-market-toolbar' },
    h('div', { class: 'pb-chips', role: 'group', 'aria-label': isEn() ? 'Filter' : '筛选分类' },
      ...categories.map(([value, label]) => h('button', { type: 'button', class: 'pb-chip',
        'aria-pressed': String(selected === value), onClick: () => { onCategory(value); shell.rerender(); } }, label,
        counts[value] > 0 && h('span', { class: 'tag ac' }, String(counts[value]))))),
    h('div', { class: 'pb-market-tools' },
      selectMenu({ id: 'pb-market-sort', label: isEn() ? 'Sort by' : '排序方式', value: sort, options: sorts,
        onChange: value => { onSort(value); shell.rerender(); } }),
      search,
      h('span', { class: 'pb-result-count mut mono', role: 'status', 'aria-live': 'polite' },
        isEn() ? `${count} items` : `${count} 个${kind}`),
      h('button', { type: 'button', class: 'bt', onClick: async event => {
        const button = event.currentTarget;
        button.disabled = true; button.textContent = isEn() ? 'Refreshing…' : '刷新中…';
        try { await loadCatalogs(); shell.rerender(); shell.toast(isEn() ? 'Catalog refreshed.' : '目录已刷新。', 'ok'); }
        catch (error) { shell.toast(error.message, 'er'); }
        finally { button.disabled = false; button.textContent = s.refresh; }
      } }, s.refresh)));
}

function hexToBytes(hex) {
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  return out;
}

function packConfirmTrial(generation, versionCode, prevShaHex, candShaHex) {
  const buf = new Uint8Array(80);
  const dv = new DataView(buf.buffer);
  dv.setBigUint64(0, BigInt(generation), true);
  dv.setBigUint64(8, BigInt(versionCode), true);
  buf.set(hexToBytes(prevShaHex), 16);
  buf.set(hexToBytes(candShaHex), 48);
  return buf;
}

function openCoreUpgradeModal(cu) {
  const cam = shell.getStatus();
  const guardedInstalled = cam?.core_version === '1.0.13'
    ? (cam.apps || []).filter((a) => isNativeFwApp(a))
    : [];
  const blockMsg = guardedInstalled.length
    ? `当前核心 1.0.13 受保护策略限制，升级前需先临时卸载：${guardedInstalled.map((a) => a.display_name || a.app_id).join('、')}（升级确认 ${cu.version} 后可重新安装；升级到 1.0.14 后未来再升核心不再需要卸载）。`
    : (cam?.safe_mode ? '当前处于安全模式，请正常重启后再升级核心。' : null);
  const note = h('p', { role: 'status', class: 'mut', style: blockMsg ? { color: 'var(--wn)' } : undefined },
    blockMsg || '双槽安全升级：先写入待试跑槽位并保持原核心不变；冷重启相机后，核心完成全部自检、菜单挂载且零报错将自动转正生效（若启动崩溃或异常则自动回退原核心）。');
  const close = h('button', { type: 'button', class: 'bt', onClick: () => modalDlg.close() }, m().close);
  const act = h('button', { type: 'button', class: 'bt pri', disabled: !!blockMsg },
    blockMsg ? '请先完成前置步骤' : `下载并预置 v${cu.version}`);
  act.onclick = async () => {
    if (act.disabled) return;
    act.disabled = close.disabled = true;
    try {
      const base = new URL(shell.getBootstrap().remote_ui_base);
      if (base.origin !== 'https://pb.susukele.com') throw Error('请使用 PowerBox 线上市场升级核心。');
      note.textContent = `正在下载并校验 PowerBox v${cu.version}…`;
      const res = await fetch(new URL('/' + cu.url.replace(/^\/+/, ''), base.origin), { cache: 'no-store', credentials: 'omit', redirect: 'error' });
      if (!res.ok) throw Error('核心包下载失败。');
      const bytes = new Uint8Array(await res.arrayBuffer());
      if (bytes.length !== cu.bytes || sha256Hex(bytes) !== cu.sha256) throw Error('核心包 SHA-256 校验不通过。');
      note.textContent = '正在写入待试跑核心槽位（不改原核心），请勿断电…';
      const reply = await shell.api('/api/install', {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream' },
        body: bytes,
      });
      if (reply?.ok !== true || reply.app_id !== 'com.powerbox.core' || reply.version_code !== cu.version_code) {
        throw Error('核心预置回执异常。');
      }
      const rb = await shell.api('/api/status', { cache: 'no-store' });
      if (rb?.pending_core_status !== 'staged' || rb?.pending_core_version !== cu.version) {
        throw Error('核心预置后回读状态不符。');
      }
      act.textContent = '已预置，请冷重启';
      note.textContent = `PowerBox v${cu.version} 已预置完成。请冷重启相机，开机完成自检与菜单挂载且零报错后将自动转正生效（若启动异常将自动回退原核心）。`;
      await shell.refresh().catch(() => {});
      if (shell.getStatus()?.cold_reboot_supported === 1) {
        act.textContent = '立即冷重启';
        act.disabled = false;
        act.onclick = () => triggerColdReboot(act, note);
      }
    } catch (e) {
      act.disabled = false;
      note.textContent = '升级失败：' + formatApiErr(e);
    } finally {
      close.disabled = false;
    }
  };
  modalDlg.replaceChildren(
    h('div', { class: 'dlg-hd' },
      h('strong', { id: 'pb-modal-t' }, `升级 PowerBox 核心 · v${cu.version}`),
      h('span', { class: 'tag wn' }, '双槽试跑'),
    ),
    h('div', { class: 'dlg-bd' },
      h('b', {}, `当前版本：v${cam?.core_version || '-'} → 目标版本：v${cu.version}`),
      cu.notes?.length > 0 && h('ul', { class: 'pb-ul' }, ...cu.notes.map((x) => h('li', {}, x))),
      note,
    ),
    h('div', { class: 'dlg-ft' }, close, act),
  );
  modalDlg.showModal();
}

async function triggerColdReboot(btn, noteEl) {
  if (shell.guest) return;
  if (btn?.dataset?.pbReload === '1') { location.reload(); return; }
  const cam = shell.getStatus?.();
  if (cam?.cold_reboot_supported !== 1) return shell.toast('当前核心版本不支持网页冷重启，请先升级至 PB 1.0.18。', 'wn');
  const ok = await shell.confirm(
    '确认冷重启相机',
    '请确认相机未在录像或读写存储卡。相机会保存设置并自动冷重启，约 15–25 秒后重新连接 Wi-Fi，无需取出电池。',
    '立即冷重启',
  );
  if (!ok) return;
  const prevText = btn?.textContent || '冷重启相机';
  if (btn) { btn.disabled = true; btn.textContent = '正在冷重启…'; }
  const setMsg = (t) => { if (noteEl) noteEl.textContent = t; };
  try {
    const res = await postJson('/api/system/reboot', {});
    if (!res?.ok) throw Error('冷重启请求未获确认。');
    setMsg('相机正在保存并冷重启，约 15–25 秒后自动回连，请勿断电…');
    shell.toast('已触发冷重启，约 15–25 秒后自动回连…', 'ok');
    await new Promise((r) => setTimeout(r, 6000));
    let seenOffline = false;
    for (let i = 0; i < 20; i++) {
      setMsg(`等待相机冷开机并回连 Wi-Fi（${6 + i * 2}s）…`);
      try {
        const probe = await fetch('/api/bootstrap', { cache: 'no-store' });
        if (probe.ok && (seenOffline || i >= 5)) {
          setMsg('相机已完成冷重启并重新上线，正在刷新页面…');
          shell.toast('相机冷重启完成！', 'ok');
          setTimeout(() => location.reload(), 600);
          return;
        }
      } catch (_) {
        seenOffline = true;
      }
      await new Promise((r) => setTimeout(r, 2000));
    }
    setMsg('冷重启已下发，请等待相机重新连回 Wi-Fi 后手动刷新页面。');
    if (btn) { btn.disabled = false; btn.textContent = '刷新页面'; btn.dataset.pbReload = '1'; }
  } catch (e) {
    const rsn = lastApiErr?.reason;
    const reasonMap = {
      4: '相机启动尚未完全就绪，请稍后再试。',
      5: '当前正在录像，已安全拒绝冷重启。',
      6: '电源管理通道未就绪，请稍后再试。',
      7: '存在未闭合的闪存写入事务，请核对后再试。',
      8: '冷重启已在进行中，请勿重复点击。',
    };
    const msg = reasonMap[rsn] || formatApiErr(e);
    setMsg('未能触发冷重启：' + msg);
    shell.toast('未能触发冷重启：' + msg, 'er');
    if (btn) { btn.disabled = false; btn.textContent = prevText; }
  }
}

function renderCoreUpdateBanner() {
  if (shell.guest) return null;
  const cu = st.catalog?.core_update, cam = shell.getStatus();
  if (!cu || !cam?.core_version) return null;
  const inTrial = cam.core_version === cu.version && cam.pending_core_status === 'staged';
  const stagedWaiting = cam.core_version !== cu.version && cam.pending_core_status === 'staged' && cam.pending_core_version === cu.version;
  const rolledBack = cam.core_version !== cu.version && cam.pending_core_status === 'rolled_back';
  const canUpgrade = Array.isArray(cu.min_from_versions) && cu.min_from_versions.includes(cam.core_version) &&
    (cam.pending_core_status === 'none' || rolledBack);
  if (!inTrial && !stagedWaiting && !canUpgrade) return null;

  if (inTrial) {
    return h('div', { style: { padding: '10px 16px', borderBottom: '1px solid var(--ln)' } },
      h('div', { class: 'pb-alert ok', style: { flexWrap: 'wrap', gap: '8px', alignItems: 'center', justifyContent: 'space-between' } },
        h('span', {}, `PowerBox v${cu.version} 正在双槽试跑中，请点击右侧按钮确认永久启用（未确认时下次重启将自动回退旧核心）。`),
        h('button', {
          type: 'button', class: 'bt sm pri',
          onClick: async (ev) => {
            const btn = ev.currentTarget;
            btn.disabled = true;
            btn.textContent = '确认中…';
            try {
              const tr = await shell.api('/api/core/trial', { cache: 'no-store' });
              if (!tr?.ok || tr.clean !== 1 || tr.active !== 2 || tr.pending_version !== cu.version_code || tr.pending_sha256 !== cu.runtime_sha256) {
                throw Error('当前试跑槽位状态或摘要不符，未确认。');
              }
              const body = packConfirmTrial(tr.generation, cu.version_code, tr.confirmed_sha256, tr.pending_sha256);
              const cf = await shell.api('/api/core/confirm-trial', {
                method: 'POST',
                headers: { 'Content-Type': 'application/octet-stream' },
                body,
              });
              if (!cf?.ok) throw Error('确认回执异常。');
              shell.toast(`PowerBox v${cu.version} 已确认永久生效！`, 'ok');
              await shell.refresh();
            } catch (e) {
              btn.disabled = false;
              btn.textContent = `确认永久启用 v${cu.version}`;
              shell.toast('确认失败：' + formatApiErr(e), 'er');
            }
          },
        }, `确认永久启用 v${cu.version}`),
      ),
    );
  }
  if (stagedWaiting) {
    const stgMsg = h('span', {}, isEn()
      ? `PowerBox v${cu.version} is staged. Cold reboot the camera. It will auto-confirm once boot self-checks pass (auto-rolls back on crash).`
      : `PowerBox v${cu.version} 已预置完成，请冷重启相机；开机完成全部自检、菜单挂载且零报错后将自动转正生效（启动异常自动回退）。`);
    const stgKids = [stgMsg];
    if (cam.cold_reboot_supported === 1) {
      stgKids.push(h('button', {
        type: 'button',
        class: 'bt sm pri',
        onClick: (ev) => triggerColdReboot(ev.currentTarget, stgMsg),
      }, isEn() ? 'Cold Reboot Now' : '立即冷重启'));
    }
    return h('div', { style: { padding: '10px 16px', borderBottom: '1px solid var(--ln)' } },
      h('div', { class: 'pb-alert wn', style: { flexWrap: 'wrap', gap: '8px', alignItems: 'center', justifyContent: 'space-between' } },
        ...stgKids,
      ),
    );
  }
  return h('div', { style: { padding: '10px 16px', borderBottom: '1px solid var(--ln)' } },
    h('div', { class: 'pb-alert wn', style: { flexWrap: 'wrap', gap: '8px', alignItems: 'center', justifyContent: 'space-between' } },
      h('span', {}, rolledBack
        ? (isEn()
          ? `Previous core trial (v${cam.failed_core_version || cu.version}) rolled back safely to v${cam.core_version}. Check Logs & Dev, then retry v${cu.version}.`
          : `上次核心试跑（v${cam.failed_core_version || cu.version}）已自动安全回退至 v${cam.core_version}（可先查看「日志与开发」核对开机记录）；确认正常后可重新升级 v${cu.version}。`)
        : (isEn()
          ? `PowerBox Core v${cu.version} available (current v${cam.core_version} · auto-confirms on clean boot, rolls back on crash).`
          : `发现新核心版本 PowerBox v${cu.version}（当前 v${cam.core_version} · ${cu.summary || '开机零报错自动转正、崩溃自动回退'}）。`)),
      h('button', { type: 'button', class: 'bt sm pri', onClick: () => openCoreUpgradeModal(cu) },
        rolledBack ? (isEn() ? `Retry v${cu.version}` : `重试升级 v${cu.version}`) : (isEn() ? `Upgrade Core v${cu.version}` : `升级核心 v${cu.version}`)),
    ),
  );
}

/* ---- Online Tab 1: 02 功能市场 (Unified Card Grammar + Generic Paginator) ---- */
function renderFeatureMarket(container) {
  const s = m(), inst = installedMap();
  if (!st.catalog && !st.catalogLoaded) {
    loadFeatureCatalog().then(() => { if (st.activeTab === 'features') shell.rerender(); });
    container.replaceChildren(
      h('div', { class: 'sec-hd' }, h('h2', {}, h('span', { class: 'dot ac' }), s.secFeatures)),
      h('p', { class: 'mut pb-lut-empty' }, isEn() ? 'Loading feature market…' : '正在加载功能市场…'),
    );
    return;
  }
  const pkgs = featurePackages(inst);
  const sched = !shell.guest && st.catalog?.schedule;
  const schedUp = sched && Number(sched.version) > Number(shell.getStatus()?.schedule_version || 0);
  const base = ((shell.getBootstrap() || {}).remote_ui_base || '').replace(/\/+$/, '');
  const q = st.search.trim().toLowerCase();

  const upgradableCnt = pkgs.filter((p) => { const c = inst.get(p.app_id); return c && Number(p.version_code) > Number(c.version_code); }).length;

  let list = pkgs.filter((p) => {
    const cur = inst.get(p.app_id);
    const up = cur && Number(p.version_code) > Number(cur.version_code);
    if (st.featFilter === 'installed' && (p.group ? !p.group.complete : !cur)) return false;
    if (st.featFilter === 'upgradable' && !up) return false;
    if (st.featFilter === 'favorites' && !st.featFavs.has(p.app_id)) return false;
    if (q && ![pkgName(p),p.tagline,p.tagline_en,p.app_id,...(p.highlights||[]),
      p.group ? '创意外观 自订 自定 编辑器 自定义lut' : ''].some(x=>x?.toLowerCase().includes(q))) return false;
    return true;
  });
  if (st.featSort === 'favorites') list.sort((a, b) => (b.favorite_count || 0) - (a.favorite_count || 0));
  else if (st.featSort === 'recent') list.sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')));
  else list.sort((a, b) => (b.install_count || 0) - (a.install_count || 0));

  const pg = featPager.slice(list);

  const toggleFeatFav = (pkg) => {
    if (st.featFavs.has(pkg.app_id)) { st.featFavs.delete(pkg.app_id); pkg.favorite_count = Math.max(0, (pkg.favorite_count || 1) - 1); }
    else { st.featFavs.add(pkg.app_id); pkg.favorite_count = (pkg.favorite_count || 0) + 1; }
    localStorage.setItem('pb_feat_favs', JSON.stringify([...st.featFavs]));
    shell.rerender();
  };

  container.textContent = '';
  append(container,
    h('div', { class: 'sec-hd' },
      h('h2', {}, h('span', { class: 'dot ac' }), `${s.secFeat} · v${st.catalog?.catalog_version || '-'}`),
      h('div', { class: 'row' },
        schedUp && h('button', {
          type: 'button', class: 'bt sm pri',
          onClick: async () => {
            const r = await fetch(base + '/' + sched.url.replace(/^\/+/, ''), { cache: 'no-store' });
            const bytes = new Uint8Array(await r.arrayBuffer());
            if (sched.sha256 && sha256Hex(bytes) !== sched.sha256) return shell.toast('调度表校验失败', 'er');
            await shell.api('/api/schedule', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream', 'X-PB-Filename': encodeURIComponent(sched.filename) }, body: bytes });
            shell.toast(`开机调度表已更新至 v${sched.version}`, 'ok');
            await shell.refresh();
          },
        }, isEn() ? `Sync Schedule v${sched.version}` : `更新调度表 v${sched.version}`),
      ),
    ),
    renderCoreUpdateBanner(),
    marketToolbar({ categories: s.featCats, selected: st.featFilter,
      onCategory: value => { st.featFilter = value; featPager.reset(); },
      sort: st.featSort, onSort: value => { st.featSort = value; featPager.reset(); },
      query: st.search, onQuery: value => { st.search = value; featPager.reset(); },
      placeholder: s.searchFeatPh, count: list.length, kind: isEn() ? 'features' : '功能', counts: { upgradable: upgradableCnt } }),
    pg.items.length === 0
      ? h('div', { style: { padding: '48px 16px', textAlign: 'center' } },
          h('p', { style: { margin: '0 0 6px', fontWeight: '700' } }, isEn() ? 'No matching features' : '暂无符合条件的功能'),
          h('p', { class: 'mut', style: { margin: 0 } }, isEn() ? 'Try switching filter tabs or clearing your search.' : '可切换上方筛选标签或清空搜索词查看全部功能。'),
        )
      : h('div', { class: 'pb-mkt-grid' },
          ...pg.items.map((pkg) => {
            const cur = inst.get(pkg.app_id);
            const up = cur && Number(pkg.version_code) > Number(cur.version_code);
            const fav = st.featFavs.has(pkg.app_id);
            const author = pkgAuthor(pkg);
            const tagline = pkgTagline(pkg);
            const groupStatus = pkg.group && lutGroupStatus(pkg.group);
            const statusTag = groupStatus ? h('span',{class:'tag '+(pkg.group.ready?'ok':'wn')},groupStatus)
              : up ? h('span', { class: 'tag ac' }, isEn() ? `v${pkg.version} Ready` : `可升级 v${pkg.version}`)
              : cur ? h('span', { class: 'tag ok' }, isEn() ? 'Installed' : '已安装')
              : (pkg.is_official ? h('span', { class: 'tag' }, isEn() ? 'Official' : '官方') : null);

            return h('article', { class: 'pb-mkt-card' },
              h('div', { class: 'pb-mkt-top' },
                h('div', { class: 'pb-mkt-info' },
                  h('div', { class: 'pb-mkt-title' }, h('span', { class: 'nm-txt' }, pkgName(pkg)), statusTag),
                  h('div', { class: 'pb-mkt-sub', title: tagline }, tagline),
                ),
                h('div', { class: 'row pb-card-actions' },
                  h('button', { type: 'button', class: 'bt sm' + (fav ? ' on' : ''), title: fav ? (isEn() ? 'Unfavorite' : '取消收藏') : (isEn() ? 'Favorite' : '收藏'), 'aria-label': fav ? (isEn() ? 'Unfavorite' : '取消收藏') : (isEn() ? 'Favorite' : '收藏'), onClick: () => toggleFeatFav(pkg) }, fav ? '★' : '☆'),
                  h('button', {
                    type: 'button', class: up || !cur ? 'bt sm pri' : 'bt sm',
                    onClick: () => openPkgModal(pkg),
                  }, pkg.group?.upgrade ? s.btnUpgrade : shell.guest ? s.btnDetail : pkg.group && !pkg.group.complete && pkg.group.plan ? s.btnInstall : pkg.group && !pkg.group.ready ? s.btnDetail : pkg.app_id === LOOK_ID ? lutText('LUT 管理', 'Manage LUTs') : up ? s.btnUpgrade : cur ? (isEn() ? 'Uninstall' : '卸载') : s.btnInstall),
                ),
              ),
              h('div', { class: 'pb-mkt-foot mut mono' },
                h('span', {}, `v${pkg.version} · ${pkgCompat(pkg)} · ${author}`),
                h('span', {}, `↓ ${pkg.install_count || 0} · ★ ${pkg.favorite_count || 0}`),
              ),
            );
          }),
        ),
    featPager.renderBar(pg),
  );
}

/* ---- Online Tab 2: 03 快门声市场 (Shared Card Grammar + Generic Paginator) ---- */
function renderShutterMarket(container) {
  const s = m(), csApp = installedMap().get('com.powerbox.custom_sound');
  if (!st.soundCatalogLoaded && !st.soundCatalogError) {
    ensureSoundCatalog().then(() => { if (st.activeTab === 'sounds') shell.rerender(); });
    container.replaceChildren(
      h('div', { class: 'sec-hd' },
        h('h2', {}, h('span', { class: 'dot ' + (csApp ? 'ok' : 'wn') }), s.secSounds, h('span', { class: 'tag ' + (csApp ? 'ok' : 'wn') }, shell.guest ? disconnected() : csApp ? s.sndReady : s.sndNeedMod)),
      ),
      h('p', { class: 'mut pb-lut-empty' }, isEn() ? 'Loading sound market…' : '正在加载快门声市场…'),
    );
    return;
  }
  const uploads = readSoundUploads();
  const catalog = st.soundCatalog?.sounds || [];
  const publishedIds = new Set(catalog.map(sound => sound.sound_id));
  const allSounds = [...st.personalSounds.filter(sound => !publishedIds.has(sound.sharedId)), ...catalog];
  const q = st.soundQuery.trim().toLowerCase();

  let list = allSounds.filter((snd) => {
    if (st.soundCat === 'community' && snd.personal && !snd.shared) return false;
    if (st.soundCat === 'favorites' && !st.soundFavs.has(snd.sound_id)) return false;
    if (st.soundCat === 'mine' && !snd.personal && !uploads[snd.sound_id]) return false;
    if (q && ![snd.title, snd.title_en, snd.subtitle, snd.subtitle_en, snd.author, ...(snd.tags || [])].join(' ').toLowerCase().includes(q)) return false;
    return true;
  });
  if (st.soundSort === 'favorites') list.sort((a, b) => (b.favorite_count || 0) - (a.favorite_count || 0));
  else if (st.soundSort === 'recent') list.sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')));
  else list.sort((a, b) => (b.install_count || 0) - (a.install_count || 0));

  const pg = soundPager.slice(list);

  const importInp = h('input', {
    type: 'file', style: { display: 'none' }, accept: 'audio/*,.wav,.mp3,.m4a,.aac,.flac,.ogg',
    onChange: async (e) => {
      const f = e.target.files[0]; if (!f) return;
      try { openAudioTrim(await decodeAudioSource(f)); }
      catch (err) { shell.toast('音频解码失败：' + err.message, 'er'); }
      finally { e.target.value = ''; }
    },
  });

  const toggleFav = (snd) => {
    let favorited;
    if (st.soundFavs.delete(snd.sound_id)) {
      favorited = false;
      snd.favorite_count = Math.max(0, (snd.favorite_count || 1) - 1);
    } else {
      favorited = true;
      st.soundFavs.add(snd.sound_id);
      snd.favorite_count = (snd.favorite_count || 0) + 1;
    }
    localStorage.setItem('pb_snd_favs', JSON.stringify([...st.soundFavs]));
    shell.rerender();
    if (snd.community) void reportSoundFavorite(snd, favorited);
  };

  container.textContent = '';
  append(container,
    h('div', { class: 'sec-hd' },
      h('h2', {}, h('span', { class: 'dot ' + (csApp ? 'ok' : 'wn') }), s.secSounds, h('span', { class: 'tag ' + (csApp ? 'ok' : 'wn') }, shell.guest ? disconnected() : csApp ? s.sndReady : s.sndNeedMod)),
      h('div', { class: 'row' },
        !shell.guest && !csApp && h('button', { type: 'button', class: 'bt sm pri', onClick: () => shell.openTab('features') }, s.sndGoUnlock),
        importInp,
        h('button', { type: 'button', class: 'bt sm pri', onClick: () => importInp.click() }, '+ ' + s.sndImport),
      ),
    ),
    ...Object.values(uploads).filter(item => item.status === 'pending').map(item => h('div', { class: 'pb-bar-pad' },
      h('span', { class: 'mut' }, `「${item.payload?.title || '音频'}」上传结果待确认`),
      h('button', { type: 'button', class: 'bt sm', onClick: () => openShareModal(null, item) }, '重试确认上传'))),
    st.soundCatalogError && h('p', { class: 'mut' }, isEn() ? 'Community sounds are unavailable.' : '暂时无法读取社区快门声。'),
    st.soundCatalog?.hasMore && h('p', { class: 'mut' }, isEn() ? 'Showing the first 100 community sounds.' : '当前显示前 100 条社区快门声。'),
    csApp && slotStrip(csApp, isEn() ? 'Camera 10 Shutter Sound Slots' : '当前相机 10 槽快门声状态', n=>openSlotModal(n), cur=>cur.name.replace(/\.wav$/i,'')),
    marketToolbar({ categories: s.sndCats, selected: st.soundCat,
      onCategory: value => { st.soundCat = value; soundPager.reset(); },
      sort: st.soundSort, onSort: value => { st.soundSort = value; soundPager.reset(); },
      query: st.soundQuery, onQuery: value => { st.soundQuery = value; soundPager.reset(); },
      placeholder: s.searchSndPh, count: list.length, kind: isEn() ? 'sounds' : '声音' }),
    pg.items.length === 0
      ? h('div', { style: { padding: '48px 16px', textAlign: 'center' } },
          h('p', { style: { margin: '0 0 8px', fontWeight: '700' } }, isEn() ? 'No sounds found' : '暂无符合条件的快门声'),
          h('p', { class: 'mut', style: { margin: 0 } }, isEn() ? 'Try another keyword or click "+ Import Audio".' : '可尝试更换关键词、收藏喜欢的声音，或点击右上角「+ 导入音频」。'),
        )
      : h('div', { class: 'pb-mkt-grid' },
          ...pg.items.map((snd) => {
            const playing = st.playingSoundId === snd.sound_id, fav = st.soundFavs.has(snd.sound_id);
            const badge = snd.is_official ? h('span', { class: 'tag ac' }, isEn() ? 'Official' : '官方')
              : snd.personal ? h('span', { class: 'tag in' }, snd.shared ? (isEn() ? 'Shared' : '已分享') : (isEn() ? 'Local' : '我的'))
              : h('span', { class: 'tag' }, isEn() ? 'Community' : '社区');
            return h('article', { class: 'pb-mkt-card pb-sound-card' },
              h('div', { class: 'pb-mkt-top' },
                h('button', {
                  type: 'button', class: 'pb-play-btn' + (playing ? ' playing' : ''),
                  title: playing ? '停止试听' : '试听快门声', 'aria-label': (playing ? '停止：' : '试听：') + sndTitle(snd),
                  onClick: async () => {
                    if (playing) return stopAudio();
                    try { playWav(await ensureSoundWav(snd), snd.sound_id); }
                    catch (_) { shell.toast(isEn() ? 'Unable to download or verify audio' : '音频下载或校验失败', 'er'); }
                  },
                }, playing ? '■' : '▶'),
                h('div', { class: 'pb-mkt-info' },
                  h('div', { class: 'pb-mkt-title' }, h('span', { class: 'nm-txt' }, sndTitle(snd)), badge),
                  h('div', { class: 'pb-mkt-sub' }, sndSub(snd)),
                ),
                h('div', { class: 'row pb-card-actions' },
                  h('button', { type: 'button', class: 'bt sm' + (fav ? ' on' : ''), title: fav ? (isEn() ? 'Unfavorite' : '取消收藏') : (isEn() ? 'Favorite' : '收藏'), onClick: () => toggleFav(snd) }, fav ? '★' : '☆'),
                  snd.personal && !snd.sharedId && h('button', { type: 'button', class: 'bt sm', title: isEn() ? 'Trim audio' : '重新裁剪', onClick: () => openAudioTrim(snd._source, snd) }, isEn() ? 'Trim' : '裁剪'),
                  snd.personal && !snd.sharedId && h('button', { type: 'button', class: 'bt sm', disabled: !st.catalog?.shutter_sound_api, onClick: () => openShareModal(snd) }, isEn() ? 'Upload' : '上传'),
                  uploads[snd.sound_id]?.status === 'published' && h('button', { type: 'button', class: 'bt sm er', onClick: event => withdrawSound(snd, event.currentTarget) }, isEn() ? 'Withdraw' : '撤回'),
                  h('button', { type: 'button', class: 'bt sm pri', disabled: !shell.guest && !csApp, onClick: () => openSoundInstallModal(snd) }, s.sndWrite),
                ),
              ),
              h('div', { class: 'pb-mkt-foot mut mono' }, h('span', {}, `${snd.duration_ms} ms · ${sndAuthor(snd)}`), h('span', {}, `↓ ${snd.install_count || 0} · ★ ${snd.favorite_count || 0}`)),
            );
          }),
        ),
    soundPager.renderBar(pg),
  );
}

/* Online tab 04. Keep all device writes, CRC checks and readback in the
 * installed camera shell. The market only stages a file for review. */
const lookPager = createPaginator(() => shell.rerender(), 9, [9, 18, 36]);
const lutView = {filter:'all', sort:'default', query:'', local:new Map(), favs:loadSet('pb_lut_favs')};
const lutText = (zh,en) => isEn()?en:zh;
const lutName = value => {
    if(value==='A6700 ST Identity') return isEn()?'ST reference test':'标准对照测试';
    if(value==='A6700 Stage4 Grid Test') return isEn()?'Color grid test':'色彩网格测试';
    return String(value || '').replace(/\s*(?:\(理论\)|（理论）)$/u,'');
  };
const lutInstalledReady = app => app?.asset_spec?.kind==='look_slots' && app.asset_spec.look_format===2 &&
  app.asset_spec.slots===10 && !app.quarantined;
const lutReady = app => lutInstalledReady(app) && !app.needs_reboot;

function parseLookV2(buf) {
  const fail = (zh,en) => { throw Error(isEn() ? en : zh); };
  if (buf.byteLength<=11246 || buf.byteLength>11486)
    fail('需要带图标和描述的新版 .pblook。','Use a v2 .pblook with icon and description.');
  const bytes=new Uint8Array(buf), dv=new DataView(buf), u32=i=>dv.getUint32(i,true);
  const decode=b=>new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(b);
  function field(i,n) {
    const a=bytes.subarray(i,i+n), end=a.indexOf(0);
    if(end<1) fail('文件字段为空或过长','Missing or oversized field');
    return decode(a.subarray(0,end));
  }
  if (decode(bytes.subarray(0,8))!=='PBLF0001' || u32(8)!==2 || (u32(12)&31)!==31 ||
      u32(20)!==bytes.length || u32(172)!==494 || field(32,16)!=='ILCE-6700' || field(48,16)!=='2.00')
    fail('外观版本、机型或图标尺寸不匹配','Incorrect format, camera or icon size');
  let crc=0xffffffff;
  for(let i=64;i<bytes.length;i++){
    crc^=bytes[i];
    for(let j=0;j<8;j++) crc=(crc>>>1)^((crc&1)?0xedb88320:0);
  }
  if((~crc>>>0)!==u32(24)) fail('外观文件校验失败','Invalid checksum');
  const name=field(64,64), label=field(128,8), desc=decode(bytes.subarray(11246)), mask=bytes.subarray(192,686);
  if(!/[\u3400-\u4dbf\u4e00-\u9fff\u{20000}-\u{2fa1f}]/u.test(name) ||
     !/^[A-Z0-9][A-Z0-9+=-]{0,3}$/.test(label) || !desc.trim() ||
     /[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]/.test(name+desc+label) ||
     !mask.some(b=>b!==mask[0])) fail('请检查图标、中文名称、简称和描述','Check the icon, Chinese name, short label and description');
  return {name:lutName(name),label,desc,mask};
}

function previewLookFile(buf) {
  return typeof shell.previewLook === 'function' ? shell.previewLook(buf) : parseLookV2(buf);
}

function openLookSlotDialog() {
  if (typeof shell.openLookSlots === 'function') {
    shell.openLookSlots();
    return;
  }
  const cam = shell.getStatus();
  const app = cam?.apps?.find(a => a.app_id === LOOK_ID);
  const spec = app?.asset_spec;
  const dlg = document.getElementById('pb-asset-dlg');
  const hd = document.getElementById('pb-asset-hd');
  const dir = document.getElementById('pb-asset-dir');
  const bd = document.getElementById('pb-asset-body');
  if (!app || !spec || !dlg || !bd) return;
  if (hd) hd.textContent = lutText('资源管理 · 自定义LUT', 'Assets · Custom LUT');
  if (dir) dir.textContent = spec.target_dir || '';
  dlg.classList.add('looks');
  bd.replaceChildren();
  bd.append(h('p', {class:'mut'}, isEn() ? (spec.hint_en || spec.hint || '') : (spec.hint || '')));

  const form = h('div', {style:{display:'flex',flexWrap:'wrap',gap:'12px',alignItems:'center',margin:'12px 0'}});
  const finp = h('input', {type:'file', accept:spec.accept || '.pblook', style:{flex:'1',minWidth:'140px',fontSize:'12px'}});
  const card = h('div', {role:'status', style:{display:'flex',alignItems:'center',gap:'14px',width:'100%',fontSize:'13px'}});
  const upBtn = h('button', {type:'button', class:'bt pri sm', disabled:true, style:{marginLeft:'auto'}}, lutText('写入槽位 01 →', 'Write to slot 01 →'));
  const slots = new Map((app.assets || []).map(a => [Number(a.slot), a]));
  const prompt = lutText('选择目标槽位（01–10，橙框为当前目标）', 'Select target slot (01–10)');
  const grid = h('div', {class:'pb-slot-grid', role:'group', 'aria-label':prompt});
  const slotSel = h('fieldset', {style:{margin:'0',padding:'0',border:'0',width:'100%',minWidth:'0'}}, h('legend', {class:'mut'}, prompt), grid);
  const choose = n => {
    slotSel.value = String(n);
    for (const b of grid.children) {
      const sel = b.value === slotSel.value;
      b.dataset.sel = sel ? '1' : '0';
      b.setAttribute('aria-pressed', String(sel));
    }
    upBtn.textContent = lutText('写入槽位 ', 'Write to slot ') + String(n).padStart(2, '0') + ' →';
  };
  for (let n = 1; n <= 10; n++) {
    const cur = slots.get(n);
    const title = cur ? lutName(cur.name) : lutText('点击选中', 'Select');
    const b = h('button', {type:'button', class:'pb-slot', value:String(n), title, onClick:()=>choose(n)},
      h('div', {}, h('strong', {class:'mono'}, String(n).padStart(2, '0')),
        h('span', {class:cur ? 'tag ok' : 'tag'}, cur ? (cur.label || lutText('已用','Used')) : lutText('空','Empty'))),
      h('span', {class:'mut'}, title));
    grid.append(b);
  }
  choose(Array.from({length:10}, (_,i) => i + 1).find(n => !slots.has(n)) || 1);
  card.textContent = lutText('请选择包含图标、中文名称、简称和描述的新版 .pblook。', 'Choose a v2 .pblook with icon, Chinese name, label and description.');

  let stagedLook = null;
  finp.addEventListener('change', async () => {
    const f = finp.files[0];
    stagedLook = null;
    upBtn.disabled = true;
    card.replaceChildren();
    if (!f) return;
    try {
      if (f.size > 16384) throw Error(lutText('文件超过 16 KiB', 'File exceeds 16 KiB'));
      const buf = await f.arrayBuffer();
      if (finp.files[0] !== f) return;
      const data = parseLookV2(buf);
      const icon = document.createElement('canvas');
      icon.width = 26; icon.height = 19;
      icon.style.cssText = 'width:78px;height:57px;image-rendering:pixelated;background:#111;flex:none';
      const ctx = icon.getContext('2d'), im = ctx.createImageData(26, 19);
      data.mask.forEach((v, i) => im.data.set([v, v, v, 255], i * 4));
      ctx.putImageData(im, 0, 0);
      card.replaceChildren(icon, h('div', {style:{overflowWrap:'anywhere'}}, h('strong', {}, data.label + ' · ' + data.name), h('div', {class:'mut'}, data.desc)));
      stagedLook = {file:f, buf};
      upBtn.disabled = false;
    } catch (e) { if (finp.files[0] === f) card.textContent = e.message; }
  });

  const generation = cam?.boot_gen;
  const slotKey = (a, n) => {
    const item = a.assets?.find(it => String(it.slot) === n);
    return JSON.stringify(item ? [item.name, item.label, item.bytes, item.sha256] : null);
  };
  upBtn.addEventListener('click', async () => {
    const f = finp.files[0];
    if (!f || stagedLook?.file !== f) return;
    const body = stagedLook.buf, target = slotSel.value;
    if (app.assets?.some(it => String(it.slot) === target)) {
      const yes = await shell.confirm(lutText('覆盖槽位 ' + target + ' 的外观？', 'Replace look in slot ' + target + '?'),
        lutText('将覆盖该槽位现有外观并自动校验回读。', 'Overwrite the existing look in this slot with readback verification.'),
        lutText('确认写入', 'Write'), true);
      if (!yes || !upBtn.isConnected || slotSel.value !== target || stagedLook?.buf !== body) return;
    }
    upBtn.disabled = finp.disabled = slotSel.disabled = true;
    let reportPhase='preflight';
    try {
      const fresh = await shell.api('/api/status', {cache:'no-store'});
      const current = fresh.apps?.find(a => a.app_id === LOOK_ID);
      if (!upBtn.isConnected || !dlg.open || fresh.boot_gen !== generation ||
          !Array.isArray(current?.assets) || current.asset_spec?.look_format !== 2 ||
          current.version_code !== app.version_code || slotKey(current, target) !== slotKey(app, target))
        throw Error(lutText('相机或槽位状态已变化，请刷新后再写入。', 'Slot changed. Refresh before writing.'));
      const q = 'app_id=' + encodeURIComponent(LOOK_ID) + '&slot=' + encodeURIComponent(target);
      reportPhase='submit';
      await shell.api('/api/app/asset?' + q, {
        method: 'POST',
        headers: {'Content-Type':'application/octet-stream', 'X-PB-Filename': encodeURIComponent(f.name)},
        body,
      });
      reportPhase='readback';
      const read = await shell.api('/api/app/asset?' + q, {responseType:'bytes', cache:'no-store'});
      const sent = new Uint8Array(body);
      if (read.length !== sent.length || read.some((x, i) => x !== sent[i]))
        throw Error(lutText('回读不一致，请先核对槽位，勿重复提交。', 'Readback differs. Check slot before retrying.'));
      reportPhase=null;
      window.pbReports?.record('look_write','ok','readback');
      void recordLookWriteStats(sha256Hex(sent));
      if (dlg.open) dlg.close();
      if (supportedLut(current) && !activatingLook) {
        void reloadWrittenLook({file: f, slot: Number(target), boot: fresh.boot_gen, mode: current.mode});
      } else {
        shell.toast(lutText('已写入 ' + f.name, 'Written ' + f.name), 'ok');
        await shell.refresh();
      }
    } catch (e) {
      if(reportPhase)window.pbReports?.record('look_write', /回读不一致|Readback differs/.test(e.message)?'readback':e.code??'other',reportPhase);
      shell.toast(e.message, 'er');
    }
    finally {
      slotSel.disabled = finp.disabled = false;
      upBtn.disabled = true;
      stagedLook = null;
      finp.value = '';
    }
  });

  form.append(finp, card, slotSel, upBtn);
  bd.append(form);

  const items = app.assets || [];
  if (!items.length) bd.append(h('p', {class:'mut'}, lutText('暂无已写入的 LUT 槽位。', 'No LUTs written yet.')));
  else for (const it of items) {
    const del = h('button', {type:'button', class:'bt sm er', onClick: async () => {
      const yes = await shell.confirm(lutText('删除槽位 ' + it.slot + ' · ' + lutName(it.name) + '？', 'Delete slot ' + it.slot + '?'),
        lutText('将移除该槽位的外观文件。', 'Remove the look file from this slot.'), lutText('确认删除', 'Delete'), true);
      if (!yes) return;
      del.disabled = true;
      try {
        await shell.api('/api/app/asset/delete', {
          method:'POST', headers:{'Content-Type':'application/json'},
          body: JSON.stringify({app_id: LOOK_ID, slot: it.slot}),
        });
        shell.toast(lutText('已删除槽位 ' + it.slot, 'Deleted slot ' + it.slot), 'ok');
        await shell.refresh();
        if (dlg.open) openLookSlotDialog();
      } catch (e) { shell.toast(e.message, 'er'); del.disabled = false; }
    }}, lutText('删除', 'Delete'));
    bd.append(h('div', {class:'ast-row'},
      h('div', {},
        h('strong', {}, '[' + String(it.slot).padStart(2, '0') + '] ' + lutName(it.name)),
        h('div', {class:'mut mono'}, shell.fmtBytes(it.bytes || 0))),
      del));
  }
  if (!dlg.open) dlg.showModal();
}

// Follow a completed, verified write in camera shell 10011. Never replay a POST.
// The app guards its own editor/photo callbacks during STOP, including races
// between the final idle check and delivery of the request.
async function activateWrittenLook(api,job){
  const {boot,slot,bytes}=job;
  const url='/api/app/asset?app_id='+LOOK_ID+'&';
  const get=path=>api(path,{cache:'no-store'});
  const fail=msg=>{throw Error(msg);};
  if(!Number.isInteger(boot)||!Number.isInteger(slot)||slot<1||slot>10||!bytes.length)fail('请核对机身与槽位');
  async function inventory(running){
    const cam=await get('/api/status');
    const rows=cam.apps||[], apps=new Map(rows.map(a=>[a.app_id,a]));
    const app=apps.get(LOOK_ID),fl=apps.get('com.powerbox.fl23');
    if(cam.boot_gen!==boot||cam.model!=='ILCE-6700'||cam.firmware!=='2.00'||!supportsLutCore(cam)||
       cam.safe_mode!==0||cam.safe_next_boot!==0||cam.pending_core_status!=='none'||
       cam.pending_menu_version_code!==0||cam.menu_mounted!==1||cam.menu_rc!==0||cam.menu_quarantined!==0||
       rows.length!==apps.size||apps.has(RETIRED_EDITOR)||!supportedFl23(fl)||
       fl.running!==1||fl.quarantined||fl.needs_reboot||!supportedLut(app)||
       app.quarantined||app.needs_reboot||app.hot_stop!==1||app.asset_spec?.look_format!==2||
       app.asset_spec.slots!==10||!Array.isArray(app.assets)||![0,1].includes(app.running)||
       (running!==undefined&&app.running!==running))fail('机身或应用状态已变化');
    if(![1,2].includes(app.mode)||app.mode!==job.mode)fail('请核对应用启动模式');
    const rowsAtSlot=app.assets.filter(x=>x.slot===slot);
    if(rowsAtSlot.length!==1||rowsAtSlot[0].bytes!==bytes.length)fail('槽位已变化');
    return app;
  }
  async function matchFile(){
    const raw=await api(url+'slot='+slot,{responseType:'bytes',cache:'no-store'});
    if(raw.length!==bytes.length||bytes.some((v,i)=>v!==raw[i]))fail('槽位回读不一致');
  }
  async function change(op){
    const r=await api('/api/app/'+op,{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({app_id:LOOK_ID})});
    if(r?.ok!==true)fail('启停回执异常');
  }
  const state=await inventory();
  if(state.mode===2&&!state.running)fail('应用处于手动停止状态');
  await matchFile();
  if((await get(url+'name=preview_slot')).preview_slot!==0)fail('请先结束预览');
  const editor=await get(url+'name=c1_nc_status');
  if(editor.version!=='3.2.26'||editor.editor_open!==0)fail('请先退出机身外观编辑');
  await inventory(state.running);
  if(state.running){
    await change('stop');
    await inventory(0);
  }
  await change('start');
  await inventory(1);
  await matchFile();
  const bit=1<<(slot-1);
  const ready=await get(url+'name=c1_nc_status');
  if(ready.version!=='3.2.26'||ready.hooks_installed!==1||ready.center_ok_hook_ready!==1||
     ready.photo_hooks_ready!==1||ready.pb_hook_ready!==1||ready.photo_init_err!==0||
     !(ready.disk_slot_mask&bit)||!(ready.active_cp_slot_mask&bit))fail('槽位尚未就绪');
  // Let the imaging processor consume the new bank. Only reads may repeat.
  for(let i=0;i<5;i++){
    const t=await get(url+'name=cp_telemetry');
    if(t.dma_bound===1&&t.dma_published===1&&t.dma_uncertain===0&&t.dma_last_rc===0&&
       t.read_rc===0&&t.cp_marker==='PBDM0001'&&t.cp_preview_override_slot===0&&t.cp_frame_override_slot===0&&
       t.cp_publish_seq>0&&t.cp_publish_seq%2===0&&t.cp_publish_seq===t.cp_synced_seq&&
       t.cp_active_bank_va>0&&t.cp_active_bank_va===t.cp_frame_bank_va&&
       t.cp_frame_bank_gen>0&&t.cp_frame_bank_gen===t.cp_last_applied_gen){
      await inventory(1);
      return;
    }
    if(i<4)await new Promise(resolve=>setTimeout(resolve,250));
  }
  fail('未确认机身已加载新色彩');
}

const writtenLookIntents=new WeakMap();
let activatingLook=false;
if(!shell.guest)document.addEventListener('click',event=>{
  const btn=event.target.closest?.('#pb-asset-dlg.looks #pb-asset-body button.pri');
  if(!btn||btn.disabled)return;
  if(activatingLook){event.preventDefault();event.stopImmediatePropagation();return;}
  const input=document.querySelector('#pb-asset-dlg.looks input[type=file]');
  const file=input?.files?.[0],cam=shell.getStatus(),app=cam?.apps?.find(a=>a.app_id===LOOK_ID);
  const slot=Number(document.querySelector('#pb-asset-dlg.looks .pb-slot[aria-pressed=true]')?.value);
  if(file&&supportedLut(app))
    writtenLookIntents.set(input,{file,slot,boot:cam.boot_gen,mode:app.mode});
},true);

const lookGuideKey='powerbox.look-guide.v1';
let lookGuideShown=false;
function firstLookGuide(slot,buffer){
  if(lookGuideShown||shell.guest||shell.trialMarket||simulatedLooks())return;
  try{if(localStorage.getItem(lookGuideKey)==='seen')return;}catch{}
  let label='';
  try{label=parseLookV2(buffer).label;}catch{} // The slot still identifies older imports.
  const number=String(slot).padStart(2,'0');
  const target='#'+slot+(label?' '+label:'');
  const steps=[
    ['menu',lutText('打开创意外观','Open Creative Look'),
      lutText('MENU → 曝光/颜色 → 颜色/色调 → 创意外观','MENU → Exposure/Color → Color/Tone → Creative Look.')],
    ['custom',lutText('选择自订位置','Choose a custom position'),
      lutText('任选自订 1～6，按右键进入编辑。','Choose any of Custom 1–6 and press Right to edit.')],
    ['edit',lutText('切换到 '+target,'Select '+target),
      lutText('在左下角的外观项按上下键选择 '+target+'，按中间键确认。','On the lower-left look icon, press Up or Down to find '+target+', then press the center button.')]
  ];
  const frames=steps.map(([name,title])=>{
    const img=h('img',{width:640,height:480,alt:title,referrerPolicy:'no-referrer',hidden:true});
    const fallback=h('span',{},lutText('示例图暂不可用，请按步骤操作。','Image unavailable. Follow the steps.'));
    img.onload=()=>{img.hidden=false;fallback.hidden=true;};
    img.src=new URL('/look-guide/'+name+'.png',shell.getBootstrap().remote_ui_base).href;
    return h('div',{class:'pb-look-guide-frame'},img,fallback);
  });
  let current=0;
  const rows=steps.map(([,title,detail],i)=>h('li',{},
    h('button',{type:'button',class:'pb-look-step',onClick:()=>show(i)},
      h('span',{class:'pb-look-index'},String(i+1)),
      h('span',{},h('strong',{},title),h('span',{class:'pb-look-instruction'},detail)))));
  const next=h('button',{type:'button',class:'pb-look-next',onClick:()=>{
    if(current===steps.length-1)dlg.close();else show(current+1);
  }});
  const progress=h('span',{'aria-live':'polite'});
  function show(index){
    current=index;
    frames.forEach((frame,i)=>{
      frame.hidden=i!==index;
      rows[i].firstChild.setAttribute('aria-pressed',String(i===index));
    });
    const caption=index===2 && target!=='#1 NC'
      ? lutText('图示为 #1 NC','Example: #1 NC')
      : lutText('实机示例','Camera example');
    progress.textContent=caption+'  '+(index+1)+' / '+steps.length;
    next.textContent=index===steps.length-1?lutText('知道了','Got it'):lutText('下一步 →','Next →');
  }
  const dlg=h('dialog',{class:'pb-look-guide','aria-labelledby':'pb-look-heading'},
    h('div',{class:'pb-look-content'},
      h('div',{class:'pb-look-head'},
        h('div',{},h('div',{class:'pb-look-ready'},lutText('✓ 槽位 '+number+' 已加载','✓ Slot '+number+' loaded')),
          h('h2',{id:'pb-look-heading',tabIndex:-1,autofocus:true},lutText('在相机上选用 ','Use '),h('strong',{},target),lutText('',' on your camera'))),
        h('button',{class:'pb-look-dismiss',type:'button','aria-label':lutText('关闭','Close'),onClick:()=>dlg.close()},'×')),
      h('div',{class:'pb-look-layout'},h('div',{class:'pb-look-guide-frames'},frames),h('ol',{},rows)),
      h('div',{class:'pb-look-footer'},progress,next)));
  show(0);
  dlg.addEventListener('close',()=>dlg.remove(),{once:true});
  document.body.append(dlg);
  try{dlg.showModal();}catch{dlg.remove();return;}
  lookGuideShown=true;
  try{localStorage.setItem(lookGuideKey,'seen');}catch{}
  window.pbReports?.record('guide','ok');
}

async function reloadWrittenLook(job){
  activatingLook=true;
  const blocker=h('dialog',{'aria-label':'自定义LUT',closedby:'none'},
    h('div',{class:'dlg-bd',role:'status'},lutText('已写入，正在加载新外观…','Saved. Loading the new look…')));
  blocker.addEventListener('cancel',e=>e.preventDefault());
  document.body.append(blocker);
  let error,buffer;
  try{
    blocker.showModal();
    buffer=await job.file.arrayBuffer();
    await activateWrittenLook(shell.api,{...job,bytes:new Uint8Array(buffer)});
  }catch(e){error=e;}
  finally{
    try{await shell.refresh();}catch{error=error||Error('请刷新核对连接');}
    blocker.remove();
    activatingLook=false;
  }
  const text=error?lutText('已写入，未确认生效。'+error.message+'。请核对运行状态，勿重复写入。','Saved. Activation unconfirmed. Check app status before retrying.'):
    lutText('槽位 '+String(job.slot).padStart(2,'0')+' 已加载，可在自订 1～6 中选择。','Slot '+job.slot+' loaded. Select it in Custom 1–6.');
  const notice=document.querySelector('#pb-asset-dlg.looks[open] #pb-asset-body [role=status]');
  if(notice&&!notice.parentElement.querySelector('input[type=file]')?.files?.length)notice.textContent=text;
  shell.toast(text,error?'wn':'ok');
  if(!error)firstLookGuide(job.slot,buffer);
}

const lookWrites=new Map();
const simulatedLooks=()=>shell.getBootstrap()?.remote_ui_base==='https://preview.invalid';
const validCount=n=>Number.isSafeInteger(n)&&n>=0?n:0;
function localWrites(digest) {
  if(!simulatedLooks()){
    try { const raw=localStorage.getItem('pb_lut_writes:'+digest); if(raw!==null)return validCount(Number(raw)); }
    catch { /* Storage can be unavailable. */ }
  }
  return lookWrites.get(digest)||0;
}
function lookStats(item) {
  const digest=item.sha256, fav=lutView.favs.has(digest);
  if(!item.file && !simulatedLooks() && st.lookCloudStats){
    const cloud=st.lookCloudStats[digest];
    return {
      writes:validCount(cloud?.install_count ?? item.install_count),
      // Guest favorites are local only and survive a refresh of public counts.
      favorites:validCount(cloud?.favorite_count ?? item.favorite_count)+Number(shell.guest&&fav),
    };
  }
  return {writes:validCount(item.install_count)+localWrites(digest),
    favorites:validCount(item.favorite_count)+Number(fav)};
}
async function recordLookWriteStats(digest) {
  if(!/^[0-9a-f]{64}$/.test(digest))return;
  const n=localWrites(digest)+1;
  lookWrites.set(digest,n);
  if(!simulatedLooks())try {localStorage.setItem('pb_lut_writes:'+digest,String(n));}catch {}
  if(window.pbReports?.enabled()!==false && !shell.guest && !simulatedLooks() && st.catalog?.shutter_sound_api &&
     st.catalog.look_assets?.some(a=>a.sha256===digest)&&!lutView.local.has(digest)){
    try {
      const res=await soundMarketRequest(`/v1/looks/${digest}/install`,{
        method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({schema_version:1,event_id:randomUuid(),installation_id:getMarketInstallationId()}),
      });
      if(typeof res?.install_count==='number' && Number.isSafeInteger(res.install_count)){
        st.lookCloudStats=st.lookCloudStats||{};
        st.lookCloudStatsLoaded=true;
        const prev=st.lookCloudStats[digest]||{install_count:0,favorite_count:0};
        st.lookCloudStats[digest]={...prev,install_count:res.install_count};
        for(const node of document.querySelectorAll('.pb-lut-writes')){
          if(node.dataset.digest===digest){
            node.dataset.total=String(res.install_count);
            node.textContent=String(res.install_count);
          }
        }
        return;
      }
    } catch { /* Fall back to local counter when cloud stats are unavailable. */ }
  }
  if(!st.lookCloudStats||lutView.local.has(digest)){
    for(const node of document.querySelectorAll('.pb-lut-writes')){
      if(node.dataset.digest===digest)node.textContent=String(validCount(Number(node.dataset.total))+n);
    }
  }
}
async function reportLookFavorite(digest, favorited) {
  if(shell.guest || simulatedLooks() || !st.catalog?.shutter_sound_api || !/^[0-9a-f]{64}$/.test(digest))return;
  try {
    const res=await soundMarketRequest(`/v1/looks/${digest}/favorite`,{
      method:'PUT',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({schema_version:1,installation_id:getMarketInstallationId(),favorited:Boolean(favorited)}),
    });
    if(typeof res?.favorite_count==='number' && Number.isSafeInteger(res.favorite_count)){
      st.lookCloudStats=st.lookCloudStats||{};
      st.lookCloudStatsLoaded=true;
      const prev=st.lookCloudStats[digest]||{install_count:0,favorite_count:0};
      st.lookCloudStats[digest]={...prev,favorite_count:res.favorite_count};
      if(st.activeTab==='looks')shell.rerender();
    }
  } catch {}
}
if(!shell.guest){
  const notice=document.getElementById('of-tick-txt');
  if(notice) new MutationObserver(async()=>{
    const input=document.querySelector('#pb-asset-dlg.looks #pb-asset-body input[type=file]:disabled');
    const file=input?.files?.[0];
    if(file && notice.closest('.toast.er')) {
      const readback=/回读不一致|Readback differs/.test(notice.textContent);
      window.pbReports?.record('look_write',readback?'readback':'other',readback?'readback':'submit');
    }
    if(!file||!notice.closest('.toast.ok')||!['已写入插件目录：','Asset written to module directory: ']
      .some(prefix=>notice.textContent===prefix+file.name))return;
    // The signed shell reports success only after comparing the complete file.
    const intent=writtenLookIntents.get(input);
    writtenLookIntents.delete(input);
    if(intent?.file===file&&!activatingLook)void reloadWrittenLook(intent);
    try {
      const digest=sha256Hex(new Uint8Array(await file.arrayBuffer()));
      window.pbReports?.record('look_write','ok','readback');
      await recordLookWriteStats(digest);
    } catch { /* A statistics failure must not affect a completed write. */ }
  }).observe(notice,{childList:true});
}

function slotStrip(app, title, select, name) {
  const bySlot = new Map((app.assets || []).map(x => [Number(x.slot),x]));
  return h('div',{class:'pb-slot-strip',title},Array.from({length:10},(_,idx)=>{
    const n=idx+1, cur=bySlot.get(n);
    return h('button',{type:'button',class:'pb-slot-mini'+(cur?' has':''),onClick:()=>select(n,cur)},
      h('div',{class:'pb-slot-mini-n'},h('span',{},String(n).padStart(2,'0')),h('span',{class:'dot '+(cur?'ok':'')})),
      h('div',{class:'pb-slot-mini-t'},cur?name(cur):lutText('空','Empty')));
  }));
}

function lutIcon(item) {
  const icon=h('canvas',{class:'pb-lut-icon',width:26,height:19,'aria-label':item.label});
  const mask=Uint8Array.from(atob(item.icon),c=>c.charCodeAt(0));
  const ctx=icon.getContext('2d'), pixels=ctx.createImageData(26,19);
  mask.forEach((x,i)=>pixels.data.set([x,x,x,255],4*i));
  ctx.putImageData(pixels,0,0);
  return icon;
}

// Use the catalog's names only for presets. A local file may reuse any short label.
const lookNames = {
  PN:'Soft Portrait', GD:'Golden Days', EC:'Teal Cinema',
  NC:'Fujifilm Classic Negative', CC:'Fujifilm Classic Chrome',
  STD:'Fujifilm Provia', VLV:'Fujifilm Velvia', NN:'Fujifilm Nostalgic Negative',
  RP:'Ricoh Positive Film', RN:'Ricoh Negative Film', 'BW+':'Ricoh High Contrast B&W'
};
function sampleUrl(item,scene,original=false) {
  const key=scene==='feature' && original ? item.label+'-original' : (original?'':item.label+'-')+scene;
  const base=shell.getBootstrap();
  return base.lookSamples?.[key] || new URL('/looks/covers/'+key+'.webp',base.remote_ui_base).href;
}
const LOOK_DESC_EN = {
  PN: 'Gentle contrast, warm skin tones, and soft highlights for window light and overcast portraits.',
  GD: 'Warm golden highlights and lifted shadows for sunny travel, sunset, and everyday street shots.',
  EC: 'Cool teal shadows, soft highlights, and restrained reds for blue hour and night scenes.',
  NC: 'Classic negative film look crafted for natural light and candid street portraits.',
  CC: 'Low saturation with cool shadows suited for documentary and street photography.',
  STD: 'Balanced, true-to-life color rendering for daily shooting and natural portraits.',
  VLV: 'Rich blues and greens with vivid contrast built for landscapes and nature.',
  NN: 'Warm highlights and mellow tones tailored for golden hour and nostalgic portraits.',
  RP: 'Crisp, lively reds and blues made for bright sunny street photography.',
  RN: 'Muted negative contrast with subtle vintage tones for urban and everyday scenes.',
  'BW+': 'Punchy high-contrast monochrome with deep blacks and expressive tonal grain.',
};
function lookDesc(item) {
  if (isEn() && !item.file) return item.description_en || LOOK_DESC_EN[item.label] || item.description;
  return item.description;
}
function lookTitle(item) {
  const secondary = item.english && item.english!==item.name;
  return h('span',{class:'pb-look-title'},
    h('strong',{},isEn()&&secondary?item.english:item.name),
    secondary && !isEn() && h('span',{},item.english));
}
function lookGallery(item) {
  let scene=item.cover;
  const base=h('img',{class:'pb-look-base',alt:lutText('原图','Original'),draggable:false});
  const photo=h('img',{class:'pb-look-photo',alt:item.name,draggable:false});
  const slider=h('input',{type:'range',class:'pb-look-slider',min:0,max:100,value:50,
    'aria-label':lutText('原图所占百分比','Original image percentage'),onInput:()=>split(slider.valueAsNumber)});
  const left=h('span',{class:'pb-compare-left'},lutText('原图','Original'));
  const right=h('span',{class:'pb-compare-right'},item.label+' · '+(isEn()&&item.english?item.english:item.name));
  const divider=h('span',{class:'pb-compare-line','aria-hidden':'true'},h('span',{},'‹　›'));
  const frame=h('div',{class:'pb-look-frame'},base,photo,left,right,divider,slider);
  const keys=scene==='feature'?['feature','day','night']:scene==='night'?['night','day']:['day','night'];
  const scenes=keys.map((key,i)=>h('button',{type:'button','data-scene':key,
    'aria-label':lutText('第 '+(i+1)+' 张样片','Sample '+(i+1)),onClick:()=>{scene=key;update();}}));
  if(scenes.length>1) frame.append(h('div',{class:'pb-scene-dots',role:'group',
    'aria-label':lutText('切换样片','Choose sample')},scenes));
  const modes=[[0,lutText('全图效果','Effect')],[50,lutText('左右对比','Compare')],[100,lutText('查看原图','Original')]]
    .map(([value,label])=>h('button',{type:'button','data-split':value,onClick:()=>split(value)},label));
  const figure=h('div',{class:'pb-look-gallery'},frame,
    h('div',{class:'pb-look-picker'},modes));
  function split(value) {
    slider.value=value;
    slider.setAttribute('aria-valuetext',lutText('原图 '+value+'%，效果 '+(100-value)+'%',value+'% original, '+(100-value)+'% effect'));
    frame.style.setProperty('--pos',value+'%');
    divider.hidden=value===0||value===100;
    left.hidden=value<24;
    right.hidden=value>60;
    for(const mode of modes) {
      const active=mode.dataset.split==='50' ? value>0&&value<100 : Number(mode.dataset.split)===value;
      mode.setAttribute('aria-pressed',String(active));
    }
  }
  function update() {
    for(const button of scenes) button.setAttribute('aria-pressed',String(button.dataset.scene===scene));
    frame.classList.toggle('pb-feature-frame',scene==='feature');
    base.src=sampleUrl(item,scene,true);
    photo.src=sampleUrl(item,scene);
  }
  base.onerror=photo.onerror=()=>figure.replaceWith(h('p',{class:'mut'},lutText('样片暂不可用','Sample unavailable')));
  split(50);
  update();
  return figure;
}
// Standalone worker. Keep this inside app.js so the camera shell verifies the
// converter with the UI and does not need a second remote script or firmware.
function cubeStudioWorker() {
  'use strict';
  const clip=(x,lo=0,hi=1)=>Math.max(lo,Math.min(hi,x));
  const round=x=>x-Math.floor(x)===0.5 ? Math.floor(x)+(Math.floor(x)&1) : Math.round(x);
  const linear=x=>x<=0.04045?x/12.92:((x+0.055)/1.055)**2.4;
  const srgb=x=>x<=0.0031308?12.92*x:1.055*x**(1/2.4)-0.055;
  const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
  const luma=a=>dot(a,[.2126,.7152,.0722]);
  const spread=a=>Math.max(...a)-Math.min(...a);
  function median(a) {
    if(!a.length)return 0;
    a.sort((x,y)=>x-y);
    return (a[a.length>>1]+a[(a.length-1)>>1])/2;
  }
  // PBLF v2, 2.00, native-v2. Only the neutral matrix, chroma and curve
  // coefficients used by the offline compiler. Verified by test_lut_cube.py.
  async function profile() {
    const bytes=Uint8Array.from(atob('H4sIAAAAAAAC/+2XaXSV1RWGn50EwqREChQapEAigwoyt1KZoYLWIghKjEAQZSijMkQRRAILDIQhiUyBiEyKxgALgQUKaZMwl0QQEBkEIiCDw2IBioZyd1+Q/mhrl/qnv75vrXPvvuc7wz77fc671u1NkU/0aB7y896CXJ/hI5nnuV6dLN/mT7DdF3t9pnuOh/y4L/Oa9PdaDPCN/pE3oLd/6Zm+z2cylc7+B1r7EZ9BMk/7Nz7Pv/cFFLEp9K2neD1FRSwKlaGeR7BWcWlf4mm+1G/0R3uCH9CoInJo77/TXnF+guW84NW0YxX1J3LaB6v/YCiNrrQjytvQxyNZzRUf4hls8KYs45S/obiEfk3iLV/l6TQmxeNI9Wx/ngEM9Ua87FE04SOdOYaVbgzhM5/LTp03kkco8IHkac4J1eG8z+IkW0P7vCrXb+Y5JnTEF/qZm3FS6JSf80uKT1IQyvVq7PVj6q+jesYz++aYyd7Tk+mo+Bhwn8/nROgQJ+hGRihD/Qkac6cynUPI92jUMn3eS0UyFe/3Yx7LCLorvuBXpUgKCb6dHf5ralOdCrzLNC/0aTzMZPaw1btSg3Be15pnPUljYpmn3Pr5dZ9KX9aoP8WvKM9otikuDvWkPPeRz26aqS71aEk2+5nkZ/2PjGa8xhzyFd6DeDqzlwZaNVZ5NletovnUO3EXDWnhl0MxXuCLrWZYk7DSYbdTRrpAKd7T53y/oPF36ewVuV+/h6n99/OZwbZweKcEpEbC2NLwTFl49DZoWR7uuQOifwVlK8H1ynCxCpz6DRyqBnuqQ14N2FgLVsXCitqwqC6k3w3T7oWJDSCxoXZurDWbQlxz+PPvoV0LaPYA1GkFVdoo33ZwtT2c7gh7H4T3O8PShyH5ERjaRbl0hYaPwe094PzjkN8TFjypd09Bq95wWwJ80heW9IP+z0LdAXB2ICz7C8QPgahhynM4jHhOZxmpeJTyGQPhL0DCyzBrsnKepvezldNc2LxQ+y2ByW8qztJZ18Dh9Zr3Prz2V+iyFS7thAkFMO447PxK76+pmKWNZysZkTWNQ/cYEc2NTa2NI52M4V2NpDijSl+jyUBj/zDj2igja6xxeoJRMNmYkGyUnGnEpxmJc43BGUbHpep/26i7xnhlg5G72SiTb3TbZYz80Ig9aNQ4anQq0ryzRoevjOjL6vtee/tPN7Cw8IgSEeEREeH/YiIK0z3m1vsff8ICfgJ+An4CfgJ+An4CfgJ+An4CfgJ+fjE/VSOgUSl4qBz0i4KXKqpGYiRbfGwXG8fFxVUxEVVfujSCts2g2/0a3xLubguXO8DKTvr9JzgqreOl8x5p3ED6JvWC3dI24hloIk0fl57Dh6rmI+AV6fiiNBz0ovgYB/UnKKckKJSWaVPFmfQMmyEuZ8FjaeL2NZgyDyplQOYiqL5YDEnjcsvFvHQuWikupXVmtrRdrTzXiuF1ULBB7G+C9h/AmC1iSvr/PRe+ztfc7dq7EB78GL75FHqdETNfwuDLULkYXlUd80sau8oZr1cw2lUxNt5phMUYteoaVetLW/Gxr4vxVG+j12Bpm2jMnmhUmG6sTTemL9S3GGgpBlquNv62TuxsEks5xsd5xuHtRtpuMVdotNlntD1glD9krDpsxBwzMk5qjdNa95xR5wvjovgYftHIvmSsu2Ikf2s0/s5YL14qXTOe+Icx/rrmhLSH/3T7X/yU1HfSLX6WRiyx5Wpvqv0nP3kCLUF+c1TsNJa/DIiWvuJmhP74d5CPFMtD0projss3hsgzVssvPhEz58TMcTGz5VHVvDs0lSd8GA89+oi7pyG2v1gZBG/p/hfq7p9+Hi6Mls668ztfgjd07wdPFJPi5fAUGJ8sNlLkITMhJhUy0qGkvGDQfOUoZipkyr/EzHwxU7hMXrhC424w8w48+a7WWgWj5BOJ4makuBkkbuI2iht5Ru3NYjhHZxQ7q8TOWLHTdpv8Z4e8RR7S5wBkHRHrJ+GDz2GSGKpzCd6+Ksaui98wY2KkMVccpd8hb6hstI42zvzWeKChStrK+Lqz9Oiuuouj5f2lsfxlymjpPs4olWTMmiomUoxhqfKjOUbxAuNgpvGcJDm4XPd9peZmGUezjVflNVHvGWPWG5+LtS+2GKm5ircal3cYeeItrsDIkf98J+bKirli+dAucTdO3FWUH80Rexz/Ge3H+Slzg58f3v/7k3aLoYCfgJ+An4CfgJ+An4CfgJ+An4CfgJ+An4Cf/x8//wTBeF1RACIAAA=='),c=>c.charCodeAt(0));
    const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
    const result=new Uint8Array(await new Response(stream).arrayBuffer());
    if(result.length!==8704)throw Error('profile');
    return result;
  }

  let english=false;
  function fail(zh,en){throw Error(english?en:zh);}
  function parse(text){
    let size=0,table,count=0,title='',clipped=0;
    const domain=new Map();
    let line=1;
    const bad=()=>fail('第 '+line+' 行数据格式错误。','Invalid data on line '+line+'.');
    function numbers(words,n){
      if(words.length!==n||words.some(x=>!/^[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?$/i.test(x)))bad();
      const values=words.map(Number);
      if(values.some(x=>!Number.isFinite(x)||Math.abs(x)>65536))bad();
      return values;
    }
    // Bound allocation before splitting user-controlled text into individual lines.
    for(const match of text.matchAll(/[^\r\n]+|\r\n|[\r\n]/g)){
      const row=match[0];
      if(row[0]==='\n'||row[0]==='\r'){line++;continue;}
      if(row.length>4096)bad();
      const str=row.trim();
      if(!str||str.startsWith('#'))continue;
      if(/^TITLE\s/.test(str)){
        const m=str.match(/^TITLE\s+(?:"([^"]*)"|([^"#]+?))\s*(?:#.*)?$/);
        if(!m||count)bad();
        title=(m[1]||m[2]||'').trim();continue;
      }
      const words=str.split('#',1)[0].trim().split(/\s+/),key=words[0];
      if(key==='LUT_1D_SIZE')fail('暂不支持 1D 或混合 LUT。','1D and shaper LUTs are not supported.');
      if(key==='LUT_3D_SIZE'){
        if(table||words.length!==2||!['17','33','65'].includes(words[1]))
          fail('请选择单个 17³、33³ 或 65³ 的 3D LUT。','Choose one 17³, 33³ or 65³ 3D LUT.');
        size=Number(words[1]);table=new Float64Array(3*size**3);continue;
      }
      if(['DOMAIN_MIN','DOMAIN_MAX','LUT_3D_INPUT_RANGE'].includes(key)){
        if(count||domain.has(key))bad();
        domain.set(key,numbers(words.slice(1),key==='LUT_3D_INPUT_RANGE'?2:3));continue;
      }
      if(!table||count>=table.length)bad();
      for(const v of numbers(words,3)){if(v<0||v>1)clipped++;table[count++]=v;}
    }
    if(!table||count!==table.length)fail('色彩数据不完整。','Incomplete LUT data.');
    const range=domain.get('LUT_3D_INPUT_RANGE');
    const low=domain.get('DOMAIN_MIN')||Array(3).fill(range?.[0]??0);
    const high=domain.get('DOMAIN_MAX')||Array(3).fill(range?.[1]??1);
    if((range&&domain.size!==1)||high.some((v,i)=>v-low[i]<1e-12))
      fail('输入范围冲突或无效。','Invalid or conflicting input range.');
    function lookup(rgb){
      const [r,g,b]=rgb.map((v,i)=>clip((v-low[i])/(high[i]-low[i]))*(size-1));
      const x=Math.floor(r),y=Math.floor(g),z=Math.floor(b),i=3*(x+size*(y+size*z));
      const dx=x<size-1?3:0,dy=y<size-1?size*3:0,dz=z<size-1?size*size*3:0;
      const a=r-x,c=g-y,d=b-z;
      const pair=k=>table[k]*(1-a)+table[k+dx]*a;
      const plane=k=>pair(k)*(1-c)+pair(k+dy)*c;
      return [0,1,2].map(j=>clip(plane(i+j)*(1-d)+plane(i+j+dz)*d));
    }
    return {size,title,lookup,clipped:clipped>0||low.some(v=>v>0)||high.some(v=>v<1)};
  }

  function lab(rgb){
    const a=rgb.map(linear);
    const f=t=>t>(6/29)**3?Math.cbrt(t):t/(3*(6/29)**2)+4/29;
    const x=f(dot(a,[.4124564,.3575761,.1804375])/.95047);
    const y=f(dot(a,[.2126729,.7151522,.072175]));
    const z=f(dot(a,[.0193339,.119192,.9503041])/1.08883);
    return [116*y-16,500*(x-y),200*(y-z)];
  }
  // CIEDE2000, used for the two-decimal quality field of the offline format.
  function deltaE([l,a,b],[m,u,v]){
    const rad=Math.PI/180,cos=t=>Math.cos(t*rad),sin=t=>Math.sin(t*rad);
    const factor=q=>Math.sqrt(q**7/(q**7+25**7));
    const gain=1+.5*(1-factor((Math.hypot(a,b)+Math.hypot(u,v))/2));
    const c=Math.hypot(a*gain,b),d=Math.hypot(u*gain,v),C=(c+d)/2;
    const h=(Math.atan2(b,a*gain)/rad+360)%360,k=(Math.atan2(v,u*gain)/rad+360)%360;
    const dh=!c||!d?0:k-h>180?k-h-360:k-h< -180?k-h+360:k-h;
    const H=!c||!d?h+k:(h+k+(Math.abs(h-k)<=180?0:h+k<360?360:-360))/2;
    const T=1-.17*cos(H-30)+.24*cos(2*H)+.32*cos(3*H+6)-.2*cos(4*H-63);
    const L2=((l+m)/2-50)**2,dl=(m-l)/(1+.015*L2/Math.sqrt(20+L2));
    const dc=(d-c)/(1+.045*C),dj=2*Math.sqrt(c*d)*sin(dh/2)/(1+.015*C*T);
    return Math.sqrt(Math.max(0,dl*dl+dc*dc+dj*dj-2*factor(C)*sin(60*Math.exp(-(((H-275)/25)**2)))*dc*dj));
  }

  // Solve (X'X + .01 I) M' = X'Y + .01 I, with three right-hand sides.
  function matrix(rows){
    const a=[0,1,2].map(i=>Array.from({length:6},(_,j)=>i===j%3?.01:0));
    for(const row of rows){
      const x=row.x.map(linear),xy=x.concat(row.dst.map(linear));
      for(let i=0;i<3;i++)for(let j=0;j<6;j++)a[i][j]+=x[i]*xy[j];
    }
    for(let k=0;k<3;k++){
      const pivot=a[k][k];
      for(let j=0;j<6;j++)a[k][j]/=pivot;
      for(let i=0;i<3;i++)if(i!==k){
        const w=a[i][k];
        for(let j=0;j<6;j++)a[i][j]-=w*a[k][j];
      }
    }
    return [3,4,5].map(j=>a.map(row=>row[j]));
  }
  function cell(rgb){
    const [r,g,b]=rgb;
    return round(luma(rgb)*4)*81+round((r-g+1)*4)*9+round((b-(r+g)/2+1)*4);
  }
  function fit(cube,base){
    const rows=[];
    function sample(src){
      const dst=cube.lookup(src),lum=luma(src);
      rows.push({src,dst,lum,delta:luma(dst)-lum});
    }
    for(let i=0;i<729;i++)sample([Math.floor(i/81)/8,Math.floor(i/9)%9/8,i%9/8]);
    for(let i=0;i<=32;i++)sample([i/32,i/32,i/32]);
    const bins=[0];
    for(let i=1;i<16;i++){
      const diffs=rows.filter(r=>Math.abs(r.lum-i/16)<=.045).map(r=>r.delta);
      bins.push(clip(i/16+median(diffs),bins[i-1],1));
    }
    bins.push(1);
    const tone=x=>{const j=Math.min(15,Math.floor(x*16));return bins[j]+(bins[j+1]-bins[j])*(x*16-j);};
    for(const row of rows)row.x=row.src.map(tone);
    const M=matrix(rows);
    const predict=x=>{const y=x.map(linear);return M.map(row=>srgb(clip(dot(y,row))));};
    const payload=new Uint8Array(10560),view=new DataView(payload.buffer);
    payload.set(base.subarray(0,576),1216);payload.set(base.subarray(0,640),1792);
    payload.set(base.subarray(640),2496);
    const coeff=[M[0][1],M[0][2],M[1][0],M[1][2],M[2][0],M[2][1]].map(x=>clip(round(-1024*x),-512,512));
    for(let i=0;i<576;i++){
      const at=1216+2*i;
      view.setInt16(at,clip(view.getInt16(at,true)+coeff[i%6],-32768,32767),true);
    }
    for(let col=0;col<14;col++){
      const start=2496+col*576,end=view.getUint32(start+512,true);
      let prev=view.getUint32(start,true);
      for(let j=1;j<128;j++){
        const offset=start+4*j,gain=clip(tone(j/128)*128/j,.4,2);
        prev=clip(round(view.getUint32(offset,true)*gain),prev,end);
        view.setUint32(offset,prev,true);
      }
    }
    const ratios=[],counts=new Uint16Array(405),sums=new Float64Array(1215);
    for(const row of rows){
      row.pred=predict(row.x);
      const s=spread(row.pred);
      if(s>.12)ratios.push(spread(row.dst)/s);
      const k=cell(row.src);counts[k]++;
      for(let j=0;j<3;j++)sums[k+j*405]+=row.dst[j]-row.pred[j];
    }
    const sat=ratios.length?clip(median(ratios),.5,1.5):1;
    payload.set(base.subarray(576,640),2432);
    for(const offset of [2368,2432])for(let j=8;j<16;j+=2)
      view.setInt16(offset+j,clip(round(view.getInt16(offset+j,true)*sat),-32768,32767),true);
    for(let i=0;i<sums.length;i++)payload[i]=clip(round(sums[i]/(counts[i%405]||1)*126),-63,63);
    const grid=new Int8Array(payload.buffer,0,1215);
    function estimate(rgb,pred=predict(rgb.map(tone))){
      const k=cell(rgb);
      return pred.map((v,i)=>clip(v+grid[k+405*i]/126));
    }
    const mean=rows.reduce((total,r)=>total+deltaE(lab(r.dst),lab(estimate(r.src,r.pred))),0)/rows.length;
    return {payload,estimate,error:round(Number(mean.toFixed(4))*100)};
  }

  // Same software approximation as lut_studies.display_cube, evaluated on the
  // actual packed coefficients. The camera's interpolation is not calibrated.
  function stencil(rgb){
    const [r,g,b]=rgb;
    const y=4*luma(rgb),u=4*(1+r-g),v=4*(1+b-(r+g)/2);
    const i=Math.min(3,Math.floor(y)),j=Math.min(7,Math.floor(u)),k=Math.min(7,Math.floor(v));
    const a=y-i,c=u-j,d=v-k;
    const p=(1-a)*(1-c),q=(1-a)*c,s=a*(1-c),t=a*c;
    return {start:i*81+j*9+k,w:[p*(1-d),p*d,q*(1-d),q*d,s*(1-d),s*d,t*(1-d),t*d]};
  }
  const corners=[0,1,9,10,81,82,90,91];
  function decodeFit(payload,base){
    const view=new DataView(payload.buffer,payload.byteOffset,payload.byteLength);
    const st=new DataView(base.buffer,base.byteOffset,base.byteLength);
    const grid=new Int8Array(payload.buffer,payload.byteOffset,1215);
    const coeff=[0,2,4,6,8,10].map(i=>(view.getInt16(1216+i,true)-st.getInt16(i,true))/1024);
    const sat=median([8,10,12,14].map(i=>view.getInt16(2368+i,true)/st.getInt16(576+i,true)));
    const curve=Array.from({length:129},(_,i)=>
      i/128*view.getUint32(2496+i*4,true)/Math.max(1,st.getUint32(640+i*4,true)));
    function tone(x){
      const f=x*128,i=Math.min(127,Math.floor(f));
      return curve[i]+(f-i)*(curve[i+1]-curve[i]);
    }
    function native(rgb){
      const [r,g,b]=rgb.map(tone),[a,c,d,e,f,h]=coeff;
      const x=[r+a*(r-g)+c*(r-b),g+d*(g-r)+e*(g-b),b+f*(b-r)+h*(b-g)];
      const y=luma(x);
      return x.map(z=>clip(y+(z-y)*sat));
    }
    function estimate(rgb,{start,w}=stencil(rgb)){
      const x=native(rgb);
      for(let j=0;j<8;j++){
        const i=start+corners[j],v=w[j]/126;
        x[0]+=grid[i]*v;x[1]+=grid[i+405]*v;x[2]+=grid[i+810]*v;
      }
      return x.map(v=>clip(v));
    }
    return {grid,native,estimate};
  }

  // Weighted, damped least squares over the eight surrounding grid nodes.
  // The row-sum preconditioner bounds each update even near sparse gamut edges.
  function solveGrid(rows,model){
    const sum=new Float64Array(1215),mass=new Float64Array(405),step=new Float64Array(1215);
    const goals=rows.map(({src,dst,weight,start,w})=>{
      const y=model.native(src);
      for(let j=0;j<8;j++)mass[start+corners[j]]+=weight*w[j];
      return dst.map((v,i)=>(v-y[i])*126);
    });
    for(let pass=0;pass<20;pass++){
      step.fill(0);
      for(let n=0;n<rows.length;n++){
        const {start,w,weight}=rows[n];
        let [a,b,c]=goals[n];
        for(let j=0;j<8;j++){
          const k=start+corners[j];
          a-=w[j]*sum[k];b-=w[j]*sum[k+405];c-=w[j]*sum[k+810];
        }
        for(let j=0;j<8;j++){
          const k=start+corners[j],s=weight*w[j];
          step[k]+=s*a;step[k+405]+=s*b;step[k+810]+=s*c;
        }
      }
      for(let i=0;i<1215;i++)
        sum[i]=clip(sum[i]+(step[i]-.08*sum[i])/(mass[i%405]+.08),-63,63);
    }
    for(let i=0;i<1215;i++)model.grid[i]=round(sum[i]);
  }

  function fitFine(cube,base){
    const original=fit(cube,base).payload,rows=[],validation=[];
    function sample(group,src,weight){
      const dst=cube.lookup(src);
      group.push({src,dst,lab:lab(dst),weight,...stencil(src)});
    }
    for(let r=0;r<=16;r++)for(let g=0;g<=16;g++)for(let b=0;b<=16;b++){
      const rgb=[r/16,g/16,b/16];
      const warm=r>g&&g>b&&r-b<=9;
      sample(rows,rgb,spread(rgb)<.13?3:warm?1.8:1);
    }
    for(let i=1;i<128;i++)if(i%8)sample(rows,[i/128,i/128,i/128],3);
    // Separate selection points, disjoint from the training lattice.
    for(let r=0;r<10;r++)for(let g=0;g<10;g++)for(let b=0;b<10;b++)
      sample(validation,[(r+.35)/10,(g+.45)/10,(b+.55)/10],1);
    for(let i=0;i<64;i++)sample(validation,Array(3).fill((i+.25)/64),1);
    let best;
    function score(payload,refine){
      const model=decodeFit(payload,base);
      if(refine)solveGrid(rows,model);
      const errors=validation.map(row=>deltaE(row.lab,lab(model.estimate(row.src,row)))).sort((a,b)=>a-b);
      const mean=errors.reduce((a,b)=>a+b,0)/errors.length;
      const objective=mean+.2*errors[Math.floor(.95*errors.length)];
      if(!Number.isFinite(objective))throw Error('Invalid fit');
      if(!best||objective<best.objective)
        best={payload,estimate:model.estimate,error:round(mean*100),objective,refined:refine};
    }
    score(original,false);
    if(best.objective<1e-7)return best;
    score(original.slice(),true);
    // Keep native ST axis offsets until their illuminant/sector map is measured.
    // Test a neutral-derived monotone tone with three strengths of matrix/CC1.
    const gains=[1];
    let last=0;
    for(let i=1;i<128;i++){
      last=Math.max(last,luma(cube.lookup(Array(3).fill(i/128))));
      gains.push(clip(last*128/i,.4,2));
    }
    for(const strength of [0,.5,1]){
      const payload=original.slice(),v=new DataView(payload.buffer),st=new DataView(base.buffer);
      for(let col=0;col<14;col++){
        const start=2496+col*576,source=640+col*576,end=st.getUint32(source+512,true);
        let prev=st.getUint32(source,true);
        for(let i=1;i<128;i++){
          prev=clip(round(st.getUint32(source+4*i,true)*gains[i]),prev,end);
          v.setUint32(start+4*i,prev,true);
        }
      }
      function blend(from,to){
        const x=st.getInt16(from,true);
        v.setInt16(to,round(x+(v.getInt16(to,true)-x)*strength),true);
      }
      for(let i=0;i<1152;i+=2)blend(i%576,1216+i);
      for(const start of [2368,2432])for(let j=8;j<16;j+=2)blend(576+j,start+j);
      score(payload,true);
    }
    return best;
  }

  let cube,model;
  self.onmessage=async({data})=>{
    try{
      if(data.file){
        english=data.english;
        if(data.file.size>24*1024*1024)fail('文件超过 24 MB。','File exceeds 24 MB.');
        const text=new TextDecoder('utf-8',{fatal:true}).decode(await data.file.arrayBuffer());
        cube=parse(text);
        model=(data.version===2?fit:fitFine)(cube,await profile());
        self.postMessage({size:cube.size,title:cube.title,clipped:cube.clipped,refined:model.refined,payload:model.payload,error:model.error});
      }else{
        const {pixels,id}=data,fitPixels=new Uint8ClampedArray(pixels.length);
        for(let i=0;i<pixels.length;i+=4){
          const rgb=[pixels[i]/255,pixels[i+1]/255,pixels[i+2]/255];
          const target=cube.lookup(rgb),approx=model.estimate(rgb);
          for(let j=0;j<3;j++){pixels[i+j]=target[j]*255;fitPixels[i+j]=approx[j]*255;}
          fitPixels[i+3]=pixels[i+3];
        }
        self.postMessage({id,pixels,fitPixels},[pixels.buffer,fitPixels.buffer]);
      }
    }catch(e){self.postMessage({failure:e.message});}
  };
}

function cubeMask(label){
  const glyphs={"A":[14,17,17,31,17,17,17],"B":[30,17,17,30,17,17,30],"C":[15,16,16,16,16,16,15],"D":[30,17,17,17,17,17,30],"E":[31,16,16,30,16,16,31],"F":[31,16,16,30,16,16,16],"G":[15,16,16,23,17,17,14],"H":[17,17,17,31,17,17,17],"I":[31,4,4,4,4,4,31],"J":[7,2,2,2,18,18,12],"K":[17,18,20,24,20,18,17],"L":[16,16,16,16,16,16,31],"M":[17,27,21,17,17,17,17],"N":[17,25,21,19,17,17,17],"O":[14,17,17,17,17,17,14],"P":[30,17,17,30,16,16,16],"Q":[14,17,17,17,21,18,13],"R":[30,17,17,30,20,18,17],"S":[15,16,16,14,1,1,30],"T":[31,4,4,4,4,4,4],"U":[17,17,17,17,17,17,14],"V":[17,17,17,17,17,10,4],"W":[17,17,17,17,21,27,17],"X":[17,17,10,4,10,17,17],"Y":[17,17,10,4,4,4,4],"Z":[31,1,2,4,8,16,31],"0":[14,19,21,21,25,17,14],"1":[4,12,4,4,4,4,14],"2":[14,17,1,6,8,16,31],"3":[30,1,1,14,1,1,30],"4":[2,6,10,18,31,2,2],"5":[31,16,30,1,1,17,14],"6":[14,16,30,17,17,17,14],"7":[31,1,2,4,8,8,8],"8":[14,17,17,14,17,17,14],"9":[14,17,17,15,1,1,14],"+":[0,4,4,31,4,4,0],"=":[0,0,31,0,31,0,0],"-":[0,0,0,31,0,0,0]};
  const mask=new Uint8Array(494),scale=label.length<=2?2:1;
  const x=Math.floor((26-(6*label.length-1)*scale)/2),y=Math.floor((19-7*scale)/2);
  [...label].forEach((letter,n)=>glyphs[letter]?.forEach((bits,j)=>{
    for(let i=0;i<5;i++)if(bits&(16>>i))for(let dy=0;dy<scale;dy++)
      mask.fill(255,(y+j*scale+dy)*26+x+(6*n+i)*scale,(y+j*scale+dy)*26+x+(6*n+i+1)*scale);
  }));
  return mask;
}

function packCube(model,name,label,description){
  const utf=new TextEncoder(),title=utf.encode(name),desc=utf.encode(description);
  if(!/[\u3400-\u4dbf\u4e00-\u9fff\u{20000}-\u{2fa1f}]/u.test(name)||title.length>63)
    throw Error(lutText('名称需含中文，最多 63 字节。','Include Chinese characters in the name, up to 63 bytes.'));
  if(!/^[A-Z0-9][A-Z0-9+=-]{0,3}$/.test(label))
    throw Error(lutText('简称用 1～4 位字母或数字，非首位可用 + - =。','Use 1–4 letters or digits. + - = allowed after the first character.'));
  if(!description.trim()||desc.length>240)
    throw Error(lutText('请填写描述，最多 240 字节。','Enter a description, up to 240 bytes.'));
  if(model.payload.length!==10560||!Number.isFinite(model.error))throw Error('Invalid LUT');
  const buf=new Uint8Array(11246+desc.length),dv=new DataView(buf.buffer);
  const put=(i,s)=>buf.set(utf.encode(s),i),num=(i,n)=>dv.setUint32(i,n,true);
  put(0,'PBLF0001');num(8,2);num(12,31);num(16,2);num(20,buf.length);
  put(32,'ILCE-6700');put(48,'2.00');buf.set(title,64);put(128,label);put(136,'PBL_'+label);
  const hash=sha256Hex(new Uint8Array([...title,...model.payload]));
  buf.set(hash.slice(0,32).match(/../g).map(x=>parseInt(x,16)),152);
  num(168,model.error);num(172,494);buf.set(cubeMask(label),192);
  buf.set(model.payload,686);buf.set(desc,11246);
  let crc=0xffffffff;
  for(const b of buf.subarray(64)){
    crc^=b;
    for(let j=0;j<8;j++)crc=(crc>>>1)^((crc&1)?0xedb88320:0);
  }
  num(24,~crc);
  parseLookV2(buf.buffer);
  return buf;
}

// Personal files live at the current origin only. Never store a user's trial photo.
async function localLookDB(action,value){
  const db=await new Promise((resolve,reject)=>{
    const open=indexedDB.open('pb-personal-looks',1);
    open.onupgradeneeded=()=>open.result.createObjectStore('looks',{keyPath:'sha256'});
    open.onsuccess=()=>resolve(open.result);
    open.onerror=open.onblocked=()=>reject(Error('IndexedDB'));
  });
  try{
    return await new Promise((resolve,reject)=>{
      const tx=db.transaction('looks',action==='all'?'readonly':'readwrite'),store=tx.objectStore('looks');
      const request=action==='all'?store.getAll():action==='remove'?store.delete(value):store.put(value);
      tx.oncomplete=()=>resolve(request.result);
      tx.onabort=tx.onerror=()=>reject(tx.error);
    });
  }finally{db.close();}
}
async function rememberLocalLook(item){
  try{await localLookDB('save',{...item,stored:true,savedAt:Date.now()});item.stored=true;}
  catch{shell.toast(lutText('本地存储不可用，仅在本页保留，请导出备份。','Storage unavailable. Export a copy before leaving.'),'wn');}
  lutView.local.set(item.sha256,item);
}
async function restoreLocalLooks(){
  if(lutView.restored)return;
  lutView.restored=true;
  try{
    const entries=await localLookDB('all');
    for(const item of entries.sort((a,b)=>a.savedAt-b.savedAt)){
      if(lutView.local.has(item.sha256)||!(item.file instanceof Blob)||item.file.size>11486)continue;
      try{
        const buf=await item.file.arrayBuffer(),parsed=parseLookV2(buf);
        if(sha256Hex(new Uint8Array(buf))!==item.sha256)continue;
        lutView.local.set(item.sha256,{...item,name:parsed.name,label:parsed.label,description:parsed.desc,
          icon:btoa(String.fromCharCode(...parsed.mask)),thumb:item.thumb?.startsWith('data:image/webp;base64,')?item.thumb:null});
      }catch{}
    }
    if(entries.length&&st.activeTab==='looks')shell.rerender();
  }catch{/* Private browsing can limit local storage. Saving explains the fallback. */}
}
function personalActions(item,close){
  const t=lutText;
  return h('div',{class:'pb-personal-actions'},
    item.cube && h('button',{class:'bt sm',onClick:()=>{close();setTimeout(()=>openCubeStudio(item.cube,item),0);}},t('重新试色','Try again')),
    h('button',{class:'bt sm',onClick:()=>{
      const url=URL.createObjectURL(item.file);
      h('a',{href:url,download:item.label+'.pblook'}).click();
      setTimeout(()=>URL.revokeObjectURL(url),30000);
    }},t('导出 .pblook','Export .pblook')),
    h('button',{class:'bt sm er',onClick:async()=>{
      if(!window.confirm(t('从本浏览器移除 “'+item.name+'”？相机中的外观不受影响。','Remove this browser copy? Camera slots are unaffected.')))return;
      try{
        if(item.stored)await localLookDB('remove',item.sha256);
        lutView.local.delete(item.sha256);close();shell.rerender();
      }catch{shell.toast(t('未能移除本地外观。','Could not remove this look.'),'er');}
    }},t('移除','Remove')));
}

function openCubeStudio(file,previous){
  const t=lutText;
  if(!file.size||file.size>24*1024*1024)return shell.toast(t('请选择不超过 24 MB 的 .cube 文件。','Choose a .cube file up to 24 MB.'),'er');
  let worker,model,urls=[],seq=0,scene=0,thumb='',busy=false;
  const btn=(text,onClick,cls='bt sm')=>h('button',{type:'button',class:cls,onClick},text);
  const status=h('div',{class:'pb-cube-status mut',role:'status'},t('正在本机转换…','Converting locally…'));
  const close=()=>modalDlg.close();
  const field=(id,limit)=>h('input',{id:'cube-'+id,maxLength:limit,autoComplete:'off',class:'inp'});
  const name=field('name',63),english=field('english',100),short=field('label',4),desc=field('desc',240);
  const input=(caption,element)=>h('label',{},caption,element);
  const icon=h('span',{class:'pb-cube-icon'});
  const note=h('div',{class:'pb-cube-error',role:'alert'});
  const confirmSpace=h('input',{type:'checkbox',id:'cube-srgb',checked:!!previous});
  const save=btn(t('保存到我的外观','Save to My Looks'),()=>commit(false),'bt pri');
  const write=btn(t('保存并写入','Save & write'),()=>commit(true),'bt pri');
  const ready=lutReady(installedMap().get(LOOK_ID));
  const left=h('img',{alt:t('原图','Original'),draggable:false});
  const right=h('img',{class:'pb-look-photo',alt:t('转换估算','Estimated result'),draggable:false});
  const leftTag=h('span',{class:'pb-compare-left'}),rightTag=h('span',{class:'pb-compare-right'});
  const bar=h('span',{class:'pb-compare-line'},h('span',{},'‹　›'));
  const slider=h('input',{type:'range',class:'pb-look-slider',min:0,max:100,value:50,
    'aria-label':t('左右对比','Split comparison'),onInput:split});
  const frame=h('div',{class:'pb-look-frame'},left,right,leftTag,rightTag,bar,slider);
  const photo=h('input',{type:'file',hidden:true,accept:'image/jpeg,image/png,image/webp',
    onChange:()=>{const chosen=photo.files[0];photo.value='';if(chosen)preview(-1,chosen);}});
  const scenes=[t('日景','Day'),t('夜景','Night'),t('试自己的图','My photo')].map((text,i)=>
    btn(text,()=>i===2?photo.click():preview(i),''));
  let mode=0;
  const modes=[t('原图 / 转换估算','Original / Estimate'),t('原图 / 原 LUT','Original / LUT'),t('原 LUT / 转换估算','LUT / Estimate')]
    .map((text,i)=>btn(text,()=>{mode=i;compare();},''));
  const gallery=h('div',{class:'pb-cube-gallery'},frame,h('div',{class:'pb-look-picker'},modes),
    h('div',{class:'pb-look-picker'},scenes,photo));
  const edit=h('div',{class:'pb-cube-form'},
    h('div',{class:'pb-cube-identity'},icon,input(t('简称','Label'),short),input(t('中文名称','Chinese name'),name)),
    input(t('英文名称（选填）','English name (optional)'),english),input(t('描述','Description'),desc),
    h('label',{class:'pb-cube-space'},confirmSpace,t('确认这是 sRGB → sRGB 照片 LUT','This is an sRGB → sRGB photo LUT')),
    h('div',{class:'mut'},t('不适用于 Log 还原。试色为软件估算，实拍可能有差异。','Not for Log conversion. Camera results can vary.')),
    note);
  const panel=h('div',{class:'pb-cube-panel'},gallery,edit);
  panel.hidden=true;
  const header=h('div',{class:'dlg-hd pb-look-hd'},h('span',{id:'pb-modal-t'},t('导入 LUT','Import LUT')),
    btn('×',close,'pb-look-close'));
  const footer=h('div',{class:'dlg-ft'},btn(t('取消','Cancel'),close,'bt'),save,ready&&write);
  modalDlg.replaceChildren(header,h('div',{class:'dlg-bd pb-cube'},status,panel),footer);
  modalDlg.showModal();
  const live=()=>modalDlg.open&&header.isConnected;
  modalDlg.addEventListener('close',()=>{seq++;worker?.terminate();},{once:true});
  function split(){
    const n=slider.valueAsNumber;
    frame.style.setProperty('--pos',n+'%');bar.hidden=n===0||n===100;
    leftTag.hidden=n<23;rightTag.hidden=n>64;
  }
  function compare(){
    modes.forEach((b,i)=>b.setAttribute('aria-pressed',String(mode===i)));
    if(!urls.length)return;
    left.src=urls[mode===2?1:0];right.src=urls[mode===1?1:2];
    left.alt=leftTag.textContent=mode===2?t('原 LUT','Source LUT'):t('原图','Original');
    right.alt=rightTag.textContent=mode===1?t('原 LUT','Source LUT'):t('转换估算','Estimate');
    split();
  }
  function validate(){
    save.disabled=write.disabled=true;
    if(!model||busy)return;
    short.value=short.value.toUpperCase();
    icon.replaceChildren(lutIcon({label:short.value,icon:btoa(String.fromCharCode(...cubeMask(short.value)))}));
    try{
      const bytes=packCube(model,name.value.trim(),short.value,desc.value.trim());
      note.textContent='';
      if(!confirmSpace.checked)return;
      save.disabled=write.disabled=false;
      return bytes;
    }catch(e){note.textContent=e.message;}
  }
  edit.addEventListener('input',validate);validate();
  async function commit(toCamera){
    const bytes=validate();if(!bytes)return;
    busy=true;save.disabled=write.disabled=true;
    const parsed=parseLookV2(bytes.buffer);
    const item={file:new File([bytes],parsed.label+'.pblook'),cube:file,thumb,
      sha256:sha256Hex(bytes),bytes:bytes.length,label:parsed.label,name:parsed.name,
      description:parsed.desc,english:english.value.trim(),icon:btoa(String.fromCharCode(...parsed.mask))};
    await rememberLocalLook(item);
    if(!live())return;
    close();lutView.filter='mine';lutView.query='';lookPager.reset();shell.rerender();
    if(toCamera)await stageLook(item);
    else shell.toast(item.stored?t('已保存到本浏览器的「我的外观」。','Saved in this browser.'):t('本次会话可用，请导出备份。','Session only. Export a backup.'),item.stored?'ok':'wn');
  }
  const imageState=h('div',{class:'pb-cube-load',role:'status'});
  frame.append(imageState);
  const canvas=h('canvas');
  const ctx=canvas.getContext('2d',{willReadFrequently:true});
  async function preview(index,local){
    const id=++seq;scene=index;urls=[];
    scenes.forEach((b,i)=>b.setAttribute('aria-pressed',String(i===(index<0?2:index))));
    imageState.hidden=false;imageState.textContent=t('正在试色…','Rendering…');
    try{
      if(local&&(!/^image\/(jpeg|png|webp)$/.test(local.type)||local.size>24*1024*1024))
        throw Error(t('请选择 24 MB 以内的 JPG、PNG 或 WebP。','Choose JPG, PNG or WebP up to 24 MB.'));
      const img=new Image();
      if(!local)img.crossOrigin='anonymous';
      const src=local?URL.createObjectURL(local):sampleUrl({},index?'night':'day',true);
      try{img.src=src;await img.decode();}finally{if(local)URL.revokeObjectURL(src);}
      if(id!==seq||!live())return;
      const scale=Math.min(1,960/Math.max(img.naturalWidth,img.naturalHeight));
      canvas.width=Math.max(1,Math.round(img.naturalWidth*scale));canvas.height=Math.max(1,Math.round(img.naturalHeight*scale));
      ctx.drawImage(img,0,0,canvas.width,canvas.height);
      const pixels=ctx.getImageData(0,0,canvas.width,canvas.height).data;
      worker.postMessage({pixels,id},[pixels.buffer]);
    }catch(e){
      if(id===seq)imageState.textContent=local?t('照片无法读取，请换一张 24 MB 内的 JPG、PNG 或 WebP。','Try a JPG, PNG or WebP under 24 MB.'):t('样片未载入，可试自己的图。','Sample unavailable. Try your photo.');
    }
  }
  function problem(message){
    status.textContent=message;status.classList.add('pb-cube-error');
    save.disabled=write.disabled=true;model=null;worker?.terminate();
  }
  const url=URL.createObjectURL(new Blob(['('+cubeStudioWorker.toString()+')()'],{type:'text/javascript'}));
  try{worker=new Worker(url);}catch(e){problem(t('当前浏览器无法启动转换器。','Could not start converter.'));return;}
  finally{URL.revokeObjectURL(url);}
  worker.onerror=()=>problem(t('无法完成转换，请更换文件或浏览器。','Conversion failed. Try another file or browser.'));
  worker.onmessage=({data})=>{
    if(!live())return;
    if(data.failure)return problem(data.failure);
    if(data.payload){
      model=data;
      const stem=file.name.replace(/\.cube$/i,'');
      const text=(data.title||stem).replace(/[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]/g,'').trim();
      english.value=previous?.english??(/[A-Za-z]/.test(text)?text.slice(0,100):'');
      name.value=previous?.name||(/[\u3400-\u9fff]/.test(text)?text.slice(0,20):'我的外观');
      short.value=previous?.label||(text.toUpperCase().replace(/[^A-Z0-9]/g,'').slice(0,2)||'PB');
      desc.value=previous?.description||('个人调色 · '+text.slice(0,42));
      status.textContent=data.size+'³ · '+(data.refined?t('精细拟合','Fine fit'):t('标准拟合','Standard fit'))+' · '+t('仅在本机处理','On-device only')+' · '+file.name+
        (data.clipped?t(' · 超出范围的颜色会裁切。',' · Out-of-range values are clipped.'):'');
      panel.hidden=false;validate();preview(0);return;
    }
    if(data.id!==seq)return;
    const render=p=>{ctx.putImageData(new ImageData(p,canvas.width,canvas.height),0,0);return canvas.toDataURL('image/webp',.95);};
    urls=[canvas.toDataURL('image/webp',.95),render(data.pixels),render(data.fitPixels)];
    if(scene>=0){
      const small=h('canvas',{width:320,height:Math.round(320*canvas.height/canvas.width)});
      small.getContext('2d').drawImage(canvas,0,0,small.width,small.height);
      thumb=small.toDataURL('image/webp',.85);
    }
    compare();imageState.hidden=true;
  };
  worker.postMessage({file,english:isEn()});
}

function lutDetail(item) {
  const close=()=>modalDlg.close();
  const linked=item.preview && !item.file && !simulatedLooks();
  modalDlg.replaceChildren(
    h('div',{class:'dlg-hd pb-look-hd'},h('span',{},lutText('外观详情','Look details')),
      h('button',{type:'button',class:'pb-look-close','aria-label':m().close,onClick:close},'×')),
    h('div',{class:'dlg-bd pb-look-sheet'},
      item.cover && lookGallery(item),
      h('div',{class:'pb-look-copy'},
        h('div',{id:'pb-modal-t'},lutIcon(item),lookTitle(item)),
        h('p',{},lookDesc(item)),
        h('div',{class:'pb-look-meta mut mono'},
          h('span',{},item.label+' · PBLF v2 · '+shell.fmtBytes(item.bytes)),
          item.file ? (item.stored?lutText('保存在本浏览器','Saved in this browser'):lutText('仅在本页保留','This tab only')) :
            linked && h('a',{href:new URL('/looks/samples/'+(item.cover==='feature'?'?sample='+encodeURIComponent(item.label):'')+'#'+item.label,shell.getBootstrap().remote_ui_base).href,
              target:'_blank',rel:'noopener'},lutText('在线试色 ↗','Try this look ↗'))),
        item.file && personalActions(item,close),
        item.file && shell.guest && h('p',{class:'mut'},lutText('连接相机后如切换了网页地址，可导出 .pblook 再导入。','Export a .pblook to transfer between browser addresses.')))),
    h('div',{class:'dlg-ft'},h('button',{type:'button',class:'bt',onClick:close},m().close),
      (shell.guest || lutReady(installedMap().get(LOOK_ID))) && h('button',{type:'button',class:'bt pri',onClick:()=>{close();stageLook(item);}},m().sndWrite)));
  modalDlg.showModal();
}

async function readLookFile(item,signal) {
  const filename=item.file?.name || item.label+'.pblook';
    let file=item.file;
    if (!file) {
      const base=new URL(shell.getBootstrap().remote_ui_base);
      const r=await fetch(new URL('/'+item.url,base),{credentials:'omit',cache:'no-store',
        redirect:'error',signal:AbortSignal.any([signal,AbortSignal.timeout(12000)])});
      if (!r.ok) throw Error(lutText('下载失败','Download failed'));
      const data=new Uint8Array(await r.arrayBuffer());
      if (data.length!==item.bytes || sha256Hex(data)!==item.sha256)
        throw Error(lutText('外观文件摘要不一致，请刷新目录。','Look checksum mismatch. Refresh the catalog.'));
      file=new File([data],filename);
    }
  return file;
}

async function stageLook(item,slot) {
  if (shell.guest || (!lutReady(installedMap().get(LOOK_ID)) && item?.remember)) {
    if (!item?.remember) return shell.requireCamera();
    try {
      const file=item.file;
      if (file.size>11486) throw Error(lutText('外观文件过大','Look file too large'));
      const buffer=await file.arrayBuffer(), parsed=previewLookFile(buffer);
      const sha256=sha256Hex(new Uint8Array(buffer));
      const local={file,sha256,name:parsed.name,label:parsed.label,bytes:file.size,
        description:parsed.desc,icon:btoa(String.fromCharCode(...parsed.mask))};
      await rememberLocalLook(local);
      shell.rerender();
      lutDetail(local);
    } catch(error) {shell.toast(error.message,'er')}
    return;
  }
  if (!lutReady(installedMap().get(LOOK_ID))) return;
  const dialog=document.getElementById('pb-asset-dlg');
  openLookSlotDialog();
  const input=dialog.querySelector('input[type=file]');
  if (!dialog.open || !input || input.disabled) return;
  if (slot) dialog.querySelector('.pb-slot[value="'+slot+'"]')?.click();
  if (!item) {
    const rows=dialog.querySelectorAll('.ast-row');
    const index=installedMap().get(LOOK_ID).assets?.findIndex(a=>Number(a.slot)===slot);
    const row=rows[index];
    if (row) {
      row.classList.add('pb-selected-asset');
      row.querySelector('button:not(.er)')?.click();
      row.scrollIntoView({block:'nearest'});
    }
    return;
  }
  // Reuse the shell's real choice and submit controls, including its
  // overwrite and readback checks. Keep deletion out of a write dialog.
  const form=input.parentElement;
  form.classList.add('pb-lut-stage');
  if(item.cube){
    // Inventory only tells us whether a slot exists, not which custom banks use it.
    const taken=new Set(installedMap().get(LOOK_ID)?.assets?.map(asset=>Number(asset.slot)));
    const choices=[...form.querySelectorAll('.pb-slot')];
    for(const b of choices)b.disabled=taken.has(Number(b.value));
    const empty=choices.find(b=>!b.disabled);
    if(!empty||choices.length!==10){
      dialog.close();
      shell.toast(lutText('没有可用的空槽，请先管理相机 LUT 槽位。','No empty slot. Manage camera LUT slots first.'),'wn');
      return;
    }
    empty.click();
    form.append(h('span',{class:'mut'},lutText('新转换的 LUT 仅写入空槽，保留已设置的外观。','New conversions use empty slots only.')));
  }
  document.getElementById('pb-asset-hd').textContent=lutText('写入 LUT · 选择槽位','Write LUT · Choose slot');
  const submit=form.querySelector('button.pri');
  const cancel=h('button',{type:'button',class:'bt',onClick:()=>dialog.close()},lutText('取消','Cancel'));
  form.append(h('div',{class:'pb-lut-stage-actions'},cancel,submit));
  const controller=new AbortController();
  const stop=()=>controller.abort();
  dialog.addEventListener('close',stop,{once:true});
  input.disabled=true;
  const status=dialog.querySelector('[role=status]');
  status.textContent=lutText('正在校验外观文件…','Checking look file…');
  try {
    const file=await readLookFile(item,controller.signal);
    if (!input.isConnected || !dialog.open || controller.signal.aborted) return;
    const transfer=new DataTransfer();
    transfer.items.add(file);
    input.files=transfer.files;
    if (item.remember) watchLookImport(dialog,input,file);
    input.dispatchEvent(new Event('change',{bubbles:true}));
  } catch(e) {
    if (!controller.signal.aborted) status.textContent=e.message;
  } finally {
    dialog.removeEventListener('close',stop);
    input.disabled=false;
  }
}

// The shell owns the file parser. Wait for its successful preview before
// adding a local entry. Replacing the file or dismissing the dialog stops it.
function watchLookImport(dialog,input,file) {
  const submit=dialog.querySelector('button.pri');
  const status=dialog.querySelector('[role=status]');
  const observer=new MutationObserver(async()=>{
    if (input.files[0]!==file || !dialog.open) return observer.disconnect();
    if (submit.disabled || !status.querySelector('canvas')) return;
    observer.disconnect();
    try {
      const data=new Uint8Array(await file.arrayBuffer());
      const text=(start,end)=>new TextDecoder().decode(data.slice(start,end)).split('\0')[0];
      const sha256=sha256Hex(data);
      await rememberLocalLook({file,sha256,name:lutName(text(64,128)),label:text(128,136),
        icon:btoa(String.fromCharCode(...data.slice(192,686))),description:text(11246),bytes:data.length});
      if(dialog.open) dialog.addEventListener('close',()=>shell.rerender(),{once:true});
      else shell.rerender();
    } catch(error) { shell.toast(error.message,'er'); }
  });
  observer.observe(submit,{attributes:true,attributeFilter:['disabled']});
  dialog.addEventListener('close',()=>observer.disconnect(),{once:true});
}

function renderLutMarket(container) {
  void restoreLocalLooks();
  if (!st.catalog && !st.catalogLoaded) {
    loadFeatureCatalog().then(() => { if (st.activeTab === 'looks') shell.rerender(); });
    container.replaceChildren(
      h('div', { class: 'sec-hd' }, h('h2', {}, h('span', { class: 'dot ac' }), lutText('LUT 市场', 'LUT Market'))),
      h('p', { class: 'mut pb-lut-empty' }, lutText('正在加载 LUT 市场…', 'Loading LUT Market…')),
    );
    return;
  }
  if (!st.lookCloudStatsLoaded && !simulatedLooks() && st.catalog?.shutter_sound_api) {
    ensureLookCloudStats().then(() => { if (st.activeTab === 'looks') shell.rerender(); });
  }
  const app=installedMap().get(LOOK_ID), ready=lutReady(app), v=lutView;
  const catalog=Array.isArray(st.catalog?.look_assets)?st.catalog.look_assets:[];
  const presets=catalog.filter(a=>a && /^[A-Z0-9][A-Z0-9+=-]{0,3}$/.test(a.label) &&
    /^looks\/v2\/[A-Za-z0-9_-]+\.pblook$/.test(a.url) && /^[a-f0-9]{64}$/.test(a.sha256) &&
    a.bytes>11246 && a.bytes<=11486 && typeof a.name==='string' && typeof a.description==='string' &&
    /^[a-zA-Z0-9+/]{659}=$/.test(a.icon)).map(({name,name_en,label,description,icon,url,bytes,sha256,cover,preview,install_count,favorite_count})=>
      ({name:lutName(name),english:typeof name_en==='string'?name_en:lookNames[label],
        install_count,favorite_count,preview:preview===true,cover:['feature','day','night'].includes(cover)?cover:null,label,description,icon,url,bytes,sha256}));
  const mine=Array.from(v.local.values()).reverse(), q=v.query.trim().toLowerCase();
  const all=[...mine,...presets.filter(p=>!v.local.has(p.sha256))];
  const list=(v.filter==='presets'?presets:v.filter==='mine'?mine:all).filter(item=>
    (v.filter!=='favorites'||v.favs.has(item.sha256)) &&
    [item.name,item.english,item.label,item.description].join(' ').toLowerCase().includes(q));
  if (v.sort==='name') list.sort((a,b)=>a.name.localeCompare(b.name,isEn()?'en':'zh-CN'));
  if (v.sort==='label') list.sort((a,b)=>a.label.localeCompare(b.label));
  if (v.sort==='writes'||v.sort==='favorites') list.sort((a,b)=>lookStats(b)[v.sort]-lookStats(a)[v.sort]);
  const pg=lookPager.slice(list);
  const update=key=>value=>{v[key]=value;lookPager.reset();};
  const fileInput=h('input',{type:'file',accept:'.cube,.pblook',hidden:true,onChange:async e=>{
    const f=e.target.files[0];
    if(!f)return;
    e.target.value='';
    if(/\.cube$/i.test(f.name))return openCubeStudio(f);
    await stageLook({file:f,remember:true});
  }});
  const card=(item,idx)=>{
    const fav=v.favs.has(item.sha256), detail=()=>lutDetail(item);
    const favorite=()=>{
      const favorited=!v.favs.delete(item.sha256);
      if(favorited)v.favs.add(item.sha256);
      localStorage.setItem('pb_lut_favs',JSON.stringify([...v.favs]));
      if(!shell.guest && !item.file && !simulatedLooks() && st.lookCloudStats){
        const prev=st.lookCloudStats[item.sha256]||{install_count:0,favorite_count:0};
        st.lookCloudStats[item.sha256]={...prev,favorite_count:Math.max(0,(prev.favorite_count||0)+(favorited?1:-1))};
      }
      shell.rerender();
      if(!item.file)void reportLookFavorite(item.sha256,favorited);
    };
    const view=lutText('查看','View'), write=lutText('写入','Write');
    const {writes,favorites}=lookStats(item);
    const hasCloud=!item.file && !simulatedLooks() && Boolean(st.lookCloudStats);
    const countLabel=simulatedLooks()?lutText('本次模拟写入','Simulated writes'):
      (hasCloud || item.install_count!=null)?lutText('写入次数','Writes'):lutText('本浏览器成功写入','Verified writes in this browser');
    const favLabel=(hasCloud || item.favorite_count!=null)?lutText('收藏数','Favorites'):lutText('本浏览器收藏','Favorites in this browser');
    return h('article',{class:'pb-lut-card','data-look':item.label},
      h('button',{type:'button',class:'pb-look-detail',onClick:detail,
        'aria-label':view+' · '+item.name},
        item.thumb && h('img',{class:'pb-look-cover',src:item.thumb,alt:''}),
        item.cover && h('img',{class:'pb-look-cover',loading:idx<3?'eager':'lazy',decoding:'async',
          fetchpriority:idx<3?'high':'low',alt:'',
          onError:event=>event.currentTarget.remove(),src:sampleUrl(item,item.cover==='feature'?'thumb':item.cover)}),
        lutIcon(item),
        item.file && h('span',{class:'pb-local-tag'},lutText('本地导入','Local')),
        h('span',{class:'pb-look-caption'},
          lookTitle(item),
          h('span',{class:'pb-look-summary'},lookDesc(item)))),
      h('div',{class:'pb-card-actions'},
        h('span',{class:'pb-lut-usage',title:countLabel,'aria-label':countLabel},
          h('span',{'aria-hidden':'true'},'↓'),h('span',{class:'pb-lut-writes','data-digest':item.sha256,
            'data-total':validCount(item.install_count)},String(writes))),
        h('button',{type:'button',class:'bt sm pb-lut-fav'+(fav?' on':''),'aria-pressed':String(fav),
          title:(fav?lutText('取消收藏','Unfavorite'):lutText('收藏','Favorite'))+' · '+favLabel,onClick:favorite},
          h('span',{'aria-hidden':'true'},fav?'★':'☆'),h('span',{class:'pb-lut-favorites'},String(favorites))),
        h('button',{type:'button',class:'bt sm pb-look-view',onClick:detail},view),
        h('button',{type:'button',class:'bt sm pri',disabled:!ready&&!shell.guest,onClick:()=>stageLook(item)},write)));
  };
  container.replaceChildren();
  append(container,
    h('div',{class:'sec-hd'},
      h('h2',{},h('span',{class:'dot '+(ready?'ok':'wn')}),lutText('LUT 市场','LUT Market'),
        h('span',{class:'tag '+(ready?'ok':'wn')},shell.guest?disconnected():ready?lutText('自定义LUT 已安装','Custom LUT installed'):lutText('请先安装自定义LUT','Install Custom LUT first'))),
      h('div',{class:'row'},fileInput,
        h('button',{type:'button',class:'bt sm pri',title:'sRGB .cube · .pblook',onClick:()=>fileInput.click()},lutText('+ 导入 LUT','+ Import LUT')),
        !ready&&!shell.guest&&
          h('button',{type:'button',class:'bt sm',onClick:()=>shell.openTab('features')},lutText('功能市场','Features')))),
    ready && slotStrip(app,lutText('相机 LUT 槽位','Camera LUT slots'),n=>stageLook(null,n),it=>lutName(it.name)),
    marketToolbar({categories:[['all',lutText('全部外观','All Looks')],['presets',lutText('预设','Presets')],
        ['favorites',lutText('收藏','Favorites')],['mine',lutText('我的外观','My Looks')]],
      selected:v.filter,onCategory:update('filter'),sort:v.sort,onSort:update('sort'),
      sorts:[['default',lutText('默认排序','Default')],['name',lutText('名称排序','Name')],['label',lutText('简称排序','Label')],
        ['writes',lutText('写入最多','Most writes')],['favorites',lutText('收藏最多','Most favorites')]],
      query:v.query,onQuery:update('query'),placeholder:lutText('搜索外观名称、简称或描述…','Search names, labels or descriptions…'),
      count:list.length,kind:lutText('外观','looks')}),
    list.length?h('div',{class:'pb-look-grid'},pg.items.map(card)):
      h('p',{class:'mut pb-lut-empty'},!catalog.length && !v.query && v.filter==='all' ?
        lutText('当前目录暂无新版预设，可导入本地 .cube 或 .pblook。','Import a local .cube or .pblook.') :
        lutText('暂无符合条件的外观','No matching looks')),
    lookPager.renderBar(pg));
}

/* ---- Online Tab 3 (Right-Aligned): 日志与开发 ---- */
function renderDevTab(container) {
  const s = m(), cam = shell.getStatus() || {};
  if (!shell.guest && !shell.trialMarket && (st.devDirty || !st.logs || st.devLoadedGen !== cam.boot_gen || st.devLoadedMode !== cam.dev_mode)) {
    ensureDevData(cam).then(() => { if (st.activeTab === 'dev') shell.rerender(); });
  }
  const logs = st.logs?.records || [];
  const maxMs = Math.max(100, ...logs.map((x) => Number(x.elapsed_ms ?? x.duration_ms ?? 0)));
  const ephName = h('span', { class: 'pb-dev-file mut mono' }, isEn() ? 'No .pb file selected' : '未选择 .pb 文件');
  const ephInp = h('input', {
    type: 'file', style: { display: 'none' }, accept: '.pb,.p67',
    onChange: () => {
      const f = ephInp.files[0];
      ephName.textContent = f ? `${f.name} · ${shell.fmtBytes(f.size)}` : (isEn() ? 'No .pb file selected' : '未选择 .pb 文件');
      ephName.classList.toggle('mut', !f);
    },
  });
  const rvaInp = h('input', { type: 'text', class: 'inp mono pb-dev-rva', value: '0x176cf70', placeholder: '0x...' });
  const admitErrs = logs.filter((x) => x.phase === 'admit' && Number(x.status) !== 0);

  container.textContent = '';
  append(container,
    h('div', { class: 'sec-hd' },
      h('h2', {}, h('span', { class: 'dot ac' }), h('span', { class: 'sec-num' }, '01'), `${s.secLogs} (#${cam.boot_gen})`),
      h('span', { class: 'mut mono' }, isEn() ? `${logs.length} records` : `${logs.length} 条记录`),
    ),
    admitErrs.length > 0 && h('div', { style: { padding: '10px 16px', borderBottom: '1px solid var(--ln)' } },
      h('div', { class: 'pb-alert wn', style: { flexWrap: 'wrap', gap: '8px', alignItems: 'center', justifyContent: 'space-between' } },
        h('span', {}, isEn()
          ? `Boot admission issues: ${admitErrs.map((x) => `${x.app_id} (status=${x.status})`).join(', ')}. Reinstall missing dependencies or clean residual packages on the right.`
          : `开机准入异常：${admitErrs.map((x) => `${x.app_id} (status=${x.status})`).join('、')}。${cam.core_version === '1.0.13' ? '在 PB 1.0.13 中这会触发库存保护（安装报 code=-74），需先通过 USB 移除残留 .pb 文件（或若为 -13 则开启开发者模式）再重启；升级至 PB 1.0.14 可彻底避免此问题。' : '可直接重装缺失的基础依赖，或点击右侧按钮无线清理残留包。'}`),
        cam.core_version !== '1.0.13' && admitErrs.some((x) => Number(x.status) === -19) && h('div', { class: 'row' },
          ...admitErrs.filter((x) => Number(x.status) === -19).map((x) => h('button', {
            type: 'button', class: 'bt sm pri',
            onClick: async (ev) => {
              const btn = ev.currentTarget;
              btn.disabled = true;
              btn.textContent = isEn() ? 'Cleaning…' : '清理中…';
              try {
                await postJson('/api/app/uninstall', { app_id: x.app_id, dry_run: 0 });
                shell.toast(isEn() ? `Removed residual ${x.app_id}` : `已清理残留包 ${x.app_id}`, 'ok');
                await shell.refresh();
              } catch (e) {
                btn.disabled = false;
                btn.textContent = isEn() ? `Clean ${x.app_id}` : `清理 ${x.app_id}`;
                shell.toast((isEn() ? 'Cleanup failed: ' : '清理失败：') + formatApiErr(e), 'er');
              }
            },
          }, isEn() ? `Clean ${x.app_id}` : `清理 ${x.app_id}`)),
        ),
      ),
    ),
    ...logs.map((rec) => {
      const ms = Number(rec.elapsed_ms ?? rec.duration_ms ?? 0);
      const res = rec.event || rec.result || (rec.status === 0 ? 'OK' : 'ERR');
      const tagText = res === 'OK' || !rec.status ? res : `${res} ${rec.status}`;
      const pct = Math.min(100, Math.round((ms / maxMs) * 100));
      return h('div', { class: 'pb-log-row' },
        h('span', { class: 'mono' }, `${rec.app_id} · ${rec.phase}`),
        h('span', { class: 'tag ' + (res === 'OK' ? 'ok' : 'er'), style: { width: 'fit-content' } }, tagText),
        h('div', { class: 'pb-bar-bg pb-log-bar' }, h('div', { class: 'pb-bar-fg', style: { width: pct + '%' } })),
        h('span', { class: 'mut mono', style: { textAlign: 'right' } }, `${ms} ms`),
      );
    }),
    h('div', { class: 'sec-hd' },
      h('h2', {}, h('span', { class: 'dot ' + (cam.dev_mode ? 'ok' : '') }), h('span', { class: 'sec-num' }, '02'), s.secDevLab),
      h('span', { class: 'tag ' + (cam.dev_mode ? 'ok' : '') }, cam.dev_mode ? (isEn() ? 'Enabled' : '已开启') : (isEn() ? 'Off' : '未开启')),
    ),
    !cam.dev_mode
      ? cam.third_party_import
        ? h('p', { class: 'mut', style: { padding: '16px' } }, isEn()
          ? 'Enable Developer Mode on your camera in PowerBox → Advanced, then refresh to import a third-party .pb.'
          : '请在机身 PowerBox → 高级设置中开启开发者模式，刷新后即可导入第三方 .pb。')
        : h('div', { style: { padding: '16px' } },
          h('p', { class: 'mut', style: { margin: '0 0 12px' } }, isEn()
            ? 'Enable Developer Mode in "01 Camera → System Settings" to unlock ephemeral RAM push, read-only memory reads, and service bus snapshots.'
            : '请先在「01 相机管理 → 系统设置」开启开发者模式，以启用 RAM 临时热推、只读内存查表与服务总线快照。'),
          h('button', {
            type: 'button', class: 'bt sm pri',
            onClick: async () => {
              await postJson('/api/config', { dev_mode: 1 });
              shell.toast(isEn() ? 'Developer Mode enabled' : '已开启开发者模式', 'ok');
              await shell.refresh();
            },
          }, isEn() ? 'Enable Developer Mode' : '立即开启开发者模式'),
        )
      : h('div', { class: 'pb-dev-wrap' },
          cam.personal_signing && shell.personalImport && h('div', { class: 'pb-dev-card' },
            h('strong', {}, cam.third_party_import
              ? (isEn() ? 'Third-party plugins · Manual start' : '第三方插件 · 手动启动')
              : (isEn() ? 'Personal plugins · Manual start' : '个人插件 · 手动启动')),
            h('p', { class: 'mut' }, cam.third_party_import
              ? (isEn() ? 'Choose a signed .pb from a trusted source. Stop third-party plugins before disabling Developer Mode.'
                : '选择来源可信的签名 .pb。关闭开发者模式前，请先停用运行中的第三方插件。')
              : isEn()
              ? 'Confirm your signing fingerprint on the camera under Advanced. To change keys, revoke the old key there first. Restart after disabling or revoking.'
              : '首次导入须在机身高级设置中确认签名指纹。更换密钥请先在机身撤销旧密钥。关闭开发者模式或撤销后请重启。'),
            h('label', { class: 'bt sm pri' }, cam.third_party_import
              ? (isEn() ? 'Import third-party .pb' : '导入第三方 .pb')
              : (isEn() ? 'Import personal .pb' : '导入个人 .pb'),
              h('input', { type: 'file', accept: '.pb', style: { display: 'none' },
                onChange: async ev => {
                  const input = ev.currentTarget, file = input.files[0];
                  if (!file) return;
                  input.value = '';
                  try { await shell.personalImport(file, await file.arrayBuffer()); }
                  catch (e) { shell.toast(formatApiErr(e), 'er'); }
                },
              })),
          ),
          h('div', { class: 'pb-dev-card' },
            h('strong', {}, isEn() ? '1. Ephemeral RAM Push (--ephemeral · no flash write, cleared on reboot)' : '1. RAM 沙盒热推（--ephemeral · 不写闪存，重启即清除）'),
            h('div', { class: 'pb-dev-row' },
              ephInp,
              h('button', { type: 'button', class: 'bt sm', onClick: () => ephInp.click() }, isEn() ? 'Choose .pb File' : '选择 .pb 文件'),
              ephName,
              h('button', {
                type: 'button', class: 'bt sm pri',
                onClick: async () => {
                  const f = ephInp.files[0]; if (!f) return shell.toast(isEn() ? 'Select a .pb file first' : '请先选择待调试的 .pb 文件', 'wn');
                  try {
                    await shell.api('/api/install', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream', 'X-PB-Filename': encodeURIComponent(f.name), 'X-PB-Ephemeral': '1' }, body: await f.arrayBuffer() });
                    shell.toast(isEn() ? 'Ephemeral RAM push succeeded (cleared on reboot)' : 'RAM 沙盒热推完成（断电自动清除）', 'ok');
                    await shell.refresh();
                  } catch (e) { shell.toast(formatApiErr(e), 'er'); }
                },
              }, isEn() ? 'Push to Camera RAM →' : '热推至相机 RAM →'),
            ),
          ),
          h('div', { class: 'pb-dev-card' },
            h('strong', {}, isEn() ? '2. Live Read-Only Memory Read (appFw.so RVA)' : '2. 实时只读内存查表 (appFw.so RVA)'),
            h('div', { class: 'pb-dev-row' },
              rvaInp,
              h('button', {
                type: 'button', class: 'bt sm',
                onClick: async () => {
                  try {
                    st.memResult = await shell.api('/api/dev/mem_read', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ rva: rvaInp.value.trim(), length: 16 }) });
                    shell.rerender();
                  } catch (e) { shell.toast(formatApiErr(e), 'er'); }
                },
              }, isEn() ? 'Read 16 Bytes' : '只读 16 字节'),
            ),
            st.memResult && h('div', { class: 'code' }, `RVA ${st.memResult.rva} (${st.memResult.length} B): ${st.memResult.hex}`),
          ),
          h('div', { class: 'code' },
            st.services
              ? `${isEn() ? 'Service Bus' : '服务总线'} · PID ${st.services.pid} · app_bias ${st.services.app_bias}\n` + (st.services.services || []).map((x) => `• ${x.name} v${x.version}` + (x.iface ? ` @ ${x.iface}` : '')).join('\n')
              : (isEn() ? 'No service bus snapshot' : '暂无服务总线快照'),
          ),
        ),
  );
  window.pbReports?.controls(container);
}

/* Keep resource routing online so existing installed shells need no UI update. */
document.getElementById('of-apps')?.addEventListener('click', event => {
  const button = event.target.closest('button');
  const row = button?.closest('.mod-row');
  const appId = row?.dataset.appId || row?.querySelector('.mod-id')?.textContent.split(' · ')[0];
  const tab=appId===LOOK_ID && lutReady(installedMap().get(LOOK_ID)) ? 'looks' :
    appId==='com.powerbox.custom_sound' ? 'sounds' : null;
  if (!tab ||
      !(button?.dataset.action === 'assets' || button?.matches('.mod-act .bt.on'))) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  shell.openTab(tab);
}, true);

// Reuse embedded #of-tab-looks if the shell already provides it; otherwise insert after #of-tab-sounds.
const lookTab = document.getElementById('of-tab-looks') || h('button',{id:'of-tab-looks',type:'button',class:'tab',
  onClick:()=>shell.openTab('looks')});
if (!lookTab.isConnected) document.getElementById('of-tab-sounds')?.after(lookTab);
function markLookTab(selected){
  lookTab.textContent=lutText('04 LUT 市场','04 LUT Market');
  lookTab.setAttribute('aria-current',selected?'page':'false');
}
markLookTab(false);

const confirmation = document.getElementById('pb-confirm');
if (confirmation) {
  new MutationObserver(() => {
    const desc = document.getElementById('pb-confirm-desc');
    if (!confirmation.open || !desc) return;
    const text = coldRebootMessage(desc.textContent);
    if (text !== desc.textContent) desc.textContent = text;
  }).observe(confirmation, {attributes:true, attributeFilter:['open']});
}

function syncRebootTip(tip) {
  const label = tip.querySelector('.tip-pop');
  if (!label) return;
  const text = label.textContent
    .replace('再重启相机。', '再冷重启相机。')
    .replace('提示重启，重启自检', '提示冷重启，开机自检')
    .replace('Set mode to Off and reboot camera.', 'Set mode to Off and cold reboot the camera.');
  if (text === label.textContent) return;
  label.textContent = text;
  tip.querySelector('.tip-btn')?.setAttribute('aria-label', text);
}

function syncAppListExtras(cam) {
  const list = document.getElementById('of-apps');
  if (!list || shell.guest || !cam) return;
  const byId = new Map((cam.apps || []).map((a) => [a.app_id, a]));
  const nativePkgs = new Map(nativePackages(st.catalog).map((p) => [p.app_id, p]));
  for (const row of list.querySelectorAll('.mod-row')) {
    const appId = row.dataset.appId || row.querySelector('.mod-id')?.textContent?.split(' · ')[0]?.trim();
    const app = byId.get(appId);
    if (!app) continue;
    const hotLabel = row.querySelector('.mod-hot')?.firstChild;
    if (hotLabel?.nodeType === Node.TEXT_NODE) {
      if (hotLabel.data === '· 禁用后重启生效') hotLabel.data = '· 禁用后冷重启生效';
      if (hotLabel.data === '· Reboot to stop') hotLabel.data = '· Cold reboot to stop';
    }
    row.querySelectorAll('.mod-hot .tip').forEach(syncRebootTip);
    if (app.needs_reboot) {
      for (const btn of row.querySelectorAll('.mod-act button:disabled')) {
        if (btn.textContent === '待重启生效') btn.textContent = '待冷重启生效';
        if (btn.textContent === 'Reboot Required') btn.textContent = 'Cold Reboot Required';
      }
    }
    if (isNativeFwApp(app)) {
      const dot = row.querySelector('.mod-name .dot');
      if (dot) dot.className = 'dot ' + (app.needs_reboot ? 'wn' : 'ok');
      const statusTag = [...row.querySelectorAll('.mod-name > .tag')].find((el) => el.tagName !== 'BUTTON');
      if (statusTag) {
        statusTag.className = 'tag ' + (app.needs_reboot ? 'wn' : 'ok');
        statusTag.textContent = app.needs_reboot ? (isEn() ? 'Cold reboot required' : '待冷重启生效') : (isEn() ? 'Enabled' : '已启用');
      }
      const hot = row.querySelector('.mod-meta .mod-hot');
      if (hot) hot.textContent = isEn() ? '· Firmware feature' : '· 固件写入';
      const mid = row.querySelector(':scope > .seg, :scope > .mut');
      if (mid) {
        const label = h('div', { class: 'mut', 'data-pb-ext-app': 'native', style: { fontSize: '12px' } },
          isEn() ? 'Switch in camera menu' : '在相机菜单中开关');
        mid.replaceWith(label);
      }
      const act = row.querySelector('.mod-act');
      if (act) {
        const delBtn = act.querySelector('.bt.er');
        for (const btn of [...act.children]) if (btn !== delBtn) btn.remove();
        const pkg = !shell.trialMarket ? nativePkgs.get(app.app_id) : null;
        if (pkg && Number(pkg.version_code) > Number(app.version_code) && !app.needs_reboot) {
          const upBtn = h('button', {
            type: 'button',
            class: 'bt sm pri',
            onClick: () => openNative(pkg, false),
          }, isEn() ? `Update v${pkg.version}` : `更新 v${pkg.version}`);
          if (delBtn) act.insertBefore(upBtn, delBtn); else act.append(upBtn);
        }
        if (pkg && delBtn) {
          const cleanDel = h('button', {
            type: 'button',
            class: 'bt sm er',
            disabled: !!app.needs_reboot,
            onClick: () => openNative(pkg, true),
          }, isEn() ? 'Uninstall' : '卸载');
          delBtn.replaceWith(cleanDel);
        } else if (delBtn) {
          delBtn.disabled = !!app.needs_reboot;
        }
      }
    } else if (app.quarantined) {
      const startBtn = row.querySelector('.mod-act .bt.pri');
      if (startBtn) {
        startBtn.textContent = isEn() ? 'Unquarantine & Start' : '解除隔离并启用';
        startBtn.title = isEn()
          ? 'Auto-quarantined because a previous boot was interrupted during this plugin; click to clear quarantine and start.'
          : '上次开机在执行此功能期间中断，系统已自动隔离保护；点击即可解除隔离并启用。';
      }
    }
  }
}

function syncSystemSettingsExtras(cam) {
  const sw = document.getElementById('of-switches');
  if (!sw) return;
  for (const n of sw.querySelectorAll('[data-pb-ext-sw]')) n.remove();
  if (shell.guest || !cam) return;
  sw.querySelectorAll('.sw-row .tip').forEach(syncRebootTip);

  if (cam.wifi_direct_active > 0 || cam.wifi_guard_active === 1) {
    const wifiSub = sw.firstElementChild?.querySelector('small');
    if (wifiSub) {
      const pmTxt = cam.wifi_pm_rc === 0 ? (isEn() ? ' · PM off' : ' · 禁休眠') : '';
      wifiSub.textContent = cam.wifi_direct_active > 0
        ? (isEn() ? 'Smartphone Direct · keepalive paused' : '手机直连避让中 · 退出后恢复保活')
        : (isEn()
          ? `Keepalive on${pmTxt} · ${cam.wifi_keepalive_probes || 0} probes · ${cam.wifi_reconnect_recoveries || 0}/${cam.wifi_reconnect_attempts || 0}`
          : `常开自愈${pmTxt} · 保活 ${cam.wifi_keepalive_probes || 0} · 恢复 ${cam.wifi_reconnect_recoveries || 0}/${cam.wifi_reconnect_attempts || 0}`);
      wifiSub.style.color = 'var(--ok)';
    }
  }

  if (cam.cold_reboot_supported === 1) {
    const pendingApps = (cam.apps || []).filter((a) => a.needs_reboot === 1);
    const needsReboot = pendingApps.length > 0 || cam.pending_core_status === 'staged';
    const rbTip = isEn()
      ? 'Saves settings and cold reboots the camera automatically. Wi-Fi reconnects in about 20 seconds. Leave the battery in.'
      : '相机会保存设置并自动冷重启，无需取出电池，约 20 秒后重新连接 Wi-Fi。';
    const rbSub = h('small', {}, needsReboot
      ? (isEn() ? 'Pending changes ready. Cold reboot to apply (~20s)' : '有待生效变更，点击一键冷重启（约 20 秒）')
      : (isEn() ? 'Save settings & full cold boot (no battery pull)' : '保存设置并跳过热休眠冷开机，免扣电池'));
    const rbBtn = h('button', {
      type: 'button',
      class: 'bt sm' + (needsReboot ? ' pri' : ''),
      onClick: (ev) => triggerColdReboot(ev.currentTarget, rbSub),
    }, needsReboot ? (isEn() ? 'Cold Reboot Now' : '立即冷重启') : (isEn() ? 'Cold Reboot' : '冷重启'));
    const rbRow = h('div', { class: 'sw-row', 'data-pb-ext-sw': 'reboot' },
      h('div', {},
        h('div', { class: 'sw-hd' },
          h('b', {}, isEn() ? 'Cold Reboot Camera' : '冷重启相机'),
          h('span', { class: 'tip tip-r' },
            h('button', { type: 'button', class: 'tip-btn', 'aria-label': rbTip }, 'i'),
            h('span', { class: 'tip-pop', role: 'tooltip' }, rbTip),
          ),
        ),
        rbSub,
      ),
      rbBtn,
    );
    const anchor = sw.children.length >= 2 ? sw.lastElementChild : null;
    if (anchor) sw.insertBefore(rbRow, anchor);
    else sw.append(rbRow);
  }
}

/* ---- Plug into Shared Camera Shell ---- */
// Carry a selection across pairing. Opening a filtered list never stages a file.
let requestedLook=new URLSearchParams(location.search).get('look');
shell.registerOnlineExtension({
  onBeforeRender: async (camStatus) => {
    if (shell.guest) {
      await loadFeatureCatalog(true);
      if (st.activeTab === 'sounds') await ensureSoundCatalog(true);
      return;
    }
    if (!connectionCounted && !shell.trialMarket && camStatus?.core_version) {
      connectionCounted=true;
      window.pbReports?.record('connect','ok','connect',{core_version:camStatus.core_version});
    }
    const sound = camStatus.apps?.find(app => app.app_id === 'com.powerbox.custom_sound');
    if (sound) { sound.display_name = '自定义快门声'; sound.display_name_en = 'Custom Shutter Sound'; }
    if (shell.trialMarket) {
      await loadFeatureCatalog(true);
      return;
    }
    if (st.activeTab === 'dev') st.devDirty = true;
    const applyLookQuery = () => {
      if (!requestedLook || !Array.isArray(st.catalog?.look_assets)) return;
      const selected = st.catalog.look_assets.find(x => x.label === requestedLook);
      requestedLook = null;
      if (selected) {
        lutView.filter = 'presets'; lutView.query = selected.name; lookPager.reset();
        shell.openTab('looks');
      }
    };
    if (requestedLook || st.booted) {
      await loadFeatureCatalog(st.booted);
      applyLookQuery();
      return;
    }
    st.booted = true;
    if (!st.catalogLoaded) {
      void loadFeatureCatalog().then((changed) => {
        applyLookQuery();
        if (st.activeTab === 'features' || st.activeTab === 'looks') {
          shell.rerender();
        } else if (changed) {
          const live = shell.getStatus?.();
          if (live) {
            const inst = new Map((live.apps || []).map((a) => [a.app_id, a]));
            const cnt = (st.catalog?.packages || []).filter((p) => { if (isLutPart(p)) return false; const c = inst.get(p.app_id); return c && Number(p.version_code) > Number(c.version_code); }).length;
            const badge = document.getElementById('of-tab-features-badge');
            if (badge) {
              if (cnt > 0) { badge.textContent = String(cnt); badge.classList.remove('hide'); }
              else badge.classList.add('hide');
            }
            if (cnt > 0 || renderCoreUpdateBanner()) shell.rerender();
          }
        }
      });
    }
  },
  getUpdateCount: (camStatus) => {
    const inst = new Map((camStatus?.apps || []).map((a) => [a.app_id, a]));
    return (st.catalog?.packages || []).filter((p) => { if(isLutPart(p))return false; const c = inst.get(p.app_id); return c && Number(p.version_code) > Number(c.version_code); }).length;
  },
  getAppUpdate: (app) => {
    if(isLutPart(app))return null;
    const p = (st.catalog?.packages || []).find((x) => x.app_id === app.app_id);
    return p && Number(p.version_code) > Number(app.version_code) ? p : null;
  },
  getCoreUpdate: (camStatus) => {
    const rel = st.catalog?.core_update || st.catalog?.core_release;
    if (!rel || !rel.version_code) return null;
    if (Array.isArray(rel.min_from_versions) && !rel.min_from_versions.includes(camStatus?.core_version)) return null;
    const raw = String(camStatus?.core_version || '2.0.0').replace(/-.*$/, '');
    const parts = raw.split('.').map((x) => parseInt(x, 10) || 0);
    const curCode = (parts[0] || 0) * 10000 + (parts[1] || 0) * 100 + (parts[2] || 0);
    return Number(rel.version_code) > curCode ? rel : null;
  },
  upgradeCore: async (rel) => {
    if (st.catalog?.core_update && rel === st.catalog.core_update) {
      return openCoreUpgradeModal(rel);
    }
    const ok = await shell.confirm(
      isEn() ? `Upgrade PowerBox Core to v${rel.version}` : `升级 PowerBox 核心至 v${rel.version}`,
      (isEn() ? rel.notes_en : rel.notes) || '',
      isEn() ? 'Download & Stage Upgrade' : '下载并写入升级槽',
    );
    if (!ok) return;
    try {
      const base = ((shell.getBootstrap() || {}).remote_ui_base || '').replace(/\/+$/, '');
      const url = /^https?:\/\//i.test(rel.url) ? rel.url : (base + '/' + rel.url.replace(/^\/+/, ''));
      const r = await fetch(url, { cache: 'no-store' });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const bytes = new Uint8Array(await r.arrayBuffer());
      if (rel.sha256 && sha256Hex(bytes) !== rel.sha256) throw new Error('核心升级包 SHA-256 校验不匹配');
      const res = await shell.api('/api/install', {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream', 'X-PB-Filename': encodeURIComponent(rel.filename) },
        body: bytes,
      });
      shell.toast(res?.message || (isEn() ? `Prepared v${rel.version}; power-cycle camera to check version` : `已准备 v${rel.version}，请断电重启查看版本号`), 'ok');
      await shell.refresh();
    } catch (e) { shell.toast(e.message, 'er'); }
  },
  openPkgDetail: openPkgModal,
  renderAcceptance: (host) => {
    const coreBanner = renderCoreUpdateBanner();
    if (coreBanner) append(host, coreBanner);
    const cam = shell.getStatus?.();
    queueMicrotask(() => {
      const live = shell.getStatus?.();
      syncAppListExtras(live);
      syncSystemSettingsExtras(live);
    });
    if (!shell.guest && cam) {
      const pendingApps = (cam.apps || []).filter((a) => a.needs_reboot === 1);
      if (pendingApps.length > 0) {
        const names = pendingApps.map((a) => appDisplayName(a)).join(isEn() ? ', ' : '、');
        const rbNote = h('span', {}, isEn()
          ? `Pending changes ready (${names}). ${cam.cold_reboot_supported === 1 ? 'Click Cold Reboot Now (no battery pull, ~20s reconnect).' : 'Power-cycle the camera to apply.'}`
          : `以下功能需冷重启后生效（${names}）。${cam.cold_reboot_supported === 1 ? '请点击「立即冷重启」，无需取出电池，约 20 秒后自动回连。' : '请断电重启相机生效。'}`);
        const kids = [rbNote];
        if (cam.cold_reboot_supported === 1) {
          kids.push(h('button', {
            type: 'button',
            class: 'bt sm pri',
            onClick: (ev) => triggerColdReboot(ev.currentTarget, rbNote),
          }, isEn() ? 'Cold Reboot Now' : '立即冷重启'));
        }
        append(host, h('div', { style: { padding: '8px 16px', borderBottom: '1px solid var(--ln)' } },
          h('div', { class: 'pb-alert wn', style: { fontSize: '12px', flexWrap: 'wrap', gap: '8px', alignItems: 'center', justifyContent: 'space-between' } },
            ...kids,
          ),
        ));
      }
    }
    if (!st.pendingAcceptance.length) return;
    const s = m();
    append(host,
      h('div', { class: 'sec-hd' },
        h('h2', {}, h('span', { class: 'dot ac' }), s.secAcc),
        h('button', { type: 'button', class: 'bt sm', onClick: () => { st.pendingAcceptance = []; shell.rerender(); } }, s.accClear),
      ),
      ...st.pendingAcceptance.map((item) => h('div', { style: { padding: '11px 16px', borderBottom: '1px solid var(--ln)' } },
        h('div', { class: 'row sp', style: { marginBottom: '5px' } },
          h('strong', {}, item.name),
          h('span', { class: 'tag in' }, item.restart
            ? (isEn() ? 'Verified · Cold reboot to check' : '写入已核验 · 需冷重启验收')
            : (isEn() ? 'Verified · Ready to check' : '安装已核验 · 待实机核对')),
        ),
        h('ul', { class: 'pb-ul', style: { margin: '4px 0 0' } }, ...item.checks.map((c) => h('li', {}, c))),
      )),
    );
  },
  onLeaveOnlineTab: () => { st.activeTab = 'manage'; markLookTab(false); closeActiveSelect?.(false); stopAudio(); },
  renderTab: (tabId, container) => {
    st.activeTab = tabId;
    closeActiveSelect?.(false);
    markLookTab(tabId==='looks');
    if (tabId!=='sounds') stopAudio();
    if (tabId === 'looks') renderLutMarket(container);
    else if (tabId === 'features') renderFeatureMarket(container);
    else if (tabId === 'sounds') renderShutterMarket(container);
    else if (tabId === 'dev') renderDevTab(container);
  },
});
