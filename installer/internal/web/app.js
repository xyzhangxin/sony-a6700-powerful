(() => {
  const $ = (id) => document.getElementById(id);

  let currentInspect = null;
  let currentDoneURL = "https://pb.susukele.com/";
  const MARKET_URL = "https://pb.susukele.com/";
  let busy = false;

  const pendingCalls = new Map();
  let nextReqId = 1;

  window.__pbOnReply = (id, ok, payload) => {
    const entry = pendingCalls.get(id);
    if (!entry) return;
    pendingCalls.delete(id);
    if (ok) entry.resolve(payload);
    else entry.reject(new Error(typeof payload === "string" ? payload : (payload && payload.error) || "操作失败"));
  };

  window.__pbOnProgress = (message) => {
    $("progressCurrent").textContent = message;
    const box = $("progressLog");
    const ts = new Date().toLocaleTimeString("zh-CN", { hour12: false });
    box.textContent += `[${ts}] ${message}\n`;
    box.scrollTop = box.scrollHeight;
  };

  const isWebKitBridge = () => Boolean(window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.pbBridge);
  let progressTimer = null;
  let progressCursor = 0;

  function startWindowLifecycle() {
    if (isWebKitBridge() || !window.__PB_TOKEN__) return;
    const tok = encodeURIComponent(window.__PB_TOKEN__);
    let es = null;
    try {
      es = new EventSource(`/api/lifecycle?t=${tok}`);
    } catch (_) {}
    window.addEventListener("pagehide", () => {
      try { if (es) es.close(); } catch (_) {}
      try {
        if (navigator.sendBeacon) navigator.sendBeacon(`/api/bye?t=${tok}`);
      } catch (_) {}
    });
  }

  function startProgressPoll() {
    if (isWebKitBridge()) return;
    stopProgressPoll();
    progressCursor = 0;
    const tick = async () => {
      try {
        const headers = {};
        if (window.__PB_TOKEN__) headers["X-PB-Token"] = window.__PB_TOKEN__;
        const resp = await fetch(`/api/progress?since=${progressCursor}`, { headers, cache: "no-store" });
        if (!resp.ok) return;
        const data = await resp.json();
        if (data && Array.isArray(data.lines)) {
          data.lines.forEach((line) => window.__pbOnProgress(line));
          if (typeof data.next === "number") progressCursor = data.next;
        }
      } catch (_) {}
    };
    progressTimer = setInterval(tick, 250);
  }

  function stopProgressPoll() {
    if (progressTimer) {
      clearInterval(progressTimer);
      progressTimer = null;
    }
  }

  async function rpc(method, params = {}) {
    if (isWebKitBridge()) {
      const id = nextReqId++;
      return new Promise((resolve, reject) => {
        pendingCalls.set(id, { resolve, reject });
        window.webkit.messageHandlers.pbBridge.postMessage({ id, method, params });
      });
    }
    const headers = { "Content-Type": "application/json" };
    if (window.__PB_TOKEN__) headers["X-PB-Token"] = window.__PB_TOKEN__;
    const resp = await fetch("/api/rpc", {
      method: "POST",
      headers,
      body: JSON.stringify({ method, params }),
    });
    const data = await resp.json();
    if (!resp.ok || !data.ok) throw new Error(data.error || `HTTP ${resp.status}`);
    return data.result;
  }

  function showError(msg) {
    const connect = !$("viewConnect").classList.contains("hidden");
    const el = $(connect ? "connectError" : "errorToast");
    for (const box of [$("connectError"), $("errorToast")]) {
      box.classList.add("hidden");
      box.textContent = "";
    }
    if (!msg) return;
    if (!connect) document.querySelector("main:not(.hidden) .copy").appendChild(el);
    el.textContent = msg;
    el.classList.remove("hidden");
    el.parentElement.scrollTop = el.offsetTop - el.parentElement.offsetTop;
  }

  function showView(id) {
    if (id === "viewProgress") document.querySelector(".log-toggle").open = false;
    $("updatePref").disabled = id !== "viewConnect";
    $("support").disabled = $("feedback").disabled = $("updateWarning").disabled = id === "viewProgress";
    $("support").textContent = id === "viewReview" && currentInspect?.mode === "blocked" ? "反馈与更新" : "诊断与更新";
    rpc("page_view",{page:({viewProgress:"progress",viewConnect:"prepare",viewReview:"features",viewDone:"result"})[id]}).catch(()=>{});
    $(id).querySelector(".copy").scrollTop = 0;
    ["viewConnect", "viewReview", "viewProgress", "viewDone"].forEach((v) => {
      $(v).classList.toggle("hidden", v !== id);
    });
  }

  function escapeHtml(s) {
    return String(s || "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  let autoCheck = false;
  const coldStart = "请确认所有操作已结束，再拔下 USB 并关机。取出电池或断开外接供电，等待 10 秒后重新供电并开机，完成冷启动（断电重启）。";
  let updateFailure = "";
  function showUpdateIssue(issue) {
    const reason = {network:"网络不可用",timeout:"请求超时",signature:"签名校验失败",storage:"无法保存组件",rollback:"禁止回退",incompatible_or_expired:"组件已过期或不兼容"}[issue] ||
      (/_http_\d{3}$/.test(issue) ? "HTTP "+issue.slice(-3) : "检查未完成");
    updateFailure = issue ? "组件更新失败（"+reason+"），继续使用当前已验证的组件。": "";
    const warning = $("updateWarning");
    warning.classList.toggle("hidden",!issue);
    warning.textContent = innerHeight<460 ? "更新失败 · 点击查看" : updateFailure+" 点击查看 ›";
    $("updateNote").classList.toggle("failure",!!issue);
    $("updateNote").textContent=updateFailure;
  }
  async function loadMeta() {
    try {
      const info = await rpc("app_info");
      showUpdateIssue(info.component_issue || (info.component_status?.includes("更新未完成") ? "unknown" : ""));
      $("coreBadge").textContent = `PowerBox ${info.core_version}`;
      if (info.component_status) {
        autoCheck = info.auto_check;
        const pref = $("updatePref");
        pref.textContent = `${info.component_status.replace(" · 更新未完成","")} · ${autoCheck ? "自动检查开" : "自动检查关"}`;
        pref.classList.remove("hidden");
        pref.setAttribute("aria-pressed", String(autoCheck));
      }
    } catch (_) {}
  }

  let pendingCheck = null;
  let connecting = false;
  let connection = "checking";
  function presentUSB(st) {
    const msc = st.ready_to_connect || st.devices?.some(d => d.is_msc);
    let state, badge, title, detail, action, tone = "";
    if (st.multiple_cameras && !st.lock_busy) {
      state = "blocked"; badge = "多台相机"; tone = "warn";
      title = "请只连接一台相机";
      detail = "确认其他相机没有正在执行的任务后，再断开它们。";
    } else if (st.lock_busy) {
      state = "locked"; badge = msc ? "USB 已连接 · MSC" : "等待访问权限";
      tone = msc ? "ready" : "warn";
      title = st.bench_present ? "共享调试台正在管理相机" : "相机访问权暂未释放";
      detail = st.bench_present
        ? "请退出当前窗口，通过共享调试台启动 PowerBox 助手。"
        : "请检查其他相机工具。访问权释放后会自动更新。";
    } else if (st.in_service_mode) {
      state = "blocked"; badge = "USB 服务模式"; tone = "warn";
      title = "请先退出服务模式";
      detail = coldStart;
    } else if (msc) {
      state = "ready"; badge = "USB 已连接 · MSC"; tone = "ready";
      title = "相机已就绪";
      detail = st.platform === "windows" && !st.driver_ready
        ? "首次连接需要管理员授权，以配置 USB 驱动。"
        : "连接后将自动识别相机的安装状态。";
      action = "连接相机";
    } else {
      state = "manual"; badge = st.failed ? "检测失败" : "等待 USB 识别";
      title = st.failed ? "无法读取 USB 状态" : "检查 USB 连接";
      detail = "请选择大容量存储模式。已连接但未识别？可尝试强制连接。";
      action = "强制连接";
    }
    const help = $("connectHint");
    help.classList.toggle("hidden", state !== "manual");
    if (state !== "manual") help.setAttribute("aria-expanded", "false");
    const restoreBtn = $("btnRestoreWinDriver");
    if (restoreBtn) restoreBtn.classList.toggle("hidden", !(st.platform === "windows" && st.winusb_installed));
    if (help.getAttribute("aria-expanded") === "true") {
      detail = "请确认相机已开机并使用 USB 数据线。若用过 Wildcard，请在相机空闲时关机，取出电池 10 秒后再装回。";
      help.textContent = "收起帮助";
    } else {
      help.textContent = "连接帮助";
    }
    if (connection !== state) showError("");
    connection = state;
    $("usbStatusPill").className = "usb-pill " + tone;
    $("usbStatusText").textContent = badge;
    $("connectTitle").textContent = title;
    $("connectDetail").textContent = detail;
    $("btnInspect").textContent = action || "重新检测";
    $("btnInspect").disabled = false;
  }

  function refreshUSB(manual = false) {
    if (busy) return;
    if (pendingCheck) return pendingCheck;
    pendingCheck = rpc("check_host",{manual}).catch(() => ({failed: true})).then(st => {
      if (!busy && !$("viewConnect").classList.contains("hidden")) presentUSB(st);
    }).finally(() => { pendingCheck = null; });
    return pendingCheck;
  }

  async function connect() {
    if (busy || connecting) return;
    connecting = true;
    const before = connection;
    $("btnInspect").disabled = true;
    try {
      if (pendingCheck) await pendingCheck;
      await refreshUSB(true);
      // Only a click on Connect or Force connect can start an inspection.
      // If MSC appeared during the check, the same click is sufficient.
      if (!["manual","ready"].includes(before) || !["manual","ready"].includes(connection)) return;
      if (before === "ready" && connection !== "ready") return;
      if (!busy && !$("viewConnect").classList.contains("hidden")) await runInspect();
    } finally {
      connecting = false;
      $("btnInspect").disabled = false;
    }
  }

  const isCoreUpgrade = action => ["upgrade_1022", "repair_upgrade"].includes(action);

  function renderReview(res) {
    currentInspect = res;
    const banner = $("modeBanner");
    banner.className = "usb-pill " + (
      ["recover_l1","repair_upgrade"].includes(res.recommended_action) ? "warn" :
      res.mode === "stock" || res.mode === "powerbox_installed" ? "ready" :
      res.mode === "legacy_powerful6700" ? "warn" : "err"
    );

    if (res.mode === "stock") {
      $("modeTag").textContent = "新装";
      $("modeTitle").textContent = `写入 PowerBox ${res.target_core_version}`;
      const hasCompat = Array.isArray(res.compat_notes) && res.compat_notes.length > 0;
      $("modeSummary").textContent = res.retained_cp_rule ? "已识别现有插件。只装回基座，保留插件、素材和 CP 参数。安装后会再次核对 CP 参数。" : hasCompat
        ? "当前相机支持安装。完成后将自动打开欢迎页。"
        : "已识别原厂固件 2.00。安装后将自动打开欢迎页。";
    } else if (res.mode === "legacy_powerful6700") {
      $("modeTag").textContent = "旧版迁移";
      $("modeTitle").textContent = `迁移至 PowerBox ${res.target_core_version}`;
      $("modeSummary").textContent = res.has_legacy_custom_sound
        ? "将先删除旧版修改复原相机，再写入核心（旧自定义快门声将清空）。"
        : "将先删除旧版修改复原相机，再写入核心，完成后在网页重装所需功能。";
    } else if (res.mode === "powerbox_installed" && isCoreUpgrade(res.recommended_action)) {
      $("modeTag").textContent = "基座升级";
      $("modeTitle").textContent = `升级至 PowerBox ${res.target_core_version}`;
      $("modeSummary").textContent = res.recommended_action === "repair_upgrade"
        ? "保留已安装的插件和配置。若检测到启动异常，将自动修复，首次启动可能暂停加载插件。"
        : "修复功能市场连接，保留已安装的插件和配置。";
    } else if (res.mode === "powerbox_installed" && res.recommended_action === "recover_l1") {
      $("modeTag").textContent = "启动保护";
      $("modeTitle").textContent = "PowerBox 已暂停启动";
      $("modeSummary").textContent = "检测到连续异常启动已触发保护旁路（菜单与 Wi-Fi 暂时隐藏）。点击恢复将重置启动保护并重启，保留已装功能与设置。";
    } else if (res.mode === "powerbox_installed") {
      $("modeTag").textContent = "已安装";
      $("modeTitle").textContent = "相机已安装 PowerBox";
      $("modeSummary").textContent = "请在网页中无线连接相机，安装功能或更新核心。";
    } else {
      $("modeTag").textContent = "已拦截";
      $("modeTitle").textContent = "暂无法继续";
      $("modeSummary").textContent = res.block_reason || "固件状态不匹配。";
    }

    if(res.cleanup_warning) {
      $("modeTitle").textContent="未确认相机退出服务模式";
      $("modeSummary").textContent= /未知|未闭合/.test(res.cleanup_warning) ? res.cleanup_warning : coldStart;
    }
    const checks = (res.close_checks && res.close_checks.rows) || [];
    if (checks.some(c => c.reason_code === "preserve_silent_audio")) {
      $("modeSummary").textContent += " 静音模式和音频信号保持不变。";
    }
    const blockers = checks.filter((c) => c.status === "blocked" || c.status === "unknown");
    const hasBlockers = blockers.length > 0 || Boolean(res.ap_creative_look_error);
    $("blockerSection").classList.toggle("hidden", !hasBlockers);
    if (hasBlockers) {
      const list = $("blockerList");
      list.innerHTML = "";
      if (res.ap_creative_look_error) {
        const div = document.createElement("div");
        div.className = "list-item";
        div.innerHTML = `<strong>请先切回原厂外观</strong>${escapeHtml(res.ap_creative_look_error)}`;
        list.appendChild(div);
      }
      blockers.forEach((c) => {
        const div = document.createElement("div");
        div.className = "list-item";
        div.innerHTML = `<strong>${escapeHtml(c.name)}</strong>${escapeHtml(c.reason)}`;
        list.appendChild(div);
      });
    }

    const primary = $("btnPrimaryAction");
    const labels = { recover_l1: "恢复 PowerBox", install: "安装 PowerBox", migrate: "确认迁移", open_market: "打开功能市场 ↗" };
    const label = res.cleanup_warning ? "" : isCoreUpgrade(res.recommended_action) ? "一键升级" : labels[res.recommended_action];
    primary.classList.toggle("hidden", !label);
    $("btnReinspect").classList.toggle("hidden", !!label);
    primary.textContent = label || "";
    showView("viewReview");
    if (res.mode==="blocked" && !res.cleanup_warning) openFeedback(res.block_reason || "校验未通过，已停止安装。");
  }

  function renderDone(res) {
    currentDoneURL = (res && res.market_url) || MARKET_URL;
    const installed = res.status === "ALREADY_INSTALLED" || res.status === "L1_ALREADY_CLEAR";
    $("doneTag").textContent = installed ? "已安装" : "校验通过";
    $("doneTitle").textContent = res.status === "L1_RECOVERED"
      ? "已重置启动保护计数"
      : res.status === "CARRIER_UPDATED"
        ? `已写入 PowerBox ${res.target_core_version || currentInspect.target_core_version}`
        : installed
          ? "相机已安装 PowerBox"
          : "PowerBox 安装完成";
    let baseDoneMsg;
    if(res.cleanup_warning) {
      baseDoneMsg=/未知|未闭合/.test(res.cleanup_warning) ? "请保留日志，暂勿断电或重复写入。" : coldStart;
    } else if(installed) {
      baseDoneMsg="当前无需再次写入。请在网页中无线连接相机。";
    } else if(res.cold_reboot_triggered) {
      baseDoneMsg="已触发相机自动冷重启（约 15～20 秒）。现在可拔下 USB 线，待相机自动开机后按网页提示无线连接。";
    } else {
      baseDoneMsg="未触发自动重启。"+coldStart;
    }
    if(res.storage_driver_restored) baseDoneMsg="已恢复 Windows 原生读卡驱动。"+baseDoneMsg;
    if (["repair_upgrade", "recover_l1"].includes(currentInspect.recommended_action)) {
      baseDoneMsg += " 重启后请检查 PowerBox 菜单和无线连接。若插件暂停，待开机完成后再正常重启一次。";
    }
    $("doneMessage").textContent = baseDoneMsg;
    $("btnOpenMarketDone").textContent = installed ? "打开功能市场 ↗" : "打开欢迎页 ↗";
    const warn = $("doneWarningBox");
    const warnText = [res.cleanup_warning && (res.cleanup_warning.includes("正常 MSC") ? "服务退出未确认，尚未检测到 USB 大容量存储模式。" : "服务退出未确认。"+res.cleanup_warning), res.driver_restore_warning].filter(Boolean).join(" ");
    warn.classList.toggle("hidden", !warnText);
    warn.textContent = warnText;
    const doneRestore = $("btnRestoreWinDriverDone");
    if (doneRestore) doneRestore.classList.toggle("hidden", !res.driver_restore_warning);

    showView("viewDone");

    if (res.verified && !res.cleanup_warning && (installed || res.cold_reboot_triggered) && (res.status === "L1_RECOVERED" || res.status === "CARRIER_UPDATED" || res.status === "INSTALLED" || res.status === "MIGRATED" || res.status === "ALREADY_INSTALLED")) {
      openURL(currentDoneURL);
    }
  }

  async function runInspect() {
    if (busy) return;
    showError("");
    busy = true;
    $("progressTitle").textContent = "正在读取相机…";
    $("progressCurrent").textContent = "请勿拔掉 USB 数据线";
    $("progressLog").textContent = "";
    showView("viewProgress");
    startProgressPoll();
    try {
      const res = await rpc("inspect");
      renderReview(res);
    } catch (err) {
      showView("viewConnect");
      showError(err.message);
      if (/校验|CP 参数|未识别.*差异|扇区|双槽|守卫|偏移|已暂停相机操作/.test(err.message)) openFeedback(err.message);
    } finally {
      stopProgressPoll();
      busy = false;
      if (!$("viewConnect").classList.contains("hidden")) refreshUSB();
    }
  }

  async function runExecute(action) {
    if (busy) return;
    if (!["install", "migrate", "upgrade_1022", "repair_upgrade", "recover_l1"].includes(action)) return;
    showError("");
    busy = true;
    $("progressTitle").textContent = action === "recover_l1"
      ? "正在恢复 PowerBox…"
      : isCoreUpgrade(action)
        ? "正在升级 PowerBox…"
        : action === "install"
          ? "正在安装 PowerBox…"
          : "正在迁移至 PowerBox…";
    $("progressCurrent").textContent = "请勿拔掉 USB 或关闭相机";
    $("progressLog").textContent = "";
    showView("viewProgress");
    startProgressPoll();
    try {
      const res = await rpc("execute", { action, expected_identity: currentInspect.identity_sha256, expected_bundle: currentInspect.bundle_sha256, expected_retention: currentInspect.retention_id || "" });
      if (!res.verified) throw new Error(res.message || "未确认安装结果，请检查相机状态。");
      renderDone(res);
    } catch (err) {
      showView("viewReview");
      showError(err.message);
      if (/校验|CP 参数|未识别.*差异|扇区|双槽|守卫|偏移|已暂停相机操作/.test(err.message)) openFeedback(err.message);
    } finally {
      stopProgressPoll();
      busy = false;
    }
  }

  async function runRestoreWinDriver(fromDone = false) {
    if (busy) return;
    showError("");
    busy = true;
    $("progressTitle").textContent = "正在恢复读卡驱动…";
    $("progressCurrent").textContent = "请在系统弹窗确认管理员授权，以恢复 Windows 原生 USBSTOR 驱动";
    $("progressLog").textContent = "";
    showView("viewProgress");
    startProgressPoll();
    try {
      const res = await rpc("restore_storage_driver");
      if (fromDone) {
        $("doneWarningBox").classList.add("hidden");
        $("doneWarningBox").textContent = "";
        $("btnRestoreWinDriverDone").classList.add("hidden");
        $("doneMessage").textContent = (res.message || "已恢复 Windows 原生读卡驱动。") + $("doneMessage").textContent;
        showView("viewDone");
      } else {
        showView("viewConnect");
        $("connectTitle").textContent = "已恢复正常读卡驱动";
        $("connectDetail").textContent = res.message || "现在可正常在 Windows 中访问相机 SD 卡。";
      }
    } catch (err) {
      showView(fromDone ? "viewDone" : "viewConnect");
      showError(err.message);
    } finally {
      stopProgressPoll();
      busy = false;
      if (!fromDone) refreshUSB();
    }
  }

  async function openURL(url) {
    try {
      await rpc("open_url", { url: url || MARKET_URL });
    } catch (err) {
      showError(err.message);
    }
  }

  $("connectHint").addEventListener("click", () => {
    const help = $("connectHint");
    help.setAttribute("aria-expanded", String(help.getAttribute("aria-expanded") !== "true"));
    showError("");
    refreshUSB();
  });
  $("btnInspect").addEventListener("click", connect);
  $("btnReinspect").addEventListener("click", runInspect);
  $("btnBackConnect").addEventListener("click", () => { showError(""); showView("viewConnect"); refreshUSB(); });
  $("btnPrimaryAction").addEventListener("click", () => {
    if (!currentInspect) return;
    if (currentInspect.recommended_action === "open_market") openURL(MARKET_URL);
    else if (["install", "migrate", "upgrade_1022", "repair_upgrade", "recover_l1"].includes(currentInspect.recommended_action)) {
      runExecute(currentInspect.recommended_action);
    }
  });
  $("btnOpenMarketDone").addEventListener("click", () => openURL(currentDoneURL));
  $("btnDoneReset").addEventListener("click", () => { showError(""); showView("viewConnect"); refreshUSB(); });
  if ($("btnRestoreWinDriver")) $("btnRestoreWinDriver").addEventListener("click", () => runRestoreWinDriver(false));
  if ($("btnRestoreWinDriverDone")) $("btnRestoreWinDriverDone").addEventListener("click", () => runRestoreWinDriver(true));

  $("updatePref").addEventListener("click", async () => {
    if (busy || $("viewConnect").classList.contains("hidden")) return;
    const pref = $("updatePref");
    pref.disabled = true;
    try {
      await rpc("set_auto_check", {enabled: !autoCheck});
      await loadMeta();
    } catch (err) { showError(err.message); }
    finally { pref.disabled = false; }
  });
  let previewId = "";
  const dialog = $("privacyDialog");
  function renderPrivacy(data) {
    $("usage").checked = !!data.usage;
    $("automatic").checked = !!data.automatic;
    $("checkUpdates").disabled = !!data.offline;
    if (data.offline) $("updateNote").textContent = "当前为离线模式";
    previewId = data.id || "";
    const received = !!data.receipt && !!previewId;
    $("reportNote").textContent = !previewId ? "暂无故障记录。" : received ? "反馈编号 " + data.receipt :
      data.sending ? "正在发送，稍后重新打开可查看结果。" : "请核对下方将发送的全部内容。";
    $("reportPreview").textContent = data.preview ? JSON.stringify(JSON.parse(data.preview),null,2) : "";
    $("reportPreview").hidden = !previewId;
    $("sendReport").hidden = !previewId || received || data.sending || !!data.offline;
  }
  $("updateWarning").onclick = async () => {
    await $("support").onclick();
    if(dialog.open) $("checkUpdates").focus();
  };
  $("support").onclick = async () => {
    if (busy) return;
    $("journalNote").textContent=""; $("privacyError").textContent = ""; $("updateNote").textContent = updateFailure;
    try {
      const data = await rpc("privacy");
      if (busy) return;
      renderPrivacy(data);
      dialog.showModal();
      dialog.querySelector(".settingsBody").scrollTop=0;
    } catch(err) { showError(err.message); }
  };
  $("checkJournal").onclick = async () => {
    const btn=$("checkJournal"), note=$("journalNote");
    if(busy||btn.disabled)return;
    btn.disabled=true;
    note.textContent="正在核对本机记录…";
    try {
      const result=await rpc("journal");
      note.textContent=result.message;
      note.classList.toggle("failure",!!result.pending);
      if(result.pending)renderPrivacy(await rpc("privacy"));
    } catch(err){note.textContent=err.message;}
    finally{btn.disabled=false;}
  };
  $("closePrivacy").onclick = () => dialog.close();
  for (const key of ["usage","automatic"]) $(key).onchange = async () => {
    $("usage").disabled = $("automatic").disabled = true;
    try {
      renderPrivacy(await rpc("preferences",{usage:$("usage").checked,automatic:$("automatic").checked}));
      if (key==="usage" && $("usage").checked) {
        const view = document.querySelector("main:not(.hidden)")?.id;
        rpc("page_view",{page:({viewConnect:"prepare",viewReview:"features",viewDone:"result"})[view]}).catch(()=>{});
      }
    } catch(err) { $(key).checked = !$(key).checked; $("privacyError").textContent=err.message; }
    finally { $("usage").disabled = $("automatic").disabled = false; }
  };
  $("sendReport").onclick = async () => {
    $("sendReport").disabled=true;
    $("privacyError").textContent="";
    try { renderPrivacy(await rpc("submit_report",{id:previewId})); }
    catch(err) { $("privacyError").textContent=err.message; }
    finally { $("sendReport").disabled=false; }
  };
  $("checkUpdates").onclick = async () => {
    if (busy) return;
    busy=true;
    $("checkUpdates").disabled=$("closePrivacy").disabled=true;
    $("updateNote").textContent = "正在核对签名与版本…";
    try {
      const r = await rpc("refresh_components");
      await loadMeta();
      if (r.changed) {
        currentInspect=null;
        showView("viewConnect");
      }
      if (r.issue || updateFailure) {showUpdateIssue(r.issue||"unknown"); return;}
      $("updateNote").textContent = r.changed ? "已更新，关闭后请重新检测相机。" : r.status;
    } catch(err) { showUpdateIssue("unknown"); $("updateNote").textContent=err.message; }
    finally {
      try { renderPrivacy(await rpc("privacy")); } catch (_) {}
      busy=false; $("checkUpdates").disabled=$("closePrivacy").disabled=false; }
  };
  dialog.addEventListener("cancel",event=>{if(busy)event.preventDefault()});
  const form=$("feedbackDialog");
  let formData={}, attachments=[], uploading=false, processing=false, ticket=0;
  function note(message,ok=false) {
    $("formNote").textContent=message;
    $("formNote").classList.toggle("ok",ok);
  }
  function updateForm() {
    const linked=formData.id && !!formData.receipt;
    const content=$("description").value.trim()||attachments.length;
    const attach=formData.id && $("attachLog").checked;
    $("formLog").hidden=!formData.id;
    $("logLabel").textContent=linked?"关联已上传的失败日志":"附上失败日志";
    $("formStatus").textContent=linked?"已收到日志，编号 "+formData.receipt:
      formData.sending?"正在自动上传脱敏日志…":"可展开检查下方日志。";
    $("formPreview").textContent=formData.preview?JSON.stringify(JSON.parse(formData.preview),null,2):"";
    $("submitFeedback").disabled=!!(uploading||processing||formData.sending||formData.offline||
      (!content&&(!attach||linked))||(!attach&&!$("description").value.trim()));
    $("submitFeedback").textContent=uploading?"正在上传…":!content&&attach&&!linked?"上传失败日志":"上传意见反馈";
    $("chooseImages").disabled=uploading||processing||attachments.length>=3;
    $("description").disabled=$("attachLog").disabled=uploading;
    $("closeFeedback").disabled=uploading;
  }
  function renderTiles() {
    $("tiles").replaceChildren();
    attachments.forEach((src,i)=>{
      const b=document.createElement("button"), img=new Image();
      b.title="移除第 "+(i+1)+" 张截图";
      img.src=src;img.alt=b.title;b.append(img);
      b.onclick=()=>{if(!uploading){attachments.splice(i,1);renderTiles();}};
      $("tiles").append(b);
    });
    updateForm();
  }
  async function openFeedback(reason="") {
    if(form.open)return;
    const token=++ticket;
    formData={};attachments=[];$("description").value="";
    $("formReason").textContent=reason;
    $("formReason").hidden=!reason;
    $("logDetails").open=false;
    $("attachLog").checked=!!reason;
    note("");renderTiles();
    form.showModal();form.querySelector(".formBody").scrollTop=0;
    async function getReport(){
      try {
        const data=await rpc("privacy");
        if(!form.open||ticket!==token)return;
        formData=data;
        if(data.offline)note("离线模式下不能上传。");
        updateForm();
        if(data.sending)setTimeout(getReport,400);
      }catch(err){if(ticket===token)note(err.message);}
    }
    await getReport();
  }
  $("feedback").onclick=()=>{if(!busy)openFeedback();};
  $("moreFeedback").onclick=()=>{if(!busy){dialog.close();openFeedback();}};
  $("description").oninput=$("attachLog").onchange=updateForm;
  $("closeFeedback").onclick=()=>form.close();
  form.addEventListener("cancel",event=>{if(uploading)event.preventDefault();});
  form.addEventListener("close",()=>{
    ticket++;attachments=[];processing=false;
    $("description").value="";$("tiles").replaceChildren();$("images").value="";
  });
  $("chooseImages").onclick=()=>$("images").click();
  async function screenshot(file) {
    if(!["image/jpeg","image/png","image/webp"].includes(file.type)||file.size>20*1024*1024)
      throw new Error("请选择 20 MB 以内的 PNG、JPEG 或 WebP 截图。");
    const url=URL.createObjectURL(file);
    try {
      const img=new Image();img.src=url;await img.decode();
      const canvas=document.createElement("canvas");
      for(const bound of [1920,1440,1024,720]){
        const scale=Math.min(1,bound/Math.max(img.width,img.height));
        canvas.width=Math.max(1,Math.round(img.width*scale));
        canvas.height=Math.max(1,Math.round(img.height*scale));
        const ctx=canvas.getContext("2d");ctx.fillStyle="#fff";ctx.fillRect(0,0,canvas.width,canvas.height);
        ctx.drawImage(img,0,0,canvas.width,canvas.height);
        const data=canvas.toDataURL("image/jpeg",0.84);
        if(data.startsWith("data:image/jpeg;base64,")&&data.length<=1024*1024)return data;
      }
      throw new Error("截图过大，请裁剪后重试。");
    }finally{URL.revokeObjectURL(url);}
  }
  $("images").onchange=async()=>{
    const files=[...$("images").files], token=ticket;
    $("images").value="";
    if(files.length+attachments.length>3)return note("最多添加 3 张截图。");
    processing=true;updateForm();note("");
    try{
      for(const file of files){
        const data=await screenshot(file);
        if(ticket!==token)return;
        attachments.push(data);
      }
    }catch(err){if(ticket===token)note(err.message);}
    finally{if(ticket===token){processing=false;renderTiles();}}
  };
  $("submitFeedback").onclick=async()=>{
    if($("submitFeedback").disabled)return;
    uploading=true;updateForm();note("");
    try{
      const result=await rpc("feedback",{id:$("attachLog").checked?formData.id||"":"",
        description:$("description").value.trim(),images:attachments.map(data=>data.split(",")[1])});
      note("反馈已收到，编号 "+result.receipt,true);
      $("description").value="";attachments=[];$("attachLog").checked=false;
      renderTiles();
      formData=await rpc("privacy");
    }catch(err){note(err.message);}
    finally{uploading=false;updateForm();}
  };

  /*__PREVIEW_SETUP__*/
  startWindowLifecycle();
  rpc("page_view",{page:"prepare"}).catch(()=>{});
  loadMeta();
  refreshUSB();
  setInterval(() => {
    if (!$("viewConnect").classList.contains("hidden") && !busy && !connecting && !dialog.open && !form.open) return refreshUSB();
  }, 2500);
})();
