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
    $(id).querySelector(".copy").scrollTop = 0;
    ["viewConnect", "viewReview", "viewProgress", "viewDone"].forEach((v) => {
      $(v).classList.toggle("hidden", v !== id);
    });
  }

  function escapeHtml(s) {
    return String(s || "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  async function loadMeta() {
    try {
      const info = await rpc("app_info");
      $("coreBadge").textContent = `PowerBox ${info.core_version}`;
    } catch (_) {}
  }

  let pendingCheck = null;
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
      detail = "确认没有写入任务后，拔线并正常关机，再开机连接。";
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

  function refreshUSB() {
    if (busy) return;
    if (pendingCheck) return pendingCheck;
    pendingCheck = rpc("check_host").catch(() => ({failed: true})).then(st => {
      if (!busy && !$("viewConnect").classList.contains("hidden")) presentUSB(st);
    }).finally(() => { pendingCheck = null; });
    return pendingCheck;
  }

  async function connect() {
    if (busy) return;
    const before = connection;
    $("btnInspect").disabled = true;
    await refreshUSB();
    // A status refresh never escalates to an inspection on its own.
    if (before !== connection || !["ready", "manual"].includes(connection)) return;
    await runInspect();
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
      $("modeSummary").textContent = hasCompat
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

    const checks = (res.close_checks && res.close_checks.rows) || [];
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
    const label = isCoreUpgrade(res.recommended_action) ? "一键升级" : labels[res.recommended_action];
    primary.classList.toggle("hidden", !label);
    $("btnReinspect").classList.toggle("hidden", !!label);
    primary.textContent = label || "";
    showView("viewReview");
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
    if (res.cold_reboot_triggered) {
      baseDoneMsg = res.storage_driver_restored
        ? "已自动恢复 Windows 原生读卡驱动并触发相机安全冷重启（约 15～20 秒完成）。现在可拔下 USB 线，待相机自动开机后按网页提示无线连接。"
        : "已自动触发相机安全冷重启（约 15～20 秒完成）。现在可拔下 USB 线，待相机自动开机后按网页提示无线连接。";
    } else {
      baseDoneMsg = res.storage_driver_restored
        ? "已自动恢复 Windows 原生读卡驱动，重插即可正常访问 SD 卡。请拔下 USB 线，关机等待 10 秒再开机，按网页提示无线连接相机。"
        : "拔下 USB 线，关机等待 10 秒再开机，按网页提示无线连接相机。";
    }
    if (["repair_upgrade", "recover_l1"].includes(currentInspect.recommended_action)) {
      baseDoneMsg += " 重启后请检查 PowerBox 菜单和无线连接。若插件暂停，待开机完成后再正常重启一次。";
    }
    $("doneMessage").textContent = res.cleanup_warning ? "" : baseDoneMsg;
    $("btnOpenMarketDone").textContent = installed ? "打开功能市场 ↗" : "打开欢迎页 ↗";
    const warn = $("doneWarningBox");
    const warnText = [res.cleanup_warning, res.driver_restore_warning].filter(Boolean).join(" ");
    warn.classList.toggle("hidden", !warnText);
    warn.textContent = warnText;
    const doneRestore = $("btnRestoreWinDriverDone");
    if (doneRestore) doneRestore.classList.toggle("hidden", !res.driver_restore_warning);

    showView("viewDone");

    if (res.verified && !res.cleanup_warning && (res.status === "L1_RECOVERED" || res.status === "CARRIER_UPDATED" || res.status === "INSTALLED" || res.status === "MIGRATED" || res.status === "ALREADY_INSTALLED")) {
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
      const res = await rpc("execute", { action, expected_identity: currentInspect.identity_sha256 });
      if (!res.verified) throw new Error(res.message || "未确认安装结果，请检查相机状态。");
      renderDone(res);
    } catch (err) {
      showView("viewReview");
      showError(err.message);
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
        $("doneMessage").textContent = res.message || "已恢复 Windows 原生读卡驱动，现在可正常访问 SD 卡。";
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

  startWindowLifecycle();
  loadMeta();
  refreshUSB();
  setInterval(() => {
    if (!$("viewConnect").classList.contains("hidden") && !busy) return refreshUSB();
  }, 2500);
})();
