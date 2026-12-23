const configKey = 'powerbox-local-cameras';
const themeKey = 'pb_theme';
const langKey = 'pb_lang';
const maxCameras = 16;
const localNames = Array.from({length: maxCameras}, (_, slot) =>
  `http://powerbox-${String(slot + 1).padStart(3, '0')}.local:6700`);
const byId = id => document.getElementById(id);

const I18N = {
  zh: {
    docTitle: 'PowerBox · Sony α6700 无线控制台',
    langBtn: 'EN',
    navConnect: '连接相机', navMarkets: '在线市场', navGuide: '使用指南', navDownload: '客户端下载',
    heroTitle: '无线连接 α6700',
    heroTitleLook: code => `连接相机写入 ${code}`,
    heroDesc: '局域网直连，无线管理功能、胶片 LUT 与快门声。',
    rescan: '重新扫描', ipGuide: '手动连接', wifiHelp: 'Wi-Fi 设置',
    revisit: '同一 Wi-Fi 下，地址不变即可直接访问上方网址。',
    compareOrig: '原片', onlineTry: '在线试色',
    marketsTitle: '在线市场', marketsSub: '免连接即可浏览实机功能、试听音效与切换样片',
    featMarket: '功能市场', featAll: n => `全部 ${n} 项功能`, featSub: '按需无线装卸',
    soundMarket: '快门声市场', soundTap: '点按试听', soundPlaying: '正在播放', soundFallback: '进市场试听',
    sound1: 'A1 电子快门清脆声', sound2: '中画幅镜间快门', sound3: '经典旁轴轻柔机械',
    moreSounds: '更多快门声', soundSub: '10 槽自定义',
    lutMarket: 'LUT 市场', tapPreview: '点图预览', lutAll: n => `全部 ${n} 款 →`,
    guideTitle: '三步开始使用',
    step1Title: 'USB 安装或升级基座', step1Desc: '用桌面助手安装或升级 PowerBox，之后可无线管理插件。',
    step2Title: '让相机连上 Wi-Fi', step2Desc: '将「网络 → Wi-Fi → Wi-Fi 连接」设为「开」。首次连接或换网络，再到「访问点手动设置」选择与手机或电脑相同的 Wi-Fi。',
    step3Title: '回到本页自动进入', step3Desc: '自动识别相机后输入 4 位固定 PIN，即可装卸功能与写入 LUT。',
    troubleTitle: '连不上相机？', troubleMore: '展开常见排查',
    trouble1: '确认手机/电脑与相机连接同一局域网 Wi-Fi（或手机个人热点），并暂时关闭 VPN 对局域网段的代理。',
    trouble2: '如浏览器拦截本地网络探测，请在网站权限中放行「本地网络」后点击重新扫描。',
    trouble3: '找不到相机时，点击「手动连接」，在弹窗中输入机身显示的 <code>IP:端口</code>。',
    kitTitle: '插件开发与验收 Skill',
    navSkill: '开发 Skill',
    kitIntro: '把指令交给 Agent，结合你的工程和需求，查阅 PowerBox 框架、固件接口和实机经验，开发并验证 α6700 插件。',
    kitPreview: '指令预览', kitManualLabel: '手动下载',
    kitCopy: '复制 Agent 指令', kitCopied: '已复制，粘贴给 Agent 即可开始。', kitManual: '已选中指令，请手动复制。',
    kitPrompt: (url, acceptance, sums) => `请结合我的需求和现有工程，用 PowerBox Skill 开发 Sony α6700 插件。若目标还不明确，先问我想实现什么机身行为、何时触发、如何验证。不要默认创建示例项目。

适用版本为固件 2.00、PBA 1.1.0、PBC 1.1.2、Host ABI 1。PBP 按插件独立版本核对。
1. 下载下方两个 ZIP，按清单核对 SHA-256，失败即停止。独立解压，阅读 powerbox-plugin/SKILL.md 和 powerbox-acceptance/SKILL.md。
2. 对照框架、固件适配和实机案例，说明所需事件、接口、依赖与限制。区分公共接口和官方插件专用能力。
3. 按我的目标实现并离线测试，报告正常、失败、停用和恢复结果。仅需安装包时用 --third-party 构建，再用 powerbox-acceptance/scripts/accept.py 独立复核。私钥留在本机。
未经授权不连接或写入机身、不上传、不发布。区分模拟与实机证据。

开发包 ${url}
验收包 ${acceptance}
校验清单 ${sums}`,
    kitDownload: '开发包 ↓', kitAcceptance: '验收包 ↓',
    kitHow: '开发前需要核对哪些条件？',
    kitSetup: '适用 Sony α6700 固件 2.00、PBA 1.1.0、PBC 1.1.2 和 Host ABI 1。PBP 版本按插件分别核对。',
    kitBuild: '先确认事件来源、可用服务和退出条件。第三方插件支持手动启动和热停。需要安装包时用 --third-party 签名并独立复编验收，更新时沿用作者私钥。',
    kitImport: '机主在机身「PowerBox → 高级设置 → 开发者模式」确认风险后，刷新已配对的网页，核对本地 .pb 的来源，再确认安装并手动启动。',
    kitTrust: '插件与相机共用进程。签名只能验证文件和更新来源，请仅安装你信任的代码。',
    dlTitle: '客户端下载', curDevice: '当前设备', factorySupport: '支持恢复原厂',
    dlFootPrefix: '已开放：macOS · Windows 1.1.0 · ',
    footSamples: '在线样片', footMarket: '在线市场',
    topOnline: n => `${n} 台在线`, topScanning: '查找中…', topIdle: '未连接',
    openCamera: '进入相机', openWrite: code => `写入 ${code}`, opening: '正在进入…',
    findingCamera: '正在查找相机…',
    manualMissing: '未在该地址找到相机',
    manualCheck: host => `请核对 ${host} 是否与机身显示一致，并确认已连接同一 Wi-Fi。`,
    permDeniedTitle: '需要本地网络权限',
    permDeniedDesc: '请在浏览器网站设置中允许访问本地网络，然后重新扫描。',
    notFoundTitle: '暂未发现相机',
    notFoundDesc: '请确认相机和本设备已连接同一 Wi-Fi。',
  },
  en: {
    docTitle: 'PowerBox · Sony α6700 Wireless Console',
    langBtn: '中文',
    navConnect: 'Connect', navMarkets: 'Markets', navGuide: 'Guide', navDownload: 'Download',
    heroTitle: 'Connect α6700 Wirelessly',
    heroTitleLook: code => `Connect Camera to Write ${code}`,
    heroDesc: 'Direct LAN connection for features, film LUTs, and custom shutter sounds.',
    rescan: 'Rescan', ipGuide: 'Connect manually', wifiHelp: 'Wi-Fi setup',
    revisit: 'On the same Wi-Fi, you can reopen this URL if the address stays the same.',
    compareOrig: 'Original', onlineTry: 'Online Preview',
    marketsTitle: 'Online Markets', marketsSub: 'Browse camera features, preview shutter sounds, and compare film LUTs without connecting',
    featMarket: 'Feature Market', featAll: n => `All ${n} Features`, featSub: 'Wireless install/remove',
    soundMarket: 'Shutter Sounds', soundTap: 'Tap to preview', soundPlaying: 'Playing', soundFallback: 'Preview in market',
    sound1: 'A1 Crisp Electronic Shutter', sound2: 'Medium Format Leaf Shutter', sound3: 'Classic Rangefinder Soft Click',
    moreSounds: 'More Shutter Sounds', soundSub: '10 Custom Slots',
    lutMarket: 'LUT Market', tapPreview: 'Tap to preview', lutAll: n => `All ${n} LUTs →`,
    guideTitle: 'Get Started in 3 Steps',
    step1Title: 'Install or update via USB', step1Desc: 'Use the desktop app to install or update PowerBox. Manage plugins wirelessly afterward.',
    step2Title: 'Connect the Camera to Wi-Fi', step2Desc: 'Set Network → Wi-Fi → Wi-Fi Connect to On. For a new network, use Access Point Set. to select the Wi-Fi your phone or computer uses.',
    step3Title: 'Return Here & Connect', step3Desc: 'Auto-discover your camera and enter the 4-digit PIN to manage features and LUTs.',
    troubleTitle: 'Can’t connect?', troubleMore: 'Troubleshooting',
    trouble1: 'Make sure your camera and phone/computer are on the same LAN Wi-Fi (or personal hotspot) and disable LAN VPN proxying.',
    trouble2: 'If your browser blocks local network discovery, allow Local Network access in site permissions and rescan.',
    trouble3: 'Choose Connect manually and enter the <code>IP:port</code> shown on your camera in the dialog.',
    kitTitle: 'Plugin development and testing',
    navSkill: 'Dev Skill',
    kitIntro: 'Give your agent the PowerBox architecture, firmware references and field notes to develop and test an α6700 plugin for your project.',
    kitPreview: 'Prompt preview', kitManualLabel: 'Manual downloads',
    kitCopy: 'Copy agent prompt', kitCopied: 'Copied. Paste the prompt into your agent.', kitManual: 'The prompt is selected. Copy it manually.',
    kitPrompt: (url, acceptance, sums) => `Use the PowerBox skills and my existing project to develop a Sony α6700 plugin. If the goal is unclear, ask about the desired camera behavior, trigger and success criteria. Do not create a sample project by default.

Target firmware 2.00, PBA 1.1.0, PBC 1.1.2 and Host ABI 1. Check each PBP version independently.
1. Download both ZIPs below. Verify their SHA-256 checksums and stop on mismatch. Extract separately and read powerbox-plugin/SKILL.md and powerbox-acceptance/SKILL.md.
2. Review the architecture, firmware notes and field cases. Identify events, interfaces, dependencies and gaps. Distinguish public APIs from features specific to official plugins.
3. Implement my requirements and test normal, failure, stop and recovery paths offline. Only when an installable package is needed, build with --third-party and verify with powerbox-acceptance/scripts/accept.py. Keep private keys local.
Do not access the camera, upload or publish without authorization. Report simulated and on-camera evidence separately.

Development kit ${url}
Test kit ${acceptance}
Checksums ${sums}`,
    kitDownload: 'Download skill ↓', kitAcceptance: 'Test kit ↓',
    kitHow: 'What should I check before development?',
    kitSetup: 'For Sony α6700 firmware 2.00, PBA 1.1.0, PBC 1.1.2 and Host ABI 1. Check each PBP version separately.',
    kitBuild: 'Check event sources, available services and cleanup. Third-party plugins start manually and support hot stop. For installation, sign with --third-party and verify with an independent rebuild. Keep the author key for updates.',
    kitImport: 'Enable Developer Mode on the camera under PowerBox → Advanced Settings. Confirm the risk, refresh the paired console, verify the local .pb source, then confirm installation and start manually.',
    kitTrust: 'Plugins run in the camera process. A signature checks file integrity and update origin. Only install code you trust.',
    dlTitle: 'Download Installer', curDevice: 'This Device', factorySupport: 'Factory reset included',
    dlFootPrefix: 'Available: macOS · Windows 1.1.0 · ',
    footSamples: 'LUT Samples', footMarket: 'Online Markets',
    topOnline: n => `${n} online`, topScanning: 'Scanning…', topIdle: 'Disconnected',
    openCamera: 'Open Camera', openWrite: code => `Write ${code}`, opening: 'Opening…',
    findingCamera: 'Looking for cameras…',
    manualMissing: 'No camera at this address',
    manualCheck: host => `Check that ${host} matches your camera and both devices are on the same Wi-Fi.`,
    permDeniedTitle: 'Local network permission required',
    permDeniedDesc: 'Allow Local Network access in your browser site settings, then rescan.',
    notFoundTitle: 'No camera found yet',
    notFoundDesc: 'Connect your camera and this device to the same Wi-Fi.',
  },
};

