// Only the home page discovers cameras. Both guides use original camera frames.
(() => {
  window.mountCameraGuide = ({autoOpen=false, privateOrigin, discoverNearby}) => {
    const wifiHelp=document.querySelector('[data-wifi-help]');
    if (!wifiHelp || !window.HTMLDialogElement?.prototype.showModal) return;
    const dlg=document.createElement('dialog');
    dlg.className='pb-wifi-guide';
    dlg.setAttribute('aria-labelledby','pg-title');
    document.body.append(dlg);
    const t=(zh,en)=>document.documentElement.lang.startsWith('en') ? en : zh;

    let lastAddress='';
    function open(manual,initial=false) {
      const title=manual ? t('手动连接相机','Connect by IP') : t('让相机连上 Wi-Fi','Connect your camera to Wi-Fi');
      const steps=manual ? [
        t('按 <b>MENU</b>，进入「设置」，翻到最下方的 <b>PowerBox</b>。','Press <b>MENU</b>, open Setup and scroll down to <b>PowerBox</b>.'),
        t('查看「<b>连接管理</b>」右侧的 <b>IP:端口</b>。','Read the <b>IP:port</b> next to <b>Connection Management</b>.'),
        t('在下方输入完整地址，点击「<b>连接相机</b>」。','Enter the full address below and select <b>Connect</b>.')
      ] : [
        t('按 <b>MENU</b> → 网络 → Wi-Fi，将「<b>Wi-Fi 连接</b>」设为「开」。','Press <b>MENU</b> → Network → Wi-Fi. Set <b>Wi-Fi Connect</b> to On.'),
        t('打开「<b>访问点手动设置</b>」，选择手机或电脑正在使用的 Wi-Fi。','Open <b>Access Point Set.</b> and choose the same Wi-Fi network as your phone or computer.'),
        t('输入 <b>Wi-Fi 密码</b>，连续选择两次「确定」。','Enter the <b>Wi-Fi password</b> and select OK twice.')
      ];
      const tip=manual
        ? t('下次在同一 Wi-Fi 下，也可在浏览器地址栏输入 <code>http://192.168.0.89:6700</code>（以机身显示为准）。','On the same Wi-Fi, you can also enter your camera’s URL in the browser address bar, e.g. <code>http://192.168.0.89:6700</code>.')
        : t('搜不到 Wi-Fi？等相机空闲后，关机再开机试试。','Network not listed? Once the camera has restarted and is idle, turn it off and back on.');
      const frame=manual?'management':'register';
      const alt=manual?t('PowerBox 菜单，连接管理右侧显示 IP 和端口','PowerBox menu showing the address next to Connection Management')
        :t('相机 Wi-Fi 菜单，已选中访问点手动设置','Camera Wi-Fi menu showing Access Point Set.');
      const primary=manual
        ? `<form novalidate>
            <div class="pg-field">
              <input id="pg-ip" type="text" inputmode="url" enterkeyhint="go" autocomplete="off" autocapitalize="none" spellcheck="false" aria-label="${t('相机 IP 和端口','Camera IP and port')}" aria-describedby="pg-error" placeholder="192.168.0.89:6700">
              <button type="submit" class="pg-primary">${t('连接相机','Connect')}</button>
            </div>
            <p role="alert" id="pg-error"></p>
          </form>`
        : `<button type="button" class="pg-primary" data-connected>${t('已连接 Wi-Fi','Connected to Wi-Fi')}<span aria-hidden="true">→</span></button>`;
      dlg.innerHTML=`<div class="pg-inner">
        <div class="pg-head">
          <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M2 8a16 16 0 0 1 20 0M5.5 12a10.5 10.5 0 0 1 13 0M9 16a5 5 0 0 1 6 0"/><circle cx="12" cy="20" r="1.3" stroke="none" fill="currentColor"/></svg>
          <h2 id="pg-title" tabindex="-1">${title}</h2>
          <button type="button" class="pg-close" aria-label="${t('关闭','Close')}">×</button>
        </div>
        <div class="pg-layout">
          <img width="640" height="480" src="/connection-guide/${frame}.png" alt="${alt}">
          <div class="pg-instructions"><ol>${steps.map(step=>`<li>${step}</li>`).join('')}</ol>
            <p class="pg-tip">${tip}</p></div>
        </div>
        <div class="pg-action">${primary}</div>
      </div>`;
      dlg.querySelector('.pg-close').onclick=()=>dlg.close();
      dlg.returnValue='';
      if(manual){
        const input=dlg.querySelector('#pg-ip');
        const error=dlg.querySelector('#pg-error');
        input.value=lastAddress;
        input.oninput=()=>{
          input.removeAttribute('aria-invalid');
          error.textContent='';
        };
        input.form.onsubmit=event=>{
          event.preventDefault();
          const origin=privateOrigin(input.value);
          if(!origin){
            input.setAttribute('aria-invalid','true');
            error.textContent=t('请输入相机的局域网 IP 和端口，例如 192.168.0.89:6700。','Enter the local IP and port, e.g. 192.168.0.89:6700.');
            input.focus();
            return;
          }
          lastAddress=new URL(origin).host;
          dlg.close();
          discoverNearby({manual:origin});
          const results=document.getElementById('results');
          results.tabIndex=-1;
          results.focus({preventScroll:true});
          results.scrollIntoView({block:'nearest'});
        };
      }else dlg.querySelector('[data-connected]').onclick=()=>dlg.close('connected');
      // Dismissing the installer prompt starts the normal home scan. Closing
      // help opened later leaves any existing results alone.
      dlg.onclose=()=>{
        if(initial || dlg.returnValue==='connected')discoverNearby({auto:true});
      };
      dlg.showModal();
      dlg.querySelector('h2').focus({preventScroll:true});
      dlg.scrollTop=0;
      window.pbReports?.record('guide','ok');
    }
    wifiHelp.addEventListener('click',()=>open(false));
    document.querySelector('[data-ip-help]')?.addEventListener('click',()=>open(true));
    if(autoOpen)open(false,true);
    return dlg;
  };
})();
