// Test the same generated HTML the native preview loads. No device or cloud.
const {chromium}=require("playwright-core");
const assert=require("node:assert/strict");
const path=require("node:path");
const {pathToFileURL}=require("node:url");
const out=path.resolve(process.argv[2]);
(async()=>{
 const browser=await chromium.launch({channel:"chrome",headless:true});
 try{
  const p=await browser.newPage({viewport:{width:1000,height:798}});
  p.setDefaultTimeout(5500);
  const failures=[];
  p.on("pageerror",e=>failures.push(e.message));
  p.on("request",r=>{if(/^https?:/.test(r.url()))failures.push(r.url());});
  p.on("popup",()=>failures.push("unexpected popup"));
  await p.goto(pathToFileURL(path.join(out,"preview.html")).href);
  const inner=p.frameLocator("iframe");
  const view=id=>inner.locator("#"+id);
  const wait=id=>view(id).waitFor({state:"visible"});
  const click=id=>view(id).click();
  const change=(id,v)=>p.selectOption("#"+id,v);
  const jump=async name=>{await p.click('[data-page="'+name+'"]');await p.locator('[data-page="'+name+'"][aria-current=true]').waitFor();};
  const capture=name=>p.screenshot({path:path.join(out,name+".png")});
  await wait("btnInspect");await capture("start");
  await change("speed","150");
  for(const [usb,word] of Object.entries({absent:"检查 USB",slow:"检查 USB",busy:"访问权",bench:"调试台",multiple:"一台相机",service:"服务模式",scan:"无法读取",driver:"已就绪",win:"已就绪",ready:"已就绪"})){
    await change("usb",usb);
    await view("connectTitle").filter({hasText:word}).waitFor();
    if(usb==="slow"){await click("btnInspect");await wait("viewReview");}
    if(usb==="win"){await click("btnRestoreWinDriver");await wait("viewConnect");}
  }
  console.log("PASS 10 USB states and driver restoration");
  const scenes=await p.locator("#scene option").evaluateAll(options=>options.map(o=>o.value));
  for(const scene of scenes){
   await change("scene",scene);
   await wait("btnInspect");
   await click("btnInspect");
   await wait("viewReview");
   if(scene==="retained"){
    assert.match(await view("modeSummary").innerText(),/只装回基座.*保留插件.*CP 参数/);
    await capture("retained");
   }
   if(scene==="install"||scene==="migrate"){
     await p.check("#silent");
     await jump("features");
     await wait("viewReview");
     if(scene==="install")assert.equal(await view("btnPrimaryAction").textContent(),"安装 PowerBox");
     else {
     assert.equal(await view("btnPrimaryAction").textContent(),"确认迁移");
     assert.match(await view("modeSummary").innerText(),/静音/);
     await capture("silent");
     }
   }
   if(scene==="prepare"){await wait("blockerList");await click("btnReinspect");await wait("btnPrimaryAction");}
   if(scene==="blocked"){
    await wait("feedbackDialog");await view("formStatus").filter({hasText:"已收到日志"}).waitFor();
    await view("description").fill("本地模拟反馈");
    await view("images").setInputFiles(path.join(out,"start.png"));
    await inner.locator("#tiles img").waitFor();await capture("guard");
    await change("outcome","upload");await click("submitFeedback");await view("formNote").filter({hasText:"未确认"}).waitFor();
    await change("outcome","ok");await click("submitFeedback");await view("formNote").filter({hasText:"反馈已收到"}).waitFor();
    await click("closeFeedback");await wait("btnReinspect");assert.equal(await view("btnPrimaryAction").isVisible(),false);}
   else{
    await click("btnPrimaryAction");
    if(scene!=="installed") await wait("viewDone");
    assert.match(await p.locator("#history").textContent(),/拦截跳转/);
   }
   console.log("PASS",scene);
  }
  await change("scene","install");
  await jump("progress");await wait("viewProgress");
  const step=await view("progressCurrent").textContent();
  await p.waitForTimeout(300);
  assert.equal(await view("progressCurrent").textContent(),step);
  await p.click("#step");
  await view("progressCurrent").filter({hasText:"写入"}).waitFor();
  await inner.locator(".log-toggle summary").click();await capture("stepping");
  await p.click("#pause");await wait("viewDone");
  await jump("progress");await p.click("#reset");await wait("viewConnect");
  await p.waitForTimeout(950);await wait("viewConnect");
  await change("outcome","inspect");await click("btnInspect");await wait("connectError");
  await change("outcome","write");await jump("features");await click("btnPrimaryAction");await wait("errorToast");
  for(const value of ["exit","reboot","restore"]){
   await change("outcome",value);await jump("result");await wait("viewDone");
   if(value!=="restore") {
     await view("doneMessage").filter({hasText:"断电重启"}).waitFor();await capture(value);
   }
   if(value==="reboot")assert.match(await view("doneMessage").innerText(),/关机/);
   else await wait("doneWarningBox");
  }
  await click("btnRestoreWinDriverDone");await wait("viewDone");
  await jump("privacy");await wait("privacyDialog");await capture("diagnostics");
  assert.equal(await view("automatic").isChecked(),true);
  await view("usage").uncheck();await view("automatic").uncheck();await click("closePrivacy");
  await change("scene","blocked");await p.click('[data-page="features"]');await wait("feedbackDialog");
  await view("submitFeedback").filter({hasText:"上传失败日志"}).waitFor();
  await click("submitFeedback");await view("formNote").filter({hasText:"反馈已收到"}).waitFor();
  await click("closeFeedback");await change("scene","install");await wait("viewConnect");
  await change("outcome","update");await wait("updateWarning");await capture("update");
  await click("updateWarning");await click("checkUpdates");await view("updateNote").filter({hasText:"更新未完成"}).waitFor();
  await change("outcome","ok");await click("checkUpdates");await view("updateNote").filter({hasText:"已更新"}).waitFor();
  await click("closePrivacy");await wait("viewConnect");
  for(const size of ["640 × 560","440 × 336","360 × 420","480 × 420","480 × 336"]){
    await change("size",size);
    assert.equal(await view("btnInspect").isVisible(),true);
    assert.equal(await inner.locator("body").evaluate(b=>b.scrollWidth<=b.clientWidth),true);
  }
  assert.deepEqual(failures,[]);
  console.log("PASS direct navigation, pause/step, cancellation, all outcomes, privacy controls, 5 sizes, no HTTP or popup");
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