const LOOK_NAMES = {
  zh: {
    NC: '经典负片', CC: '经典正片', VLV: '鲜艳胶片', 'BW+': '高反差黑白',
    GD: '柔金胶片', NN: '柔和负片', PN: '人像负片', RN: '浓郁负片',
    RP: '清透正片', EC: '电影青橙', STD: '标准直出',
  },
  en: {
    NC: 'Classic Negative', CC: 'Classic Chrome', VLV: 'Velvia Film', 'BW+': 'High-Contrast B&W',
    GD: 'Soft Gold', NN: 'Soft Negative', PN: 'Portrait Negative', RN: 'Rich Negative',
    RP: 'Crisp Positive', EC: 'Cinematic Teal-Orange', STD: 'Standard',
  },
};

const CLIENTS = {
  zh: {
    macos: {
      name: 'PowerBox 助手 1.1.0',
      meta: 'macOS 13+ · Apple Silicon (M1–M4) · .zip（4.6 MB · 内置核心 1.1.2）',
      note: '支持 USB 安装、迁移和一键升级。若 PowerBox 菜单消失，可通过 USB 升级，保留已装插件和配置。',
      url: '/downloads/powerbox-v1.1.0/PowerBox-Installer-1.1.0-macOS-arm64.zip',
      label: '下载 macOS 版（1.1.0）',
    },
    windows: {
      name: 'PowerBox 助手 1.1.0',
      meta: 'Windows 10 / 11 (x64) · .zip（8.0 MB · 内置核心 1.1.2）',
      note: '支持 USB 安装、迁移和一键升级。升级保留插件和配置，完成后自动尝试恢复 Windows 读卡驱动。',
      url: '/downloads/powerbox-v1.1.0/PowerBox-Installer-1.1.0-Windows-x64.zip',
      label: '下载 Windows 版（1.1.0）',
    },
    android: {
      name: 'PowerBox 安装器',
      meta: 'Android · Type-C USB OTG · .apk',
      note: '手机通过 Type-C OTG 线直连相机，无电脑环境下也可完成首次基座部署与恢复。',
      url: '',
      label: '即将开放下载',
    },
  },
  en: {
    macos: {
      name: 'PowerBox Installer 1.1.0',
      meta: 'macOS 13+ · Apple Silicon (M1–M4) · .zip (4.6 MB · Core 1.1.2 built-in)',
      note: 'Install, migrate or update via USB. If the PowerBox menu disappears, update over USB to keep installed plugins and settings.',
      url: '/downloads/powerbox-v1.1.0/PowerBox-Installer-1.1.0-macOS-arm64.zip',
      label: 'Download for macOS (1.1.0)',
    },
    windows: {
      name: 'PowerBox Installer 1.1.0',
      meta: 'Windows 10 / 11 (x64) · .zip (8.0 MB · Core 1.1.2 built-in)',
      note: 'Install, migrate or update via USB. Updates keep plugins and settings. The app attempts to restore the Windows storage driver afterward.',
      url: '/downloads/powerbox-v1.1.0/PowerBox-Installer-1.1.0-Windows-x64.zip',
      label: 'Download for Windows (1.1.0)',
    },
    android: {
      name: 'PowerBox Installer',
      meta: 'Android · USB-C OTG · .apk',
      note: 'Connect directly to the camera with a USB-C OTG cable to install or recover without a computer.',
      url: '',
      label: 'Coming Soon',
    },
  },
};

