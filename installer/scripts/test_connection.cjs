// Offline viewport and connection-state tests. Requires playwright-core and Chrome.
const { chromium } = require("playwright-core");
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const read = file => fs.readFileSync(path.join(__dirname, "../internal/web",file));
const html = read("index.html").toString()
  .replace("/*__INLINE_CSS__*/",()=>read("app.css").toString())
  .replace("/*__INLINE_JS__*/",()=>read("app.js").toString())
  .replaceAll("__APP_ICON_DATA_URI__", "data:image/png;base64,"+read("app_icon_128.png").toString("base64"));
(async()=>{
 const browser = await chromium.launch({channel:"chrome",headless:true});
 try {
  for (const [width,height] of [[640,560],[480,420],[440,350],[360,420],[440,336],[480,336]]) {
   const page = await browser.newPage({viewport:{width,height},deviceScaleFactor:2});
   await page.setContent(`<!doctype html><script>
   window.poll = null;
   window.setInterval = fn => window.poll = fn;
   window.calls = []; window.autoCheck = true;
   window.st = {ready_to_connect:true};
   window.webkit={messageHandlers:{pbBridge:{postMessage:({id,method,params})=>{
     if(method==="execute") window.lastExec=JSON.parse(JSON.stringify(params));
     if (method==="privacy" || method==="submit_report" || method==="preferences"){
       const model={usage:true,automatic:true,...params,id:"synthetic",preview:'{"code":"guard_mismatch"}'};
       if(method==="submit_report")model.receipt=params.id;
       return window.__pbOnReply(id,true,model);
     }
     calls.push(method);
     if (method==="set_auto_check") window.autoCheck=params.enabled;
     if(window.responses?.[method]) {
       window.__pbOnReply(id,true,window.responses[method]);
       return;
     }
     const result=method==="app_info"?{core_version:"1.1.2",auto_check:window.autoCheck,component_status:"内置 · 更新未完成"}:method==="inspect"?"连接失败 "+"x".repeat(420):st;
     setTimeout(()=>window.__pbOnReply(id,method!=="inspect",result),5)
   }}}};
   </script>`+html);
   const btn=page.locator("#btnInspect");
   const verify=async(name)=>{
    const sizes=await page.evaluate(()=>[document.documentElement.scrollWidth,document.documentElement.scrollHeight,
      ...["usbStatusPill","connectError"].map(id=>{const el=document.getElementById(id);return el.scrollWidth-el.clientWidth})]);
    if (process.argv[2] && width===640) await page.screenshot({animations:'disabled',path:path.join(process.argv[2],name+".png")});
    if (name==="ready" && height===336) {
      const gap=await page.evaluate(()=>innerHeight-document.querySelector("#btnInspect").getBoundingClientRect().bottom);
      assert.ok(gap<62,"excess blank area "+gap);
    }
    assert.deepEqual(sizes,[width,height,0,0],name+" "+width+" "+sizes);
   };
   await page.waitForSelector("#usbStatusPill.ready");
   await verify("ready");
   await page.click("#support");
   await page.waitForSelector("#privacyDialog[open]");
   assert.equal(await page.isChecked("#usage"),true);
   assert.equal(await page.isChecked("#automatic"),true);
   await page.uncheck("#usage");
   await page.waitForSelector("#usage:not(:checked):enabled");
   await page.check("#usage");
   await page.waitForSelector("#usage:checked:enabled");
   await verify("privacy");
   await page.evaluate(()=>window.responses={journal:{pending:true,message:"上次写入停在 STARTED。未确认退出服务（R30）。"}})
   const countBefore=await page.evaluate(()=>calls.length);
   await page.click("#checkJournal");
   await page.waitForFunction(()=>document.querySelector("#journalNote").textContent.includes("STARTED"));
   assert.deepEqual(await page.evaluate(n=>calls.slice(n),countBefore),["journal"]);
   await verify("journal");
   await page.evaluate(()=>window.responses={});
   await page.click("#sendReport");
   await page.waitForSelector("#sendReport[hidden]",{state:"attached"});
   assert.match(await page.textContent("#reportNote"),/synthetic/);
   await page.click("#closePrivacy");
   await page.click("#updatePref");
   await page.waitForSelector('#updatePref[aria-pressed="false"]');
   assert.ok(!(await page.evaluate(()=>calls.includes("execute")||calls.includes("inspect"))));
   const set=async st=>{
    await page.waitForSelector('#btnInspect:enabled');
    await page.evaluate(async st=>{await window.poll(); window.st=st;await window.poll()},st);
   };
   await set({devices:[{is_msc:true}],lock_busy:true,bench_present:true});
   assert.match(await page.innerText("#connectTitle"),/调试台/);
   assert.match(await page.innerText("#usbStatusText"),/已连接/);
   await verify("bench");
   await btn.click();
   await set({lock_busy:true});
   await verify("locked");
   await set({multiple_cameras:true});await btn.click();
   await set({in_service_mode:true});await btn.click();
   await set({ready_to_connect:true});
   assert.equal(await btn.textContent(),"连接相机");
   assert.equal(await page.evaluate(()=>calls.includes("inspect")),false);
   await set({});
   await verify("manual");
   assert.equal(await btn.textContent(),"强制连接");
   await page.evaluate(()=>{const b=document.getElementById("btnInspect");b.click();b.click()});
   await page.waitForSelector("#connectError:not(.hidden)");
   await verify("error");
   assert.equal(await page.evaluate(()=>calls.filter(m=>m==="inspect").length),1);
   await set({ready_to_connect:true});
   assert.equal(await page.isVisible("#connectError"),false);
   await page.evaluate(()=>{window.st={in_service_mode:true}});
   await btn.click();
   await page.waitForSelector("#btnInspect:enabled");
   assert.equal(await page.evaluate(()=>calls.filter(m=>m==="inspect").length),1);
   await set({});
   await page.evaluate(()=>{window.st={ready_to_connect:true}});
   await btn.click();
   await page.waitForSelector("#connectError:not(.hidden)");
   assert.equal(await page.evaluate(()=>calls.filter(m=>m==="inspect").length),2);
   const baseline=await btn.boundingBox();
   for (const [mode,action] of [["powerbox_installed","repair_upgrade"],["powerbox_installed","recover_l1"],["powerbox_installed","upgrade_1022"],["powerbox_installed","open_market"],["blocked","blocked"],["legacy_powerful6700","migrate"],["stock","install"]]) {
    await page.evaluate(([mode,recommended_action])=>{
      window.responses={inspect:{mode,recommended_action,compat_notes:mode==="stock"?["已兼容现有 PowerBox 功能数据"]:[],identity_sha256:"mock-camera",bundle_sha256:"mock-bundle",retention_id:mode==="stock"?"matched":"",target_core_version:"1.1.2",has_legacy_custom_sound:true,
        close_checks:{rows:mode==="legacy_powerful6700"?[{status:"safe",reason_code:"preserve_silent_audio"}]:[]},
        block_reason:"请检查相机设置。".repeat(40)},execute:{
          status:recommended_action==="recover_l1"?"L1_RECOVERED":["upgrade_1022","repair_upgrade"].includes(recommended_action)?"CARRIER_UPDATED":"INSTALLED",
          verified:true,cold_reboot_triggered:recommended_action==="recover_l1"}};
    },[mode,action]);
    await btn.click();
    await page.waitForSelector("#viewReview:not(.hidden)");
    if (mode==="legacy_powerful6700") assert.match(await page.textContent("#modeSummary"),/静音模式和音频信号保持不变/);
    if (mode==="blocked") {
      await page.waitForSelector("#feedbackDialog[open]");
      await verify("guard-feedback");
      await page.click("#closeFeedback");
    }
    await verify(mode);
    const active=page.locator("#viewReview .primary:visible");
    assert.equal((await active.boundingBox()).y,baseline.y);
    assert.equal(await page.locator("#advancedPanel").count(),0);
    if (["repair_upgrade","upgrade_1022"].includes(action)) {
      assert.equal(await active.textContent(),"一键升级");
      assert.equal(await page.textContent("#modeTitle"),"升级至 PowerBox 1.1.2");
      assert.match(await page.textContent("#modeSummary"),/保留已安装的插件和配置/);
    }
    if (action==="recover_l1") {
      assert.equal(await active.textContent(),"恢复 PowerBox");
      assert.equal(await page.textContent("#modeTitle"),"PowerBox 已暂停启动");
      assert.match(await page.textContent("#modeSummary"),/保留已装功能与设置/);
      await verify("recover-l1");
      const count=await page.evaluate(()=>calls.filter(m=>m==="execute").length);
      await active.click();
      await page.waitForSelector("#viewDone:not(.hidden)");
      assert.equal(await page.evaluate(()=>calls.filter(m=>m==="execute").length),count+1);
      assert.deepEqual(await page.evaluate(()=>window.lastExec),{action,expected_identity:"mock-camera",expected_bundle:"mock-bundle",expected_retention:""});
      assert.equal(await page.textContent("#doneTitle"),"已重置启动保护计数");
      await verify("recover-l1-done");
      await page.click("#btnDoneReset");
    } else if (action==="repair_upgrade") {
      assert.match(await page.textContent("#modeSummary"),/启动异常/);
      await verify("repair-upgrade");
      const before=await page.evaluate(()=>calls.filter(m=>m==="execute").length);
      await active.click();
      await page.waitForSelector("#viewDone:not(.hidden)");
      assert.equal(await page.evaluate(()=>calls.filter(m=>m==="execute").length),before+1);
      assert.deepEqual(await page.evaluate(()=>window.lastExec),{action,expected_identity:"mock-camera",expected_bundle:"mock-bundle",expected_retention:""});
      assert.equal(await page.textContent("#doneTitle"),"已写入 PowerBox 1.1.2");
      assert.match(await page.textContent("#doneMessage"),/检查 PowerBox 菜单/);
      await verify("repair-upgrade-done");
      await page.click("#btnDoneReset");
    } else if (action==="upgrade_1022") {
      assert.match(await page.textContent("#modeSummary"),/市场连接/);
      await verify("upgrade1022");
      await active.click();
      await page.waitForSelector("#viewDone:not(.hidden)");
      assert.deepEqual(await page.evaluate(()=>window.lastExec),{action,expected_identity:"mock-camera",expected_bundle:"mock-bundle",expected_retention:""});
      assert.equal(await page.textContent("#doneTitle"),"已写入 PowerBox 1.1.2");
      await page.click("#btnDoneReset");
    } else if (mode==="stock") {
      assert.equal(await active.textContent(),"安装 PowerBox");
      assert.match(await page.textContent("#modeSummary"),/当前相机支持安装/);
      await active.click();
      await page.waitForSelector("#viewDone:not(.hidden)");
      await verify("done");
      assert.deepEqual(await page.evaluate(()=>window.lastExec),{action,expected_identity:"mock-camera",expected_bundle:"mock-bundle",expected_retention:"matched"});
      assert.equal((await page.locator("#btnOpenMarketDone").boundingBox()).y,baseline.y);
    } else await page.click("#btnBackConnect");
   }
   await page.click("#btnDoneReset");
   await page.evaluate(()=>{window.responses=null;window.webkit.messageHandlers.pbBridge.postMessage=()=>{};});
   await page.evaluate(()=>document.querySelector("#btnReinspect").click());
   await verify("progress");
   await page.evaluate(()=>window.__pbOnProgress("说明".repeat(300)));
   await page.click(".log-toggle summary");
   await verify("log");
   console.log(width,height,"PASS");
   await page.close();
  }
 } finally {await browser.close()}
})().then(()=>process.exit(0),e=>{console.error(e);process.exit(1)});
