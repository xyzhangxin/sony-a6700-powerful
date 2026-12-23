// Desktop preview only. The underlying UI still handles every button and view.
const el = id => document.getElementById(id);
const scenarios = {
  install: ["原厂新装", "stock", "install", "点击右侧「连接相机」走完整流程，或用上方按钮直接跳页。"],
  retained: ["保留资源重装 · #44", "stock", "install", "模拟已确认的插件字段组合，保留素材及 FL23 私有配置。"],
  migrate: ["旧版迁移", "legacy_powerful6700", "migrate", "从 Powerful6700 迁移，检测到旧版自定义快门声。"],
  prepare: ["迁移前设置受阻", "legacy_powerful6700", "prepare_required", "同时检查外观和 FTP 阻止提示。重新检测可模拟问题解除。"],
  upgrade: ["升级 · 1.0.22", "powerbox_installed", "upgrade_1022", "检查旧基座升级和功能市场连接提示。"],
  repair: ["修复升级 · 1.0.23 / 24", "powerbox_installed", "repair_upgrade", "保留插件和配置，模拟启动异常时的修复流程。"],
  recover: ["恢复启动保护", "powerbox_installed", "recover_l1", "模拟连续异常启动，恢复菜单和无线连接。"],
  installed: ["已安装最新版", "powerbox_installed", "open_market", "打开功能市场只记录目标地址，不会启动浏览器。"],
  blocked: ["未知校验差异", "blocked", "blocked", "模拟 FL23 未知字段。可查看故障报告或重新检测。"]
};
for (const [id, [title]] of Object.entries(scenarios)) el("scene").add(new Option(title, id));
const pages = {prepare:"连接",features:"检测结果",progress:"进度",result:"完成"};
const targets = {install:"INSTALLED",migrate:"MIGRATED",upgrade_1022:"CARRIER_UPDATED",repair_upgrade:"CARRIER_UPDATED",recover_l1:"L1_RECOVERED",open_market:"ALREADY_INSTALLED"};
const labels = {install:"安装",migrate:"迁移",upgrade_1022:"升级",repair_upgrade:"修复升级",recover_l1:"恢复启动保护"};
const buttons = [...document.querySelectorAll("[data-page]")];
let frame, session, destination, paused = false, waiting = null;
let prefs = {usage:true,automatic:true}, autoCheck = true, revision = 0, report = {}, sequence = 0;
function log(kind, text, level="") {
  const row = document.createElement("div");
  row.className="entry";
  row.dataset.level=level;
  for (const [tag,content] of [["time",new Date().toLocaleTimeString("zh-CN",{hour12:false})],["span",kind],["div",text]]) {
    const node=document.createElement(tag);
    node.textContent=content;
    row.append(node);
  }
  const history=el("history");
  history.append(row);
  if(history.childElementCount>150) history.firstChild.remove();
  history.scrollTop=history.scrollHeight;
  el("count").textContent=history.childElementCount;
}
el("clear").onclick=()=>{el("history").replaceChildren();el("count").textContent="0";};
function mark(page) {
  for(const b of buttons) b.setAttribute("aria-current",String(b.dataset.page===page));
}
function size() {
  const [width,height]=el("size").value.split(" × ");
  frame.width=width;
  frame.height=height;
}
function setPaused(value) {
  paused=value;
  el("pause").textContent=paused?"继续":"暂停";
  el("step").disabled=!waiting;
  if(waiting) {
    clearTimeout(waiting.timer);
    if(!paused) waiting.timer=setTimeout(waiting.release,Number(el("speed").value));
  }
}
el("speed").onchange=()=>setPaused(paused);
el("pause").onclick=()=>setPaused(!paused);
el("step").onclick=()=>{setPaused(true);waiting?.release();};
function advance() {
  return new Promise(resolve=>{
    const gate={release(){
      if(gate!==waiting)return;
      clearTimeout(gate.timer);
      waiting=null;
      el("step").disabled=true;
      resolve();
    }};
    waiting=gate;
    setPaused(paused);
  });
}
function show(page) {
  if(waiting)clearTimeout(waiting.timer);
  waiting=null;
  setPaused(page==="progress");
  destination=page;
  const [label,,action,help]=scenarios[el("scene").value];
  el("description").textContent=el("silent").checked && ["install","migrate"].includes(action)
    ? "静音不改变流程。新装保持原状，旧版迁移仅兼容已知音频双槽差异。" : help;
  document.querySelector('[data-page="result"]').disabled=!targets[action];
  session=null;
  frame=document.createElement("iframe");
  frame.title="PowerBox 助手界面";
  size();
  frame.srcdoc=documentHTML;
  log("场景",label+" · "+(pages[page]||(page==="feedback"?"意见反馈":"诊断与更新")));
  el("preview").replaceChildren(frame);
}
el("size").onchange=size;
el("scene").onchange=()=>show("prepare");
el("silent").onchange=()=>show("prepare");
el("usb").onchange=()=>show("prepare");
el("outcome").onchange=()=>{
  log("结果",el("outcome").selectedOptions[0].text);
  if(el("outcome").value==="update"||session?.issue) {
    if(session)session.issue=el("outcome").value==="update"?"index_http_404":"";
    session?.refreshMeta?.();
  }
  if(el("outcome").value==="upload"&&!report.id) makeReport("inspect","usb_timeout");
};
el("reset").onclick=()=>{
  prefs={usage:true,automatic:true};autoCheck=true;revision=0;report={};
  show("prepare");
};
for (const b of buttons) b.onclick=()=>show(b.dataset.page);