function detectInitialLang() {
  const q = new URLSearchParams(location.search).get('lang');
  if (q === 'en' || q === 'zh') {
    try { localStorage.setItem(langKey, q); } catch (_) {}
    return q;
  }
  try { return localStorage.getItem(langKey) === 'en' ? 'en' : 'zh'; } catch (_) { return 'zh'; }
}

let lang = detectInitialLang();
const tr = () => I18N[lang];
let topStatusState = {state: 'scanning', count: 0};
let permissionDenied = false;
let missingHost = '';
let soundHintState = 'tap';
let currentLookCode = 'NC';
let currentOS = null;
let featCountVal = 9;
let lutCountVal = 11;

const selectedParam = new URLSearchParams(location.search).get('look') || '';
const selectedLook = /^[A-Z0-9][A-Z0-9+=-]{0,3}$/.test(selectedParam) ? selectedParam : '';

function syncSelectedLookCopy() {
  const h1 = byId('hero-title');
  if (h1) h1.textContent = selectedLook ? tr().heroTitleLook(selectedLook) : tr().heroTitle;
}

// ---------------------------------------------------------------------------
// 1. Theme Toggle (synced with /online/ pb_theme + <meta name="color-scheme">)
// ---------------------------------------------------------------------------
const colorSchemeMeta = document.querySelector('meta[name="color-scheme"]');
const darkQuery = window.matchMedia('(prefers-color-scheme: dark)');

function systemScheme() {
  return darkQuery.matches ? 'dark' : 'light';
}

function readStoredScheme() {
  try {
    const stored = localStorage.getItem(themeKey);
    return stored === 'dark' || stored === 'light' ? stored : null;
  } catch (_) {
    return null;
  }
}

function applyScheme(scheme) {
  if (colorSchemeMeta) colorSchemeMeta.content = scheme || 'light dark';
}

function currentRenderedScheme() {
  return readStoredScheme() || systemScheme();
}

const themeToggle = byId('theme-toggle');
if (themeToggle) {
  themeToggle.addEventListener('click', () => {
    const target = currentRenderedScheme() === 'dark' ? 'light' : 'dark';
    const next = target === systemScheme() ? null : target;
    try {
      if (next) localStorage.setItem(themeKey, next);
      else localStorage.removeItem(themeKey);
    } catch (_) {}
    applyScheme(next);
  });
}

window.addEventListener('storage', event => {
  if (event.key === themeKey) applyScheme(readStoredScheme());
  if (event.key === langKey) {
    const next = event.newValue === 'en' ? 'en' : 'zh';
    if (next !== lang) { lang = next; applyLang(); }
  }
});

// ---------------------------------------------------------------------------
// 2. Page Elevator Navigation (scroll-spy + targeted focus on dark stage)
// ---------------------------------------------------------------------------
const navLinks = [...document.querySelectorAll('.elevator a[data-nav]')];
const trackedSections = ['connect', 'markets', 'guide', 'download', 'plugin-kit']
  .map(id => byId(id))
  .filter(Boolean);

function setActiveNav(id) {
  for (const link of navLinks) {
    link.classList.toggle('is-active', link.dataset.nav === id);
  }
}

// Leave enough room below the final anchor to scroll past the installer.
const kitSection = byId('plugin-kit');
function syncKitAnchor() {
  kitSection.classList.toggle('is-destination', location.hash === '#plugin-kit');
}
syncKitAnchor();
window.addEventListener('hashchange', syncKitAnchor);

for (const link of navLinks) {
  link.addEventListener('click', event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const id = link.dataset.nav;
    if (id === 'plugin-kit') {
      // A pending initial fragment scroll can cancel a second smooth jump.
      event.preventDefault();
      if (location.hash !== link.hash) history.pushState(history.state, '', link.hash);
      syncKitAnchor();
      kitSection.scrollIntoView({behavior: 'instant', block: 'start'});
      byId('kit-copy').focus({preventScroll:true});
    }
    setActiveNav(id);
    if (id === 'download' || id === 'guide') {
      const target = byId(id);
      if (target) {
        target.classList.remove('is-highlight');
        void target.offsetWidth;
        target.classList.add('is-highlight');
      }
    }
  });
}

if ('IntersectionObserver' in window && trackedSections.length) {
  const observer = new IntersectionObserver(entries => {
    const visible = entries
      .filter(e => e.isIntersecting)
      .sort((a, b) => b.intersectionRatio - a.intersectionRatio);
    if (visible.length) {
      const selected = trackedSections.find(section => '#' + section.id === location.hash);
      const box = selected?.getBoundingClientRect();
      setActiveNav(box?.top < innerHeight && box.bottom > 96 ? selected.id : visible[0].target.id);
    }
  }, {rootMargin: '-22% 0px -58% 0px', threshold: [0.1, 0.4, 0.7]});
  for (const sec of trackedSections) observer.observe(sec);
}

// ---------------------------------------------------------------------------
// 3. LAN Camera Auto-Discovery
// ---------------------------------------------------------------------------
const devices = new Map();
let discoveryController = null;
let scanToken = 0;
let navigationTimer;