function makeReport(action,code) {
  const id="DEV-"+String(++sequence).padStart(4,"0");
  report={id,preview:JSON.stringify({simulation:true,feedback_id:id,diagnostic:{
    app_version:"1.1.0",core_version:"1.1.2",action,error_code:code,
    stage_id:"pba."+action+"."+code,events:session?.events.slice(-12)||[]
  }})};
  log("模拟故障",code+" · "+id,"error");
  if(prefs.automatic) {
    if(el("outcome").value==="upload")log("模拟上传","服务未确认接收","error");
    else {report.receipt=id;log("模拟上传",id,"success");}
  }
}
function makeSession(win) {
  if(win!==frame.contentWindow) throw new Error("预览已重置");
  const key=el("scene").value;
  const [,mode,action]=scenarios[key];
  const usb=el("usb").value;
  let connected=usb==="ready"||usb==="win"||usb==="driver";
  let driver=usb==="win";
  let reviewed=false;
  let currentPage="prepare";
  const now=performance.now();
  const sim={events:[],issue:el("outcome").value==="update"?"index_http_404":""};
  session=sim;
  const active=()=>session===sim;
  const outcome=()=>el("outcome").value;
  function fail(method,code,message) {
    makeReport(method,code);
    throw new Error(message);
  }
  function host(manual) {
    if(usb==="slow"&&manual)connected=true;
    if(usb==="scan") {
      if(manual)makeReport("check_host","usb_scan");
      throw new Error("系统 USB 列表读取失败");
    }
    return {platform:["driver","win"].includes(usb)?"windows":"macos",
      ready_to_connect:connected,lock_busy:usb==="busy"||usb==="bench",bench_present:usb==="bench",
      multiple_cameras:usb==="multiple",in_service_mode:usb==="service",
      driver_ready:usb!=="driver"||driver,winusb_installed:driver};
  }
  function review() {
    const r={mode,recommended_action:action,target_core_version:"1.1.2",identity_sha256:"preview",bundle_sha256:"demo-"+revision};
    if(key==="retained")Object.assign(r,{compat_notes:["已识别保留资源"],retained_cp_rule:"preview",retention_id:"demo"});
    if(key==="migrate")r.has_legacy_custom_sound=true;
    if(el("silent").checked && key==="migrate")r.close_checks={rows:[{id:"sound",reason_code:"preserve_silent_audio",status:"safe"}]};
    if(key==="prepare") {
      if(reviewed)r.recommended_action="migrate";
      else {
        r.ap_creative_look_error="当前使用扩展外观，请先选择 ST。";
        r.close_checks={rows:[{name:"FTP 传输",status:"blocked",reason:"传输尚未结束，请等待相机空闲。"}]};
        makeReport("inspect","settings");
      }
    }
    if(key==="blocked") {
      r.block_reason="FL23 扇区 15 偏移 164 与已知状态不匹配。已停止安装。";
      makeReport("inspect","guard_mismatch");
    }
    reviewed=true;
    return r;
  }
  function done(a) {
    const installed=a==="open_market";
    const out=outcome();
    const r={status:targets[a],verified:true,target_core_version:"1.1.2",
      market_url:"https://pb.susukele.com/"+(installed?"":a==="migrate"?"welcome/?from=migrate":"welcome/"),
      cold_reboot_triggered:!installed&&!["exit","reboot"].includes(out),storage_driver_restored:driver&&out!=="restore"};
    if(!installed) {
      if(out==="exit")r.cleanup_warning="服务退出未确认，请拔下 USB 后正常关机重开。";
      if(out==="restore")r.driver_restore_warning="Windows 读卡驱动恢复失败，请重新尝试。";
      if(["exit","restore","reboot"].includes(out))makeReport(a,out);
      driver=out==="restore";
    }
    return r;
  }
  async function steps(lines) {
    for(const line of lines) {
      if(!active())return;
      win.__pbOnProgress(line);
      sim.events.push({step:line,elapsed_ms:Math.round(performance.now()-now)});
      log("进度",line);
      await advance();
    }
  }
  async function request(method,p={}) {
    if(!active())return;
    switch(method) {
      case "app_info":return {core_version:"1.1.2",component_issue:sim.issue,component_status:revision?"已验证 "+revision:"内置",auto_check:autoCheck};
      case "set_auto_check":autoCheck=p.enabled;log("偏好","自动检查已"+(autoCheck?"开启":"关闭"));return {};
      case "page_view":
        currentPage=p.page;
        mark(currentPage);
        log("页面",pages[currentPage]+(prefs.usage?" · page_view":" · 统计已关"));
        return true;
      case "check_host":return host(p.manual);
      case "inspect":
        if(!connected)fail(method,"device_missing","未检测到大容量存储相机，请检查 USB 模式和数据线。");
        if(usb==="driver"&&!driver) {
          await steps(["正在通过管理员权限配置 WinUSB 驱动…","正在等待 Windows 重新识别相机和驱动…"]);
          if(!active())return;
          driver=true;
        }
        await steps(["正在打开相机 USB 接口…","正在等待相机进入服务模式…"]);
        if(!active())return;
        if(outcome()==="inspect")fail(method,"usb_timeout","等待相机服务模式超时，请重新连接。");
        await steps(["正在读取相机状态…","正在检查核心版本和兼容规则…"]);
        if(active())return review();
        return;
      case "execute": {
        if(!labels[p.action]||p.expected_identity!=="preview"||p.expected_bundle!=="demo-"+revision)
          throw new Error("适配集已更新，请重新检测");
        const lines=["正在持锁重新核对相机当前状态…"];
        if(p.action==="migrate")lines.push("正在复原旧版修改…","正在独立回读核验机身已复原完毕…");
        lines.push(p.action==="recover_l1"?"正在恢复启动保护计数…":"正在原子写入 PowerBox 核心…","正在独立回读核对写入结果…");
        await steps(lines);
        if(!active())return;
        if(outcome()==="write")fail(p.action,"readback_failed","写入后回读不一致，结果未确认。已停止操作。");
        await steps(["正在退出相机服务…",...(["exit","reboot"].includes(outcome())?[]:["正在触发相机安全冷重启…"])]);
        if(!active())return;
        log("模拟完成",labels[p.action]+" · 已回读","success");
        return done(p.action);
      }
      case "restore_storage_driver":
        await steps(["正在恢复 Windows 原生读卡驱动…","正在检查读卡驱动状态…"]);
        if(!active())return;
        driver=false;
        return {message:"已恢复 Windows 原生读卡驱动，现在可正常访问 SD 卡。"};
      case "open_url":log("拦截跳转",p.url);return {opened:false};
      case "journal":return {pending:true,message:"模拟记录 · 上次写入停在 STARTED。已暂停相机操作。"};
      case "privacy":return {...prefs,...report};
      case "preferences":prefs={...p};log("偏好","统计"+(prefs.usage?"开":"关")+" · 自动报告"+(prefs.automatic?"开":"关"));return {...prefs,...report};
      case "feedback": {
        if(outcome()==="upload")throw new Error("服务未确认接收，请保留本地记录");
        const receipt="DEV-"+String(++sequence).padStart(4,"0");
        log("模拟反馈",receipt+" · "+p.images.length+" 张截图","success");
        if(p.id&&!p.description&&!p.images.length)report.receipt=p.id;
        return {receipt:p.id&&!p.description&&!p.images.length?p.id:receipt};
      }
      case "submit_report":
        if(outcome()==="upload")throw new Error("服务未确认接收，请保留本地记录");
        if(!report.id||p.id!==report.id)throw new Error("请重新预览报告");
        report.receipt=p.id;
        log("模拟上传",p.id,"success");
        return {...prefs,...report};
      case "refresh_components":
        if(outcome()==="update")fail(method,"index_http_404","更新未完成，继续使用已验证的组件。");
        revision++;
        log("组件","已切换到模拟修订 "+revision,"success");
        return {status:"已验证 "+revision,changed:true};
      default:throw new Error("未支持的模拟操作 "+method);
    }
  }
  function mount(ui) {
    sim.refreshMeta=ui.loadMeta;
    win.setTimeout(()=>{
      if(!active())return;
      const doc=win.document;
      el("logo").src=doc.querySelector(".logo").src;
      const dialog=doc.getElementById("privacyDialog");
      new win.MutationObserver(()=>{if(active())mark(dialog.open?"privacy":currentPage);}).observe(dialog,{attributes:true,attributeFilter:["open"]});
      const feedback=doc.getElementById("feedbackDialog");
      new win.MutationObserver(()=>{if(active())mark(feedback.open?"feedback":currentPage);}).observe(feedback,{attributes:true,attributeFilter:["open"]});
      if(destination==="feedback")doc.getElementById("feedback").click();
      else if(destination==="privacy") {
        if(!report.id)makeReport("inspect","usb_timeout");
        doc.getElementById("support").click();
      } else if(destination==="features")ui.renderReview(review());
      else if(destination==="progress") {
        if(labels[action]) {ui.renderReview(review());ui.runExecute(action);}
        else {connected=true;ui.runInspect();}
      } else if(destination==="result"&&targets[action]) {
        ui.renderReview(review());
        ui.renderDone(done(action));
      }
    },0);
  }
  return {request,mount};
}
// Keep the existing Windows loopback window lifecycle alive without device RPC.
if(window.__PB_TOKEN__) {
  const t=encodeURIComponent(window.__PB_TOKEN__);
  const life=new EventSource("/api/lifecycle?t="+t);
  addEventListener("pagehide",()=>{life.close();navigator.sendBeacon("/api/bye?t="+t);});
}
show("prepare");