function privateOrigin(value) {
  const match = /^(?:http:\/\/)?(\d{1,3}(?:\.\d{1,3}){3})(?::6700)?\/?$/.exec(String(value).trim());
  if (!match) return null;
  const octets = match[1].split('.');
  if (octets.some(part => Number(part) > 255 || String(Number(part)) !== part)) return null;
  const [a, b] = octets.map(Number);
  if (!(a === 10 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168))) return null;
  return `http://${match[1]}:6700`;
}

function savedOrigins() {
  try {
    const saved = JSON.parse(localStorage.getItem(configKey) || '[]');
    return Array.isArray(saved)
      ? [...new Set(saved.map(privateOrigin).filter(Boolean))].slice(0, maxCameras)
      : [];
  } catch (_) {
    return [];
  }
}

function rememberOrigin(origin) {
  const valid = privateOrigin(origin);
  if (!valid) return;
  try {
    const next = [valid, ...savedOrigins().filter(x => x !== valid)].slice(0, maxCameras);
    localStorage.setItem(configKey, JSON.stringify(next));
  } catch (_) {}
}

function updateTopStatus(state, count = 0) {
  topStatusState = {state, count};
  const pill = byId('top-status');
  if (!pill) return;
  const dot = pill.querySelector('.status-dot');
  const text = pill.querySelector('.status-text');
  pill.classList.toggle('is-online', state === 'online');
  dot.classList.toggle('is-scanning', state === 'scanning');
  dot.classList.toggle('is-online', state === 'online');
  if (state === 'online') text.textContent = tr().topOnline(count);
  else if (state === 'scanning') text.textContent = tr().topScanning;
  else text.textContent = tr().topIdle;
}

function showDevice(device) {
  if (devices.has(device.origin)) return;
  const row = document.createElement('li');
  row.className = 'device';
  const info = document.createElement('div');
  info.className = 'device-info';
  const name = document.createElement('h2');
  name.className = 'device-name';
  name.textContent = device.model;
  const address = document.createElement('p');
  address.className = 'device-address';
  const dot = document.createElement('span');
  dot.className = 'online-dot';
  dot.setAttribute('aria-hidden', 'true');
  const url = document.createElement('span');
  url.textContent = device.origin;
  address.append(dot, url);

  const open = document.createElement('a');
  open.className = 'device-open';
  open.href = device.origin + (selectedLook
    ? '/?tab=looks&look=' + encodeURIComponent(selectedLook)
    : '/?tab=manage');
  open.rel = 'noreferrer';
  const openLabel = () => (selectedLook ? tr().openWrite(selectedLook) : tr().openCamera);
  open.append(openLabel());
  const arrow = document.createElement('span');
  arrow.setAttribute('aria-hidden', 'true');
  arrow.textContent = '↗';
  open.append(arrow);

  open.addEventListener('click', event => {
    if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    discoveryController?.abort('navigation');
    open.setAttribute('aria-busy', 'true');
    open.firstChild.textContent = tr().opening;
    clearTimeout(navigationTimer);
    navigationTimer = setTimeout(() => {
      open.removeAttribute('aria-busy');
      open.firstChild.textContent = openLabel();
    }, 8000);
  });

  info.append(name, address);
  row.append(info, open);
  devices.set(device.origin, {row, open});

  byId('cameras').append(row);
  byId('cameras').hidden = false;
  byId('scan-bar').hidden = true;
  byId('empty-state').hidden = true;
  updateTopStatus('online', devices.size);
}

async function identifyCamera(origin, signal) {
  try {
    const response = await fetch(origin + '/api/discovery', {
      credentials: 'omit',
      redirect: 'error',
      cache: 'no-store',
      targetAddressSpace: 'local',
      signal,
    });
    if (!response.ok) return null;
    const data = await response.json();
    if (data.brand !== 'PowerBox' || typeof data.model !== 'string' || !data.model.trim()) return null;
    const ip = privateOrigin(data.ip || '');
    if (data.ip && (!ip || data.port !== 6700)) return null;
    return {origin: ip || origin, model: data.model.slice(0, 40)};
  } catch (_) {
    return null;
  }
}

async function networkPermission() {
  try {
    return (await navigator.permissions.query({name: 'local-network'})).state;
  } catch (_) {
    return 'prompt';
  }
}

function renderScanCopy() {
  const s = tr();
  byId('empty-state').textContent = permissionDenied ? s.permDeniedTitle : missingHost ? s.manualMissing : s.notFoundTitle;
  byId('discovery-status').textContent = permissionDenied ? s.permDeniedDesc : missingHost ? s.manualCheck(missingHost) : s.notFoundDesc;
}

async function discoverNearby({auto = false, manual = null} = {}) {
  if (discoveryController) discoveryController.abort('superseded');
  const myToken = ++scanToken;
  const controller = new AbortController();
  discoveryController = controller;

  const discoverBtn = byId('discover');
  const scanBar = byId('scan-bar');
  const camerasEl = byId('cameras');
  const emptyEl = byId('empty-state');

  devices.clear();
  camerasEl.replaceChildren();
  camerasEl.hidden = true;
  emptyEl.hidden = true;
  scanBar.hidden = false;
  permissionDenied = false;
  missingHost = '';
  renderScanCopy();
  discoverBtn.disabled = true;
  updateTopStatus('scanning');

  const timeoutMs = manual ? 6000 : auto ? 7000 : 14000;
  const timeout = setTimeout(() => controller.abort('timeout'), timeoutMs);
  const targets = manual ? [manual] : [...new Set([...savedOrigins(), ...localNames])];
  const seen = new Set();

  try {
    await Promise.all(targets.map(async origin => {
      const device = await identifyCamera(origin, controller.signal);
      if (device && (!manual || manual === device.origin) && !controller.signal.aborted && myToken === scanToken) {
        seen.add(device.origin);
        rememberOrigin(device.origin);
        showDevice(device);
      }
    }));

    if (myToken !== scanToken) return;
    if (controller.signal.aborted && controller.signal.reason !== 'timeout') return;

    window.pbReports?.record('discovery', seen.size ? 'ok' : 'not_found', 'discovery');
    if (devices.size) {
      updateTopStatus('online', devices.size);
    } else {
      const permission = await networkPermission();
      if (myToken !== scanToken) return;
      permissionDenied = permission === 'denied';
      missingHost = manual ? new URL(manual).host : '';
      renderScanCopy();
      scanBar.hidden = true;
      emptyEl.hidden = false;
      updateTopStatus('idle');
    }
  } finally {
    clearTimeout(timeout);
    if (myToken === scanToken) discoverBtn.disabled = false;
  }
}

byId('discover')?.addEventListener('click', () => discoverNearby({auto: false}));
byId('top-status')?.addEventListener('click', () => {
  byId('connect')?.scrollIntoView({behavior: 'smooth'});
  if (!devices.size) discoverNearby({auto: false});
});

// ---------------------------------------------------------------------------
// 4. Hero LUT Live Compare Slider + Synced Preset Switcher
// ---------------------------------------------------------------------------
const compareEl = byId('lut-compare');
const compareRange = byId('compare-range');
const compareBefore = byId('compare-before');
const compareAfter = byId('compare-after');
const compareLabel = byId('compare-label');
const heroLutMore = byId('hero-lut-more');
const heroPills = [...document.querySelectorAll('#hero-lut-pills .lpill')];
const marketTiles = [...document.querySelectorAll('#market-lut-grid .ltile')];

function syncComparePos() {
  if (!compareEl || !compareRange) return;
  compareEl.style.setProperty('--pos', compareRange.value + '%');
}
compareRange?.addEventListener('input', syncComparePos);
syncComparePos();

function selectPreviewLook(code, {scrollToHero = false} = {}) {
  if (!Object.hasOwn(LOOK_NAMES.zh, code)) return;
  currentLookCode = code;
  const lookName = LOOK_NAMES[lang][code] || LOOK_NAMES.zh[code];
  if (compareAfter) {
    compareAfter.src = `/looks/covers/${code}-feature.webp`;
    compareAfter.alt = `${code} ${lookName}`;
  }
  if (compareBefore) {
    compareBefore.src = `/looks/covers/${code}-original.webp`;
  }
  if (compareLabel) compareLabel.textContent = `${code} ${lookName}`;
  if (heroLutMore) heroLutMore.href = '/looks/samples/#' + encodeURIComponent(code);

  for (const btn of heroPills) btn.classList.toggle('is-active', btn.dataset.look === code);
  for (const tile of marketTiles) tile.classList.toggle('is-active', tile.dataset.look === code);

  if (scrollToHero && window.innerWidth <= 980) {
    compareEl?.scrollIntoView({behavior: 'smooth', block: 'center'});
  }
}

for (const btn of heroPills) {
  btn.addEventListener('click', () => selectPreviewLook(btn.dataset.look));
}
for (const tile of marketTiles) {
  tile.addEventListener('click', () => selectPreviewLook(tile.dataset.look, {scrollToHero: true}));
}

if (selectedLook && LOOK_NAMES.zh[selectedLook]) {
  selectPreviewLook(selectedLook);
}

// ---------------------------------------------------------------------------
// 5. Feature Market Real Camera Screenshot Carousel
// ---------------------------------------------------------------------------
const shotImgs = [...document.querySelectorAll('#shot-stage .fshot-img')];
const shotDots = [...document.querySelectorAll('#shot-dots i')];
const shotTitleEl = byId('shot-title');
const shotBadgeEl = byId('shot-badge');
const shotIndexEl = byId('shot-index');
const shotStageEl = byId('shot-stage');
let shotIdx = 0;
let shotTimer = null;

function renderShot(index) {
  if (!shotImgs.length) return;
  shotIdx = (index + shotImgs.length) % shotImgs.length;
  shotImgs.forEach((img, i) => img.classList.toggle('is-active', i === shotIdx));
  shotDots.forEach((dot, i) => dot.classList.toggle('is-active', i === shotIdx));
  const cur = shotImgs[shotIdx];
  if (shotTitleEl) shotTitleEl.textContent = (lang === 'en' ? cur.dataset.titleEn : cur.dataset.title) || cur.dataset.title || '';
  if (shotBadgeEl) shotBadgeEl.textContent = (lang === 'en' ? cur.dataset.badgeEn : cur.dataset.badge) || cur.dataset.badge || '';
  if (shotIndexEl) shotIndexEl.textContent = `${shotIdx + 1} / ${shotImgs.length}`;
}

function startCarousel() {
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches || shotImgs.length < 2) return;
  stopCarousel();
  shotTimer = setInterval(() => renderShot(shotIdx + 1), 4500);
}
function stopCarousel() {
  if (shotTimer) clearInterval(shotTimer);
  shotTimer = null;
}

byId('shot-prev')?.addEventListener('click', () => { renderShot(shotIdx - 1); startCarousel(); });
byId('shot-next')?.addEventListener('click', () => { renderShot(shotIdx + 1); startCarousel(); });
shotStageEl?.addEventListener('mouseenter', stopCarousel);
shotStageEl?.addEventListener('mouseleave', startCarousel);
shotStageEl?.addEventListener('focusin', stopCarousel);
shotStageEl?.addEventListener('focusout', startCarousel);
renderShot(0);
startCarousel();

// ---------------------------------------------------------------------------
// 6. Shutter Sound Instant Preview Player (same-origin WAV)
// ---------------------------------------------------------------------------
const soundRows = [...document.querySelectorAll('.srow[data-sound-id]')];
const soundHint = byId('sound-hint');
let activeAudio = null;
let activeRow = null;

function stopSound() {
  if (activeAudio) {
    activeAudio.pause();
    activeAudio.currentTime = 0;
    activeAudio = null;
  }
  if (activeRow) {
    activeRow.classList.remove('is-playing');
    activeRow.querySelector('.play-ic').textContent = '▶';
    activeRow.querySelector('.srow-r').textContent = activeRow.dataset.duration || '';
    activeRow = null;
  }
}

for (const row of soundRows) {
  row.addEventListener('click', async () => {
    if (activeRow === row) {
      stopSound();
      return;
    }
    stopSound();
    const id = row.dataset.soundId;
    const audio = new Audio(`/v1/shutter-sounds/${encodeURIComponent(id)}/audio`);
    activeAudio = audio;
    activeRow = row;
    row.classList.add('is-playing');
    row.querySelector('.play-ic').textContent = '❚❚';
    row.querySelector('.srow-r').innerHTML = '<span class="eq" aria-hidden="true"><i></i><i></i><i></i><i></i></span>';
    soundHintState = 'playing';
    if (soundHint) soundHint.textContent = tr().soundPlaying;

    const finish = () => {
      if (activeRow === row) stopSound();
      soundHintState = 'tap';
      if (soundHint) soundHint.textContent = tr().soundTap;
    };
    audio.addEventListener('ended', finish, {once: true});
    audio.addEventListener('error', () => {
      finish();
      soundHintState = 'fallback';
      if (soundHint) soundHint.textContent = tr().soundFallback;
    }, {once: true});
    try {
      await audio.play();
    } catch (_) {
      finish();
    }
  });
}

// ---------------------------------------------------------------------------
// 7. Client Download OS Switcher (auto-detect current OS)
// ---------------------------------------------------------------------------
const osTabs = [...document.querySelectorAll('.os-tab[data-os]')];

function detectOS() {
  const ua = (navigator.userAgentData?.platform || navigator.userAgent || '').toLowerCase();
  if (ua.includes('android')) return 'android';
  if (ua.includes('win')) return 'windows';
  return 'macos';
}

const detectedOS = detectOS();

function renderClientOS(osKey) {
  currentOS = osKey;
  const table = CLIENTS[lang] || CLIENTS.zh;
  const info = table[osKey] || table.macos;
  for (const tab of osTabs) {
    const active = tab.dataset.os === osKey;
    tab.classList.toggle('is-active', active);
    tab.setAttribute('aria-selected', String(active));
  }
  const nameEl = byId('dl-name');
  const metaEl = byId('dl-meta');
  const noteEl = byId('dl-note');
  const curTag = byId('dl-current-tag');
  const cta = byId('dl-cta');
  if (nameEl) nameEl.textContent = info.name;
  if (metaEl) metaEl.textContent = info.meta;
  if (noteEl) noteEl.textContent = info.note;
  if (curTag) curTag.hidden = osKey !== detectedOS;
  if (cta) {
    cta.textContent = info.label;
    if (info.url) {
      cta.href = info.url;
      cta.setAttribute('download', '');
      cta.classList.remove('is-disabled');
      cta.removeAttribute('aria-disabled');
      cta.removeAttribute('tabindex');
    } else {
      cta.removeAttribute('href');
      cta.removeAttribute('download');
      cta.classList.add('is-disabled');
      cta.setAttribute('aria-disabled', 'true');
      cta.setAttribute('tabindex', '-1');
    }
  }
}

for (const tab of osTabs) {
  tab.addEventListener('click', () => renderClientOS(tab.dataset.os));
}

function syncMarketCounts() {
  const featAll = byId('feat-all-link');
  if (featAll) {
    featAll.innerHTML = `${tr().featAll(`<span id="feature-count">${featCountVal}</span>`)} <span class="arrow" aria-hidden="true">→</span>`;
  }
  const lutAll = byId('lut-all-link');
  if (lutAll) {
    lutAll.innerHTML = tr().lutAll(`<span id="lut-count">${lutCountVal}</span>`);
  }
}

const kitText = byId('kit-text');
const kitStatus = byId('kit-status');
function kitPrompt(strings) {
  const url = new URL(kitSection.querySelector('.kit-download').getAttribute('href'), 'https://pb.susukele.com/');
  const acceptance = new URL(kitSection.querySelector('.kit-acceptance').getAttribute('href'), url);
  return strings.kitPrompt(url.href, acceptance.href, new URL('SHA256SUMS.txt', url).href);
}
byId('kit-copy').addEventListener('click', async () => {
  const strings = tr();
  try {
    await navigator.clipboard.writeText(kitText.value);
    kitStatus.textContent = strings.kitCopied;
  } catch {
    kitStatus.textContent = strings.kitManual;
    kitText.focus();
    kitText.select();
  }
});

function applyLang() {
  const s = tr();
  kitText.value = kitPrompt(s);
  kitText.scrollTop = 0;
  kitStatus.textContent = '';
  document.documentElement.lang = lang === 'en' ? 'en' : 'zh-CN';
  document.title = s.docTitle;
  const btn = byId('lang-toggle');
  if (btn) btn.textContent = s.langBtn;
  for (const el of document.querySelectorAll('[data-i18n]')) {
    const k = el.dataset.i18n;
    if (typeof s[k] === 'string') el.textContent = s[k];
  }
  for (const el of document.querySelectorAll('[data-i18n-html]')) {
    const k = el.dataset.i18nHtml;
    if (typeof s[k] === 'string') el.innerHTML = s[k];
  }
  const footLinks = byId('dl-foot-links');
  if (footLinks) {
    footLinks.innerHTML = `${s.dlFootPrefix}<a href="https://github.com/xyzhangxin/sony-a6700-powerful/releases" target="_blank" rel="noopener">GitHub</a> · <a href="/downloads/powerbox-v1.1.0/SHA256SUMS.txt" target="_blank" rel="noopener">SHA-256</a>`;
  }
  syncSelectedLookCopy();
  syncMarketCounts();
  selectPreviewLook(currentLookCode);
  renderShot(shotIdx);
  renderClientOS(currentOS || detectedOS);
  updateTopStatus(topStatusState.state, topStatusState.count);
  if (soundHint) {
    soundHint.textContent = soundHintState === 'playing' ? s.soundPlaying : soundHintState === 'fallback' ? s.soundFallback : s.soundTap;
  }
  renderScanCopy();
  for (const {open} of devices.values()) {
    if (open.firstChild && open.getAttribute('aria-busy') !== 'true') {
      open.firstChild.textContent = selectedLook ? s.openWrite(selectedLook) : s.openCamera;
    }
  }
}

byId('lang-toggle')?.addEventListener('click', () => {
  lang = lang === 'en' ? 'zh' : 'en';
  try { localStorage.setItem(langKey, lang); } catch (_) {}
  applyLang();
});

applyLang();


// ---------------------------------------------------------------------------
// 8. Progressive Dynamic Catalog Counts (graceful silent fallback)
// ---------------------------------------------------------------------------
fetch('/catalog/a6700-2.00.json', {cache: 'no-cache'})
  .then(res => (res.ok ? res.json() : null))
  .then(data => {
    if (!data) return;
    const featCount = Array.isArray(data.verified_features) ? data.verified_features.length : 0;
    const lutCount = Array.isArray(data.look_assets) ? data.look_assets.length : 0;
    if (featCount) featCountVal = featCount;
    if (lutCount) lutCountVal = lutCount;
    syncMarketCounts();
  })
  .catch(() => {});

// ---------------------------------------------------------------------------
// 9. Legacy Hash Redirects & Lifecycle
// ---------------------------------------------------------------------------
function openLegacyTab() {
  const key = location.hash.slice(1);
  if (['features', 'sounds', 'looks', 'manage'].includes(key)) {
    location.replace('/online/?tab=' + key);
    return true;
  }
  return false;
}

// PBA opens the same homepage via /welcome/ after install or migration.
// Consume the entry path without navigating, so reloads are ordinary visits.
const entry = new URL(location.href);
const postInstall = ['/welcome/', '/welcome', '/welcome/index.html'].includes(entry.pathname);
if (postInstall) {
  entry.pathname = '/';
  if (entry.searchParams.get('from') === 'migrate') entry.searchParams.delete('from');
  history.replaceState(history.state, '', entry);
}
const guide = window.mountCameraGuide?.({autoOpen: postInstall, privateOrigin, discoverNearby});

window.addEventListener('hashchange', openLegacyTab);
window.addEventListener('pagehide', () => {
  discoveryController?.abort('navigation');
  clearTimeout(navigationTimer);
  stopCarousel();
  stopSound();
});
window.addEventListener('pageshow', event => {
  if (event.persisted) {
    startCarousel();
    if (!guide?.open) discoverNearby({auto: true});
  }
});

if (!openLegacyTab() && !guide?.open) {
  discoverNearby({auto: true});
}
