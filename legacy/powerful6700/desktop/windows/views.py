"""Mac-layout Qt views. Only presentation; commands/transactions remain shared."""
from pathlib import Path
import time
import sys
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QPixmap, QIcon, QDesktopServices
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (QWidget, QFrame, QVBoxLayout, QHBoxLayout, QGridLayout,
    QScrollArea, QLayout, QComboBox, QMenu, QDialog, QPlainTextEdit, QSizePolicy, QPushButton)
from a6700_unlock import __version__
from a6700_unlock.notice import operation_notice
from importlib.resources import files
from design import (label,button,panel,line,row,column,pill,Segments,Symbol,CheckBox,FeatureRowFrame,
                    attach_tooltip,ACCENT,INK,MUTED,AMBER,FEATURES,ActivityIndicator,symbol_icon)
from market_views import ShutterSoundMarketWidget


class PageViewport(QScrollArea):
    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self.widgetResizable() and self.widget() is not None:
            self.widget().resize(self.viewport().size())


def title(layout,text,subtitle=''):
    layout.addWidget(label(text,'title'))
    if subtitle: layout.addWidget(label(subtitle,'muted'))


def icon_text(layout,kind,text,role='heading',color=ACCENT,size=20):
    box=row(layout);box.addWidget(Symbol(kind,size,color));box.addWidget(label(text,role));return box


def disclosure(layout,text,items,opened,callback):
    button(layout,('⌄  ' if opened else '›  ')+text,callback,'quiet')
    if opened:
        for item in items:layout.addWidget(label(item,'muted'))


class Views:
    def build_shell(self,demo):
        self.action='unlock';self.disclosures=set();self.progress=[];self.cancel_requested=False
        self.operation_started_at=None
        self.elapsed_timer=QTimer(self);self.elapsed_timer.setInterval(1000);self.elapsed_timer.timeout.connect(self.update_elapsed);self.elapsed_timer.start()
        self.mode=QComboBox(self);self.mode.addItems(['相机','演示']);self.mode.setCurrentIndex(1 if demo else 0)
        self.mode.hide();self.mode.currentIndexChanged.connect(self.change_mode)
        shell=QWidget();shell.setObjectName('shell');self.setCentralWidget(shell)
        self.outer=QVBoxLayout(shell);self.outer.setContentsMargins(0,0,0,0);self.outer.setSpacing(0)
        self.header=QFrame();self.header.setObjectName('header');h=QHBoxLayout(self.header)
        h.setContentsMargins(28,16,28,16);h.setSpacing(12)
        self.mark=label('',wrap=False);self.mark.setFixedSize(40,40)
        icon=(Path(sys._MEIPASS)/'Powerful6700.png' if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]/'品牌/Powerful6700.png')
        self.setWindowIcon(QIcon(str(icon)));self.mark.setPixmap(QPixmap(str(icon)).scaled(40,40,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation));h.addWidget(self.mark)
        brand=column(h,3);brand.addWidget(label('Powerful6700','heading',False));brand.addWidget(label('固件 2.00 · 开发测试版','small',False))
        h.addStretch()
        self.app_update_button = button(h, '', self.update_app_download, 'secondary')
        self.app_update_button.setObjectName('appUpdateButton')
        self.dismiss_app_update_button = button(h, '稍后', self.dismiss_app_update, 'quiet')
        self.dismiss_app_update()
        self.demo_button=button(h,'',self.demo_settings,'iconButton');self.demo_button.setFixedSize(28,28)
        self.demo_button.setAccessibleName('演示设置');attach_tooltip(self.demo_button,'演示场景与连接设置')
        demo_icon=Symbol('sliders',18);demo_icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        d=QHBoxLayout(self.demo_button);d.setContentsMargins(5,5,5,5);d.addWidget(demo_icon)
        self.feedback_button=button(h,'意见反馈',self.show_feedback,'link');self.feedback_button.setAccessibleName('意见反馈');self.feedback_button.setToolTip('填写问题和图片，按需采集并上传相机日志');self.feedback_button.setIcon(symbol_icon('bubble',14,ACCENT));self.feedback_button.setIconSize(QSize(14,14))
        self.mode_symbol=Symbol('cable',15);h.addWidget(self.mode_symbol)
        self.mode_status=label('相机模式','accent',False);self.mode_status.setStyleSheet('font-size:11px; font-weight:600;');h.addWidget(self.mode_status)
        self.mode_segments=Segments([(1,'演示'),(0,'相机')],self.mode.currentIndex(),self.mode.setCurrentIndex);self.mode_segments.setFixedWidth(122);h.addWidget(self.mode_segments)
        help_button=button(h,'',self.help_menu,'iconButton');help_button.setFixedSize(28,28);help_button.setAccessibleName('帮助与版本');attach_tooltip(help_button,'帮助与版本')
        self.update_dot=QWidget(help_button);self.update_dot.setFixedSize(8,8)
        self.update_dot.setStyleSheet('background:#e5484d;border-radius:4px;')
        self.update_dot.move(18,2);self.update_dot.hide();self.update_dot.setToolTip('相机功能包已更新')
        i=QHBoxLayout(help_button);i.setContentsMargins(5,5,5,5);sym=Symbol('more',18,MUTED);sym.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents);i.addWidget(sym)
        self.help_button=help_button;self.outer.addWidget(self.header)
        self.viewing_market = False
        self.return_to_market_after_connect = False
        self.subnav_frame = QFrame(); self.subnav_frame.setObjectName('header')
        nav = QHBoxLayout(self.subnav_frame); nav.setContentsMargins(28, 0, 28, 10); nav.setSpacing(10)
        self.camera_tab = button(nav, '相机', self.open_camera_workspace, 'navTab')
        self.camera_tab.setCheckable(True); self.camera_tab.setChecked(True)
        self.camera_tab.setFixedHeight(32)
        self.camera_tab.setIcon(symbol_icon('camera', 14, ACCENT, 4)); self.camera_tab.setIconSize(QSize(18, 14))
        self.market_tab = button(nav, '快门声市场', self.open_market, 'navTab')
        self.market_tab.setObjectName('marketNavTab')
        self.market_tab.setCheckable(True)
        self.market_tab.setFixedHeight(32)
        self.market_tab.setIcon(symbol_icon('waveform', 14, ACCENT, 4)); self.market_tab.setIconSize(QSize(18, 14))
        nav.addStretch()
        self.outer.addWidget(self.subnav_frame)
        self.step_frame=QFrame();self.step_frame.setObjectName('steps');self.step_layout=QHBoxLayout(self.step_frame);self.step_layout.setContentsMargins(28,11,28,13);self.step_layout.setSpacing(20)
        self.outer.addWidget(self.step_frame)
        self.return_market_banner = QFrame(); self.return_market_banner.setStyleSheet('background:#f2f7f5;border-bottom:1px solid #dce6e2;')
        rb = QHBoxLayout(self.return_market_banner); rb.setContentsMargins(28, 8, 28, 8); rb.setSpacing(10)
        rb.addWidget(Symbol('waveform', 15, ACCENT))
        rb.addWidget(label('相机连接并检查通过后将自动返回快门声市场', 'accent', False))
        rb.addStretch()
        button(rb, '返回市场', self.open_market, 'compactSecondary')
        self.return_market_banner.hide()
        self.outer.addWidget(self.return_market_banner)
        self._header_sep = line(self.outer)
        self.scroll=PageViewport();self.scroll.setWidgetResizable(True);self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);self.outer.addWidget(self.scroll,1)
        self.market_widget = ShutterSoundMarketWidget(self.audio_market, self._market_controller(), self)
        self.market_widget.hide()
        self.outer.addWidget(self.market_widget, 1)
        self.footer_host=QWidget();f=QVBoxLayout(self.footer_host);f.setContentsMargins(0,0,0,0);f.setSpacing(0);self.footer_layout=f;self.outer.addWidget(self.footer_host)
        self.render_loading('正在检查本机组件…')

    @staticmethod
    def clear(box):
        while box.count():
            item=box.takeAt(0)
            if item.widget():item.widget().deleteLater()
            elif item.layout():Views.clear(item.layout())

    def page(self,text,subtitle=''):
        widget=QWidget();widget.setObjectName('page');layout=QVBoxLayout(widget)
        layout.setContentsMargins(28,20,28,20);layout.setSpacing(18)
        if text:title(layout,text,subtitle)
        old=self.scroll.takeWidget()
        if old:old.deleteLater()
        self.scroll.setWidget(widget);self.progress_label=None;self.elapsed_label=None;self.progress_log_label=None
        return layout

    def refresh_chrome(self,phase):
        s=self.state;stage=0 if phase in ('notice','preparation') or (phase in ('progress','result') and s.get('action')=='inspect') else 1
        self.mode_segments.select(self.mode.currentIndex());self.mode_segments.setEnabled(self.mode.isEnabled())
        self.demo_button.setVisible(not self.physical);self.demo_button.setEnabled(not self.inflight and not s.get('busy'))
        self.mode_symbol.kind='cable' if self.physical else 'play';self.mode_symbol.update()
        self.mode_status.setText(('相机已检查' if s.get('compatible') else '相机模式') if self.physical else '演示模式 · 不连接相机')
        if hasattr(self, 'camera_tab'):
            self.camera_tab.setChecked(not self.viewing_market)
            self.camera_tab.setEnabled(not self.camera_operation_active())
            self.market_tab.setChecked(self.viewing_market)
            self.market_tab.setEnabled(not self.camera_operation_active())
        if hasattr(self, 'market_widget'):
            self.step_frame.setVisible(not self.viewing_market)
            self._header_sep.setVisible(not self.viewing_market)
            self.scroll.setVisible(not self.viewing_market)
            self.footer_host.setVisible(not self.viewing_market)
            self.return_market_banner.setVisible((not self.viewing_market) and self.return_to_market_after_connect)
            self.market_widget.setVisible(self.viewing_market)
            if self.viewing_market:
                self.market_widget.refresh()
        self.clear(self.step_layout)
        for i,name in enumerate(['准备并连接','功能管理']):
            if i:self.step_layout.addWidget(label('›','small',False))
            group=QWidget();r=QHBoxLayout(group);r.setContentsMargins(0,0,0,0);r.setSpacing(7)
            badge=label('✓' if stage>i else str(i+1),'',False);badge.setFixedSize(19,19);badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setStyleSheet('border-radius:9px; font-size:11px; font-weight:600;'+('background:#145e4f;color:white;' if stage>=i else 'border:1px solid #a7afac;color:#929c96;'))
            r.addWidget(badge);t=label(name,'',False);t.setStyleSheet(f'font-size:12px;color:{ACCENT if stage>=i else "#929c96"};font-weight:{600 if stage==i else 400};');r.addWidget(t);self.step_layout.addWidget(group)
        self.step_layout.addStretch()
        if stage>0:button(self.step_layout,'查看须知',self.review_notice,'quiet')

    def toggle_details(self,key):
        if key in self.disclosures:self.disclosures.remove(key)
        else:self.disclosures.add(key)
        self.render()

    def help_menu(self):
        self.update_dot.hide()
        m=QMenu(self)
        if self.physical:
            check_title = '正在检查应用更新…' if self.app_update_request else '检查应用更新'
            check = m.addAction(check_title, self.check_app_update)
            check.setEnabled(not self.app_update_request and not self.inflight and not self.state.get('busy'))
            startup = m.addAction('启动时检查应用更新')
            startup.setCheckable(True)
            startup.setChecked(self.update_preferences.value('checkAtStartup', True, type=bool))
            startup.toggled.connect(lambda checked: self.update_preferences.setValue('checkAtStartup', checked))
            if self.app_update_archive:
                m.addAction('查看已下载的新版', self.update_app_download)
            elif self.app_release and self.app_download_progress is None:
                download = m.addAction(f"下载新版 {self.app_release['version']}", self.update_app_download)
                download.setEnabled(not self.app_update_request and not self.inflight and not self.state.get('busy'))
            m.addSeparator()
            m.addAction('检查相机功能包',lambda:self.command('check_updates'))
            if getattr(self,'update_status',None):
                m.addSection(self.update_status)
            m.addAction('统计与诊断…', self.show_usage_settings)
            m.addSeparator()
        m.addAction('查看操作前须知',self.review_notice);m.addAction('Windows 驱动准备',self.driver_help)
        m.addAction('开源许可',self.show_license);m.addSeparator();a=m.addAction('Windows 预览 · '+__version__);a.setEnabled(False)
        m.exec(self.help_button.mapToGlobal(self.help_button.rect().bottomRight()))

    def show_usage_settings(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('统计与诊断')
        dialog.setFixedWidth(440)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(24, 24, 24, 24)
        title(layout, '统计与诊断', '可随时修改')
        layout.addWidget(label('用于统计页面访问、活跃安装实例、写入成功和报错。每个安装生成随机标识，帮助去重。统计内容不包含序列号、邮箱、相机数据或日志。', 'muted'))
        option = CheckBox('分享使用统计')
        usage = self.state.get('usage')
        option.setChecked(bool(usage and usage.get('enabled')))
        option.setEnabled(usage is not None and not self.inflight and not self.state.get('busy'))
        layout.addWidget(option)
        automatic = CheckBox('自动上传脱敏故障报告')
        prior_automatic = self.state.get('automatic_failure_feedback')
        automatic.setChecked(prior_automatic is True)
        automatic.setEnabled(prior_automatic is not None and not self.inflight and not self.state.get('busy'))
        layout.addWidget(automatic)
        layout.addWidget(label('默认开启。失败时发送本次脱敏预检、写入计划、操作结果和最近的请求及回包状态。连接故障还记录 USB 模式与产品型号、驱动类别与系统错误编号。报告不含邮箱，保留 30 天。', 'muted'))
        delivery = self.state.get('feedback_delivery') or {}
        if delivery.get('message'):
            layout.addWidget(label(delivery['message'], 'muted'))
        actions = row(layout)
        actions.addStretch()
        button(actions, '保存', dialog.accept, 'primary')
        if dialog.exec():
            if option.isEnabled() and option.isChecked() != bool(usage.get('enabled')):
                self.command('set_usage', enabled=option.isChecked())
            if automatic.isEnabled() and automatic.isChecked() != prior_automatic:
                self.command('set_automatic_failure_feedback', enabled=automatic.isChecked())

    def demo_settings(self):
        m=QMenu(self);m.addSection('演示场景 · 不访问 USB')
        for item in self.state.get('scenarios',[]):
            a=m.addAction(item['name']);a.setCheckable(True);a.setChecked(self.state.get('scenario')==item['id'])
            a.triggered.connect(lambda _,ident=item['id']:self.command('reset',scenario=ident))
        m.addSeparator();connected=self.state.get('connected');m.addAction('模拟断开连接' if connected else '重新连接演示设备',lambda:self.command('disconnect' if connected else 'reconnect'))
        m.exec(self.demo_button.mapToGlobal(self.demo_button.rect().bottomLeft()))

    def dialog(self,name):
        d=QDialog(self);d.setWindowTitle(name);d.resize(780,620);d.setMinimumSize(680,500)
        outer=QVBoxLayout(d);outer.setContentsMargins(24,24,24,24);outer.setSpacing(18)
        return d,outer

    def show_license(self):
        d,l=self.dialog('开源许可');title(l,'开源许可','GPL-3.0-only · 无担保')
        text=QPlainTextEdit();text.setReadOnly(True);text.setPlainText(files('a6700_unlock').joinpath('data/legal/LICENSE.txt').read_text(encoding='utf-8'));text.setStyleSheet('background:white;border:1px solid #e6e9e8;border-radius:8px;padding:12px; font-size:11px;');l.addWidget(text)
        r=row(l);r.addStretch();button(r,'关闭',d.accept,'primary');d.exec()

    def review_notice(self):
        d,l=self.dialog('操作前须知');scroll=QScrollArea();scroll.setWidgetResizable(True);w=QWidget();content=QVBoxLayout(w);content.setSpacing(16)
        title(content,'操作前须知','查看须知不会改变当前连接或执行状态。')
        self.notice_sections(content,operation_notice().get('sections',[]),reviewing=True)
        scroll.setWidget(w);l.addWidget(scroll);r=row(l);r.addStretch();button(r,'返回当前操作',d.accept,'primary');d.exec()

    def render_loading(self,text):
        l=self.page('请稍候',text);l.addStretch();self.clear(self.footer_layout)

    def render_interrupted(self,text):
        self.transitioning=False;self.inflight=None;self.operation_request=None;self.operation_started=False;self.mode.setEnabled(True);self.state={};self.page_key=None;self.scroll.setEnabled(True)
        self.reset_audio_import_flow()
        self.audio_slots_busy = False
        self.audio_slots_request = None
        self.refresh_chrome('stopped');l=self.page('本地设备服务已停止','重新插拔 USB 不会重启已停止的本地服务。')
        _,card=panel(l);icon_text(card,'warning',text,'heading',AMBER)
        card.addWidget(label('下方按钮只重启本机服务和检查环境，不会自动连接相机或重放上次操作。','muted'))
        b=row(l);button(b,'重新启动本地服务',self.start,'primary');b.addStretch();l.addStretch();self.clear(self.footer_layout)

    def render(self):
        s=self.state;busy=bool(s.get('busy'));self.mode.setEnabled(not self.camera_operation_active())
        phase='progress' if busy else s.get('phase','notice');key=(phase,s.get('action'))
        if self.return_to_market_after_connect and phase == 'home' and s.get('connected') and s.get('compatible'):
            self.return_to_market_after_connect = False
            self.viewing_market = True
        old=self.page_key;position=self.scroll.verticalScrollBar().value() if old==key else 0
        feature_scroll = self.scroll.findChild(QScrollArea, 'featureListScroll')
        feature_position = feature_scroll.verticalScrollBar().value() if old == key and feature_scroll else 0
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff if phase == 'home' else Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setWidgetResizable(phase != 'home')
        if old!=key:
            self.disclosures.clear()
            if phase=='progress':self.progress=[];self.cancel_requested=False;self.operation_started_at=time.monotonic()
            if phase=='home':self.action='unlock'
            if phase in ('notice','preparation'):self.preparation_acknowledged=False
        self.page_key=key;self.refresh_chrome(phase)
        if hasattr(self,'update_dot'):
            self.update_dot.setVisible(bool(getattr(self,'update_available',False)))
        if getattr(self,'update_available',False):
            self._ensure_update_banner()
        elif hasattr(self,'_update_banner') and self._update_banner is not None:
            self._update_banner.hide()
        l=self.page('')
        if phase == 'home':
            l.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
            self.scroll.widget().setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        if phase in ('notice','preparation'):
            self.notice(l)
            self.preparation(l)
        elif phase=='home':self.workspace(l)
        elif phase=='progress':self.operation_progress(l)
        elif phase=='result':self.operation_result(l)
        if phase != 'home':
            l.addStretch()
        else:
            self.scroll.widget().resize(self.scroll.viewport().size())
            feature_scroll = self.scroll.findChild(QScrollArea, 'featureListScroll')
            QTimer.singleShot(0, lambda: feature_scroll.verticalScrollBar().setValue(feature_position))
        self.render_footer(phase)
        QTimer.singleShot(0,lambda:self.scroll.verticalScrollBar().setValue(position))

    def _ensure_update_banner(self):
        """Show a dismissable banner under the header when an adapter-set update arrives."""
        if not hasattr(self,'_update_banner') or self._update_banner is None:
            self._update_banner=QWidget();self._update_banner.setObjectName('updateBanner')
            self._update_banner.setStyleSheet('background:#ebf5ff;border-bottom:1px solid #d0e4f7;')
            layout=QHBoxLayout(self._update_banner);layout.setContentsMargins(28,6,28,6)
            layout.addWidget(label('已更新到最新版本','small'))
            layout.addStretch()
            button(self._update_banner,'知道了',self._dismiss_update_banner,'quiet')
            self.outer.insertWidget(self.outer.indexOf(self.step_frame),self._update_banner)
        self._update_banner.show()

    def _dismiss_update_banner(self):
        self.update_available=False
        if hasattr(self,'_update_banner') and self._update_banner is not None:
            self._update_banner.hide()

    def notice(self,l):
        s=self.state
        scope = next((entry['title'] for entry in s.get('notice', {}).get('sections', [])
                      if entry['id'] == 'scope'), '仅适配 A6700 · 固件 2.00')
        title(l, '准备并连接相机', scope)
        if not s.get('checked') or s.get('environment', {}).get('ready'):
            return
        _,box=panel(l,padding=13);r=row(box);ready=s.get('environment',{}).get('ready')
        r.addWidget(Symbol('check' if ready else 'warning',18,ACCENT if ready else AMBER))
        r.addWidget(label('本机组件已就绪' if ready else '本机组件检查未通过'));r.addStretch()
        button(r,'收起详情' if 'environment' in self.disclosures else '检查详情',lambda:self.toggle_details('environment'),'quiet')
        button(r,'重新检查',lambda:self.command('environment'),'link',s.get('checked',False))
        for item in s.get('environment',{}).get('checks',[]):
            if 'environment' in self.disclosures:box.addWidget(label(('✓ ' if item['ok'] else '○ ')+item['name']+' · '+str(item['detail']),'small'))
            if not item['ok']:box.addWidget(label(item['name']+'：'+item.get('remediation',''),'amber'))

    def notice_sections(self,l,sections,reviewing=False):
        scope=next((x for x in sections if x['id']=='scope'),None)
        if scope:
            _,card=panel(l,'tint',17);r=row(card,12);r.addWidget(Symbol('camera',24),0,Qt.AlignmentFlag.AlignTop);text=column(r,6,1)
            text.addWidget(label(scope['title'],'heading'));text.addWidget(label(scope['body'],'muted'))
        risks=row(l,14)
        for section in [x for x in sections if x['level']=='risk']:
            _,card=panel(risks,padding=16);icon_text(card,'warning' if section['id']=='device-risk' else 'sliders',section['title'],'heading',AMBER,17)
            card.addWidget(label(section['body'],'muted'))
            if section.get('source_url'):button(card,'Sony 服务政策 ↗',lambda url=section['source_url']:QDesktopServices.openUrl(QUrl(url)),'link')
        section=next((x for x in sections if x['id']=='disclaimer'),None)
        if section:
            _,card=panel(l,padding=16);icon_text(card,'document',section['title'],'heading',INK,17);card.addWidget(label(section['body'],'muted'))
            button(card,'查看开源许可',self.show_license,'link')
        validation=next((x for x in sections if x['id']=='validation'),None)
        if validation and reviewing:
            l.addWidget(label('当前验证范围','heading'));l.addWidget(label(validation['body'],'muted'))
        elif validation:
            disclosure(l,'当前验证范围',[validation['body'],'Windows 预览仍待本版实机连接与功能验收。'],'validation' in self.disclosures,lambda:self.toggle_details('validation'))

    def preparation(self,l):
        _,box=panel(l,padding=0,spacing=0)
        summaries={
            'ftp_stopped':'没有 FTP 菜单可直接跳过；如已有且开启，关闭传输后重启相机。',
            'camera_msc':'选择海量存储器（MSC），不要选择 MTP、电脑遥控或 USB 流式传输。',
            'power_awake':'关闭自动关机，确认电量充足或供电可靠。',
            'usb_connection':'使用可传数据的 USB 线，只连接一台相机；普通使用不接 Pico。'}
        for i,step in enumerate(self.state.get('steps',[])):
            if i:line(box)
            w=QWidget();r=QHBoxLayout(w);r.setContentsMargins(16,10,16,10);r.setSpacing(16);box.addWidget(w)
            n=label(str(i+1),'',False);n.setAlignment(Qt.AlignmentFlag.AlignCenter);n.setFixedSize(27,27);n.setStyleSheet('background:#edf3f1;color:#145e4f;border-radius:8px;font-weight:600;');r.addWidget(n,0,Qt.AlignmentFlag.AlignTop)
            text=column(r,7,1);text.addWidget(label(step['title'],'heading'));text.addWidget(label(summaries.get(step['id'],step['instruction']),'muted'))
            guides=step.get('menu_guides',[])
            if guides:text.addWidget(label(' → '.join(guides[0]['path'])+' → '+guides[0]['target'],'small'))
            preview=QFrame();preview.setFixedWidth(214);v=QVBoxLayout(preview);v.setContentsMargins(10,10,10,10);v.setSpacing(7);r.addWidget(preview,0,Qt.AlignmentFlag.AlignTop)
            if guides:
                g=guides[0];preview.setStyleSheet('QFrame {background:#1a2633;border-radius:10px;} QLabel {color:#aab4bf;}')
                v.addWidget(label('相机界面 · 右上角                         示意','small',False));pr=row(v,8);pr.addWidget(Symbol('camera' if i==0 else 'cable' if i==1 else 'battery',25,'#ffa13d'))
                pc=column(pr,2,1);pc.addWidget(label(g['title'],'small'));target=label(g['target']);target.setStyleSheet('color:#ffa13d;font-size:13px;font-weight:600;');pc.addWidget(target)
            else:
                preview.setObjectName('tint');v.addWidget(label('连接方式 · 关键项                          示意','small',False));pr=row(v,7);pr.addWidget(Symbol('document',24));pr.addWidget(label('────','accent',False));pr.addWidget(Symbol('camera',24));pr.addWidget(label('MSC','pill',False));v.addWidget(label('只连一台 · 不接 Pico','small'))
        if self.physical:
            l.addWidget(label('首次连接可能请求管理员授权并自动准备驱动。MSC 提示消失后，请保持 USB 连接。','muted'))
            button(l,'驱动说明与恢复普通 SD 访问',self.driver_help,'link')

    def set_action(self, action):
        if self.action == action:
            self.render()
            return
        self.action = action
        self.command('select', mode='none', selection_action=action)

    def feature_selection_visual(self, feature):
        visuals = feature.get('selection_visuals')
        if isinstance(visuals, dict) and self.action in visuals:
            return visuals[self.action]
        if not feature.get('available', True):
            return 'unavailable'
        if self.feature_selectable(feature):
            return 'selectable'
        if self.action == 'unlock' and feature.get('state') == 'enabled':
            return 'satisfied_enabled'
        return 'satisfied_disabled'

    def feature_selectable(self, feature):
        if 'selectable_actions' in feature:
            return self.action in feature['selectable_actions']
        return bool(feature.get('available', True) and (
            feature['state'] != 'enabled' or feature.get('update_available')
            if self.action == 'unlock' else feature['state'] != 'disabled'))

    def dependency_issue(self,features,affected,migration=None):
        selected={f['id'] for f in features if f.get('selected')};by_id={f['id']:f for f in features}
        planned=set((migration or {}).get('install_features') or ())
        if self.action=='unlock':
            for f in affected:
                for ident in f.get('requires',[]):
                    if by_id.get(ident,{}).get('state')!='enabled' and ident not in selected and ident not in planned:
                        fn = FEATURES.get(f['id'], (f['name'],))[0]
                        dn = FEATURES.get(ident, (by_id.get(ident, {}).get('name', ident),))[0]
                        return f'{fn}需要{dn}，请同时选中。'
        else:
            removed={f['id'] for f in affected}
            for f in features:
                if f.get('state')!='disabled' and f['id'] not in selected and removed.intersection(f.get('requires',[])):
                    fn = FEATURES.get(f['id'], (f['name'],))[0]
                    return f'{fn}依赖此功能，请同时选中关闭。'
        return None

    def _add_feature_trailing(self, layout, state_text, state_color, action_buttons=()):
        for btn in action_buttons:
            layout.addWidget(btn)
        st = label(state_text, 'small', False)
        st.setObjectName('featureStatusLabel')
        st.setMinimumWidth(48)
        st.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        st.setStyleSheet(f'font-size:10px;font-weight:600;color:{state_color};')
        layout.addWidget(st)

    def _custom_sound_recover_button(self, enabled):
        btn = QPushButton('无损恢复（保留音频）')
        btn.setObjectName('recoverCustomSoundButton')
        btn.setProperty('role', 'compactSecondary')
        btn.setStyleSheet(f'background:#eef6f3;border:1px solid {ACCENT};color:{ACCENT};border-radius:6px;padding:4px 10px;font-size:11px;font-weight:600;')
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setEnabled(enabled)
        btn.setToolTip('清除开机保护锁标记并按需升级常驻，完整保留全部 10 槽音频')
        btn.clicked.connect(lambda: self.command('recover_custom_sound'))
        return btn

    def _custom_sound_fallback_row(self, listbox):
        custom = (self.state.get('custom_sound') or {})
        state = custom.get('state', 'disabled')
        state_lbl = {'enabled': '已解锁', 'partial': '部分改动', 'error': '校验失败'}.get(state, '未安装')
        reason = custom.get('reason') or '十槽自定义快门声功能与「电子快门声音」独立；可在快门声市场查看状态或导入音频。'
        w = QWidget(); r = QHBoxLayout(w); r.setContentsMargins(16, 12, 16, 12); r.setSpacing(12)
        check = CheckBox(selection_visual='satisfied_enabled' if state == 'enabled' else 'unavailable'); check.setEnabled(False)
        check.setAccessibleName('自定义快门声（当前仅支持检查状态与市场导入）'); r.addWidget(check)
        r.addWidget(Symbol('waveform', 34, ACCENT if state == 'enabled' else '#9cafa7', True))
        text = column(r, 5, 1)
        head_row = row(text, 6)
        heading = label(custom.get('name', '自定义快门声')); heading.setStyleSheet('font-size:13px;font-weight:600;'); head_row.addWidget(heading)
        badge = label('仅检查状态', 'small', False)
        badge.setStyleSheet('font-size:9px;color:#6e787a;background:#eef1f0;border-radius:4px;padding:1px 5px;')
        head_row.addWidget(badge); head_row.addStretch()
        text.addWidget(label(reason, 'small'))
        req_lbl = label('需要：电子快门声音', 'small'); req_lbl.setStyleSheet(f'font-size:10px;color:{AMBER};'); text.addWidget(req_lbl)
        mkt_btn = QPushButton('去快门声市场'); mkt_btn.setObjectName('compactSecondary')
        mkt_btn.setProperty('testId', 'openAudioMarketButton')
        mkt_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        mkt_btn.setIcon(symbol_icon('waveform', 13, ACCENT, 4)); mkt_btn.setIconSize(QSize(17, 13))
        mkt_btn.setEnabled(not self.inflight and not self.state.get('busy'))
        mkt_btn.clicked.connect(self.open_market)
        trailing = []
        if self.physical and state == 'error' and custom.get('installable') and custom.get('recoverable') is True:
            trailing.append(self._custom_sound_recover_button(not self.inflight and not self.state.get('busy')))
        trailing.append(mkt_btn)
        color = ACCENT if state == 'enabled' else (AMBER if state in ('partial', 'error') else MUTED)
        self._add_feature_trailing(r, state_lbl, color, trailing)
        listbox.addWidget(w)

    def workspace(self,l):
        s=self.state;features=s.get('features',[]);available=[f for f in features if f.get('available',True)]
        eligible = [f for f in available if self.feature_selectable(f)]
        selected = [f for f in eligible if f.get('selected')]
        affected=[f for f in selected if f['state']!=('enabled' if self.action=='unlock' else 'disabled') or (self.action=='unlock' and f.get('update_available'))]
        migration=s.get('reinstallation') if self.action=='unlock' else None
        if migration:
            affected=[f for f in available if f['id'] in migration['install_features']]
        has_updates=self.action=='unlock' and any(f.get('update_available') for f in affected)
        r=row(l);r.addWidget(label('功能管理','title'));r.addStretch();r.addWidget(pill(('A6700' if self.physical else '演示设备')+' · 检查通过'))
        l.addWidget(label(f"已解锁 {sum(f['state']=='enabled' for f in available)} / {len(available)} 项",'muted'))
        columns = row(l, 18)
        l.setStretch(l.count() - 1, 1)
        left, listbox = panel(None, padding=0, spacing=0)
        left.setObjectName('featureList')
        left.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        columns.addWidget(left, 1)
        toolbar=QWidget();t=QHBoxLayout(toolbar);t.setContentsMargins(14,13,14,13);t.setSpacing(14);t.addWidget(label('选择功能'));t.addStretch()
        all_selected = bool(eligible) and len(selected) == len(eligible)
        button(t, '清空选择' if all_selected else '全选可解锁／更新' if self.action == 'unlock' else '全选可关闭',
               lambda: self.command('select', mode='none' if all_selected else 'all', selection_action=self.action),
               'link', bool(eligible))
        listbox.addWidget(toolbar)
        line(listbox)
        feature_scroll = QScrollArea()
        feature_scroll.setObjectName('featureListScroll')
        feature_scroll.setWidgetResizable(True)
        feature_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        listbox.addWidget(feature_scroll, 1)
        rows = QWidget()
        listbox = QVBoxLayout(rows)
        listbox.setContentsMargins(0, 0, 0, 0)
        listbox.setSpacing(0)
        listbox.setAlignment(Qt.AlignmentFlag.AlignTop)
        feature_scroll.setWidget(rows)
        has_custom_feature = any(item.get('id') == 'custom_shutter_sound' for item in features)
        custom_status = s.get('custom_sound') or {}
        by_id = {item['id']: item for item in features}
        for i,f in enumerate(features):
            if i:line(listbox)
            visual = self.feature_selection_visual(f)
            selectable = visual == 'selectable'
            is_checked = selectable and f.get('selected', False)
            check = CheckBox(selection_visual=visual)
            check.setChecked(is_checked)
            check.setEnabled(selectable)
            check.setAccessibleName('选择功能：'+f['name'])
            check.toggled.connect(lambda v,ident=f['id']:self.command('select_feature',id=ident,value=v,selection_action=self.action))
            w = FeatureRowFrame(selectable=selectable, selected=is_checked, checkbox=check)
            r = QHBoxLayout(w); r.setContentsMargins(16, 12, 16, 12); r.setSpacing(12)
            r.addWidget(check)
            name,explanation,icon=FEATURES.get(f['id'],(f['name'],'按当前适配管理此功能','layers'))
            icon_color = ACCENT if visual != 'unavailable' else '#9cafa7'
            r.addWidget(Symbol(icon,34,icon_color,True));text=column(r,5,1)
            heading=label(name)
            title_color = '' if selectable else ('color:#9da7a1;' if visual == 'unavailable' else 'color:#52615e;')
            heading.setStyleSheet('font-size:13px;font-weight:600;'+title_color);text.addWidget(heading)
            text.addWidget(label(explanation if f.get('available',True) else f.get('unavailable_reason',explanation),'small'))
            reqs = f.get('requires') or []
            if reqs:
                req_names = '、'.join(FEATURES.get(rid, (by_id.get(rid, {}).get('name', rid),))[0] for rid in reqs)
                req_lbl = label('需要：' + req_names, 'small')
                req_lbl.setStyleSheet(f'font-size:10px;color:{AMBER};')
                text.addWidget(req_lbl)
            display_state = f['state']
            if f['id'] == 'custom_shutter_sound' and custom_status.get('state') == 'error':
                display_state = 'error'
                reason = custom_status.get('reason')
                if reason:
                    detail = label(reason, 'small')
                    detail.setObjectName('customSoundFailureDetail')
                    detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                    text.addWidget(detail)
            if f.get('observed_carrier_revision'):
                text.addWidget(label(f"{f.get('carrier_revision_label', '机身载体')} · 修订 {f['observed_carrier_revision']}", 'small'))
            if f.get('inspection_note'):
                text.addWidget(label(f['inspection_note'], 'small'))
            state_text='暂未开放' if not f.get('available',True) else {'enabled':'已解锁','disabled':'未解锁','partial':'部分解锁','unknown':'待核实','error':'校验失败'}.get(display_state,'待确认')
            if f.get('available',True) and f.get('update_available'):state_text+=' · 可更新'
            action_buttons = []
            if self.action == 'unlock' and f.get('update_available'):
                direct_command = {'ftp': 'update_ftp', 'exposure': 'update_exposure'}.get(f['id'])
                update = QPushButton('更新 ' + f['name'])
                update.setObjectName({'ftp': 'ftpUpdateButton', 'exposure': 'exposureUpdateButton'}.get(f['id'], 'fl23UpdateButton'))
                update.setProperty('role', 'compactSecondary')
                update.setStyleSheet('background:#f0f2f1;border:1px solid #dde3e0;border-radius:6px;padding:4px 10px;font-size:11px;font-weight:500;')
                update.setCursor(Qt.CursorShape.PointingHandCursor)
                update.setEnabled(not self.camera_operation_active())
                update.setToolTip('仅更新 FTP' if f['id'] == 'ftp' else '仅更新灵活曝光自定义键能力，保留现有按键设置' if f['id'] == 'exposure' else '原位无损升级至 2 秒变长快门声（修订 13），完整保留现有 1～10 号音频槽' if f.get('in_place_update') else '确认关闭并重装相关组合，先核对弹窗中的影响范围')
                update.clicked.connect(lambda _=False, command=direct_command, fid=f['id']: self.command(command) if command else self.confirm_write('unlock', fl23_update=True, feature_id=fid))
                action_buttons.append(update)
            if f['id'] == 'custom_shutter_sound':
                if self.physical and display_state == 'error' and custom_status.get('installable') and custom_status.get('recoverable') is True:
                    action_buttons.append(self._custom_sound_recover_button(not self.inflight and not s.get('busy')))
                mkt = QPushButton('去快门声市场')
                mkt.setObjectName('openAudioMarketButton')
                mkt.setStyleSheet('background:#f0f2f1;border:1px solid #dde3e0;border-radius:6px;padding:4px 10px;font-size:11px;font-weight:500;')
                mkt.setCursor(Qt.CursorShape.PointingHandCursor)
                mkt.setIcon(symbol_icon('waveform', 13, ACCENT, 4)); mkt.setIconSize(QSize(17, 13))
                mkt.setEnabled(not self.inflight and not s.get('busy'))
                mkt.setToolTip('前往快门声市场查看状态、读取相机槽位或导入音频')
                mkt.clicked.connect(self.open_market)
                action_buttons.append(mkt)
            state_color = ACCENT if f.get('available',True) and display_state=='enabled' else AMBER if display_state=='error' else MUTED
            self._add_feature_trailing(r, state_text, state_color, action_buttons)
            listbox.addWidget(w)
            if f['id'] == 'sound' and not has_custom_feature:
                line(listbox)
                self._custom_sound_fallback_row(listbox)
        right,box=panel(None);right.setFixedWidth(286);right.setObjectName('actionPanel');columns.addWidget(right,0,Qt.AlignmentFlag.AlignTop)
        box.addWidget(label('选择操作', 'heading'))
        modes = row(box, 8)
        for value, text in (('unlock', '解锁／更新'), ('close', '关闭功能')):
            choice = QPushButton(text)
            choice.setCheckable(True)
            choice.setAutoExclusive(True)
            choice.setChecked(self.action == value)
            choice.setMinimumHeight(64)
            choice.setAccessibleName(text)
            choice.setCursor(Qt.CursorShape.PointingHandCursor)
            choice.setStyleSheet('QPushButton {background:white;border:1px solid #dde3e0;border-radius:8px;font-size:12px;font-weight:600;} QPushButton:checked {background:#edf5f1;border:2px solid '+ACCENT+';color:'+ACCENT+';}')
            choice.clicked.connect(lambda _, action=value: self.set_action(action))
            modes.addWidget(choice, 1)
        box.addWidget(label('选择未解锁或有更新的功能' if self.action == 'unlock' else '选择已启用的功能进行关闭', 'small'))
        count=label(('将重装 ' if migration else '将解锁或更新 ' if has_updates else '将解锁 ' if self.action=='unlock' else '将关闭 ')+str(len(affected))+' 项');count.setStyleSheet('font-size:21px;font-weight:700;');box.addWidget(count)
        if migration:
            box.addWidget(label('包含需要一同重装的已安装功能', 'small'))
        selection_text = '、'.join(FEATURES.get(f['id'], (f['name'],))[0] + ('（更新）' if self.action == 'unlock' and f.get('update_available') else '') for f in affected)
        if not selection_text:
            selection_text = ('当前功能均已是最新版' if self.action == 'unlock' else '当前没有可关闭的功能') if not eligible else '请在左侧勾选功能'
        box.addWidget(label(selection_text, 'muted'))
        issue=self.dependency_issue(features,affected,migration)
        if issue:box.addWidget(label(issue,'amber'))
        reinstall_error = s.get('reinstallation_error') if self.action == 'unlock' else None
        if reinstall_error:
            err_lbl = label(reinstall_error, 'amber')
            err_lbl.setObjectName('reinstallationErrorLabel')
            box.addWidget(err_lbl)
        if self.action=='unlock':
            from a6700_unlock.desktop.aftercare import CUSTOM_SOUND_STARTUP_NOTICE
            custom_row=next((f for f in features if f['id']=='custom_shutter_sound'),None)
            custom_active=(custom_status.get('state') in ('enabled','error')
                           or (custom_row is not None and custom_row.get('state') in ('enabled','error')))
            notices=[]
            if any(f['id']=='custom_shutter_sound' for f in selected) or (
                    custom_active and any(f.get('unlock_notice') for f in selected)):
                notices.append((custom_row or {}).get('unlock_notice') or CUSTOM_SOUND_STARTUP_NOTICE)
            else:
                for feature in selected:
                    text=feature.get('unlock_notice')
                    if text and text not in notices:notices.append(text)
            for text in notices:
                notice=label(text,'amber');notice.setObjectName('fl23StartupNotice');box.addWidget(notice)
        if self.action=='close':box.addWidget(label('一次完成：先恢复相关机身默认设置，再关闭固件功能并独立回读。','muted'))
        execute=button(box,('' if self.physical else '演示：')+('重装 ' if migration else '解锁或更新 ' if has_updates else '解锁 ' if self.action=='unlock' else '恢复设置并关闭 ')+str(len(affected))+' 项',lambda:self.confirm_write(self.action),'primary' if self.action=='unlock' else 'destructive',bool(affected) and not issue and not reinstall_error and s.get('compatible',False))
        execute.setAccessibleName('解锁所选功能' if self.action=='unlock' else '关闭所选功能')
        box.addWidget(label((('确认后先关闭上述组合，再安装最新版。'+('自定义声音槽将清空。' if migration.get('clears_audio') else '')) if migration else '只修改所选功能，每次执行前会重新检查。') if self.physical else '演示不会连接或修改真实相机。','small'))

    def request_cancel(self):
        self.cancel_requested=True;self.command('cancel');self.render()

    def operation_progress(self,l):
        action=self.state.get('action');titles={'inspect':'正在连接并检查','close':'正在恢复设置并关闭','unlock':'正在解锁或更新所选功能','update_exposure':'正在更新灵活曝光'}
        title(l,titles.get(action,'正在处理'),'MSC 提示可能在维护模式下消失，请保持相机开机与 USB 连接，等待应用确认结果。' if self.physical else '正在运行演示流程，不会访问真实相机。')
        _,box=panel(l);r=row(box,18);self.spinner=ActivityIndicator();r.addWidget(self.spinner)
        text=column(r,8,1);self.progress_label=label('正在请求结束，请稍候…' if self.cancel_requested else self.progress[-1] if self.progress else '正在准备连接相机…' if self.physical else '正在准备演示数据…','heading');text.addWidget(self.progress_label)
        self.elapsed_label=label('','muted');text.addWidget(self.elapsed_label);self.update_elapsed()
        line(box);button(box,('⌄  ' if 'progress' in self.disclosures else '›  ')+'查看处理过程',lambda:self.toggle_details('progress'),'quiet')
        if 'progress' in self.disclosures:
            self.progress_log_label=label('\n'.join(self.progress) or '正在等待服务响应…','muted');box.addWidget(self.progress_log_label)
        r=row(l,14);button(r,'正在等待结果…' if self.cancel_requested else '请求取消',self.request_cancel,'secondary',not self.cancel_requested);r.addWidget(label('取消不会强制中断已发送的写入，请等待核验结果。','muted',False));r.addStretch()

    def update_elapsed(self):
        if getattr(self,'elapsed_label',None) is not None:
            elapsed=max(0,int(time.monotonic()-(self.operation_started_at or time.monotonic())))
            self.elapsed_label.setText(f'已用 {elapsed} 秒 · '+('请勿拔线或关机' if self.physical else '演示步骤会短暂停留'))

    def close_preparation_panel(self,l,preparation):
        if not preparation:return
        _,box=panel(l);box.setObjectName('closePreparationPanel')
        box.addWidget(label('关闭前机身状态' if self.physical else '模拟关闭前机身状态','heading'))
        completed=set(preparation.get('completed',[]))
        for check in preparation.get('checks',[]):
            if check['id'] in completed:status='已恢复为“'+check.get('target_label','')+'”并回读'
            elif check.get('status')=='safe':status='已确认，无需调整'
            else:status='尚未确认可安全关闭'
            box.addWidget(label(check.get('name',check['id'])+'：'+status))
            if check.get('reason'):box.addWidget(label(check['reason'],'muted'))
        if preparation.get('settings_write_attempted') and preparation.get('status')!='ready':
            box.addWidget(label('已发生设置调整或尝试，请核对完成范围；不会自动重新开启已停用的功能。','amber'))

    def operation_result(self,l):
        s=self.state;r=s.get('result') or {};after=r.get('aftercare')
        if r.get('success') and after:self.success(l,r,after)
        else:
            uncertain=r.get('status') in ('uncertain','verification-failed','recovery-required','close-preparation-uncertain')
            title(l,r.get('title','操作未完成'),'先核实当前状态，再决定下一步。' if uncertain else '处理下面的问题后，可以重新连接并检查。')
            self.close_preparation_panel(l,r.get('close_preparation'))
            _,box=panel(l);head=row(box,16);head.addWidget(Symbol('warning',31,AMBER),0,Qt.AlignmentFlag.AlignTop);t=column(head,10,1);t.addWidget(label(r.get('detail','当前状态无法确认，请重新检查。'),'heading'))
            if r.get('status')=='connection-busy':
                t.addWidget(label((r.get('takeover') or {}).get('detail','请在占用相机的原工具中结束任务，再重新连接。'),'amber'))
            if r.get('error') and r.get('error')!=r.get('detail'):
                t.addWidget(label(r['error'],'amber'))
            t.addWidget(label('保留本次记录，不要盲目重复写入。' if uncertain else '确认相机模式、驱动、供电与连接后，再主动重新检查。','muted'))
            if not self.physical:t.addWidget(label('这是演示场景，真实相机没有被访问或修改。','accent'))
            line(box);disclosure(box,'查看诊断详情',[r.get('error',''),'状态：'+r.get('status','error')]+self.progress,'diagnostic' in self.disclosures,lambda:self.toggle_details('diagnostic'))
            b=row(l);button(b,'重新准备并检查',lambda:self.command('restart_preparation'),'primary')
            if self.physical and r.get('status') not in ('cancelled','connection-released'):
                button(b,'上传本次异常日志',self.show_failure_feedback,'quiet')
            b.addStretch()
            delivery = s.get('feedback_delivery') or {}
            if self.physical and delivery.get('status') != 'idle' and delivery.get('message'):
                l.addWidget(label(delivery['message'], 'muted'))

    def success(self,l,r,after):
        action=self.state.get('action')
        text='已经是目标状态' if r.get('status')=='no-op' else ('固件已关闭，设置已恢复' if r.get('status')=='settings-prepared' else '无损恢复完成' if action=='recover_custom_sound' else '灵活曝光更新完成' if action=='update_exposure' else '关闭完成' if action=='close' else '解锁或更新完成')
        if not self.physical and r.get('status')!='no-op':text='模拟'+text
        head=row(l,13);head.addWidget(Symbol('success',30),0,Qt.AlignmentFlag.AlignTop);titles=column(head,7,1)
        subtitle=('所选功能已符合目标，未重复写入。请在相机上确认实际表现。' if r.get('status')=='no-op' else '已无损清除开机保护锁标记（原有 10 槽音频完整保留），并通过独立回读。请完全断电重启，待「电子快门声」显示槽位后检查。' if action=='recover_custom_sound' else '写入与独立回读通过，实际功能还需在相机上确认。') if self.physical else '合成数据演示已完成；真实相机没有被访问或修改。'
        if r.get('reinstalled'):
            subtitle = ('旧版已关闭，本版安装及回读通过。声音槽已清空，请重启后重新导入音频。'
                        if r.get('audio_cleared') else '旧版已关闭，本版安装及回读通过。请重启后检查功能。')
        title(titles,text,subtitle);head.addWidget(pill('待机身验收' if self.physical else '仅演示结果'),0,Qt.AlignmentFlag.AlignTop)
        self.close_preparation_panel(l,r.get('close_preparation'))
        if self.state.get('action')=='close':
            _,status_box=panel(l);status_box.setObjectName('closeResultPanel')
            status_box.addWidget(label('机身设置：已恢复目标状态并独立回读'))
            status_box.addWidget(label('固件功能：本次已关闭并独立回读' if r.get('status')=='completed' else '固件功能：此前已关闭，本次未重复写入'))
            status_box.addWidget(label('菜单不会在设置恢复后立即消失；必须完成下方完全断电重启。','amber'))
        if r.get('cleanup_warning'):
            _,warning=panel(l,'warning',14);icon_text(warning,'warning','USB 服务退出未确认。请按下方断电步骤重启，再重新连接。','body',AMBER)
        _,box=panel(l);h=row(box);h.addWidget(Symbol('power',20));h.addWidget(label('接下来：断电重启相机','heading'));h.addStretch();h.addWidget(label('关机 ≠ 完全断电','muted',False))
        box.addWidget(label('请完整执行以下步骤，再检查菜单是否生效。' if self.physical else '以下为流程示意，无需操作真实相机。','muted'));box.addSpacing(6)
        steps=row(box,12)
        for i,step in enumerate(after.get('steps',[])):
            w=QWidget();v=QVBoxLayout(w);v.setContentsMargins(0,0,0,0);v.setSpacing(9)
            number=label(str(i+1),'',False);number.setAlignment(Qt.AlignmentFlag.AlignCenter);number.setFixedSize(23,23);number.setStyleSheet('background:#edf3f1;color:#145e4f;border-radius:11px;font-size:11px;font-weight:700;');v.addWidget(number)
            heading=label(step['title']);heading.setStyleSheet(f'font-size:{18 if step["id"]=="wait" else 15}px;font-weight:600;color:{ACCENT if step["id"]=="wait" else INK};');v.addWidget(heading)
            v.addWidget(label(step['detail'],'muted'));v.addStretch();steps.addWidget(w,1)
        if after.get('startup_notice'):
            _,notice_box=panel(box,'warning',14)
            notice=label(after['startup_notice'],'amber');notice.setObjectName('fl23StartupNotice');notice_box.addWidget(notice)
        h=row(l);h.addWidget(label('开机后，检查本次功能','heading'));h.addStretch();h.addWidget(label(str(len(after.get('features',[])))+' 项 · 仅列出本次选择','muted',False))
        grid=QGridLayout();grid.setHorizontalSpacing(14);grid.setVerticalSpacing(14);grid.setColumnStretch(0,1);grid.setColumnStretch(1,1);l.addLayout(grid)
        for i,f in enumerate(after.get('features',[])):
            frame,card=panel(None);head=row(card);head.addWidget(label(f['name'],'heading'));head.addStretch();outcome=label(f['outcome'],'small');outcome.setStyleSheet('font-size:10px;color:#145e4f;');head.addWidget(outcome)
            path=label(f['path']);path.setStyleSheet('color:#145e4f;font-size:12px;font-weight:600;');card.addWidget(path)
            card.addWidget(label('成功标准','small'));card.addWidget(label(f['expected']));card.addWidget(label(f.get('note',''),'muted'));card.addStretch();grid.addWidget(frame,i//2,i%2)
        disclosure(l,'查看本次处理详情',[r.get('detail','')]+self.progress,'result' in self.disclosures,lambda:self.toggle_details('result'))

    def render_footer(self,phase):
        self.clear(self.footer_layout);line(self.footer_layout);frame=QFrame();frame.setObjectName('footer');h=QHBoxLayout(frame);h.setContentsMargins(28,16 if phase in ('notice','preparation','result') else 12,28,16 if phase in ('notice','preparation','result') else 12);h.setSpacing(16);self.footer_layout.addWidget(frame)
        s=self.state;success=phase=='result' and (s.get('result') or {}).get('success') and (s.get('result') or {}).get('aftercare')
        if phase in ('notice','preparation'):
            notice = column(h, 4, 1)
            notice.addWidget(label('非官方工具。修改固件有变砖风险，可能影响保修。','muted'))
            notice_links = row(notice)
            button(notice_links,'查看完整须知',self.review_notice,'link')
            if self.physical and s.get('usage') is not None:
                usage_text = '使用统计已开启 · 设置' if s['usage']['enabled'] else '使用统计已关闭 · 设置'
                button(notice_links, usage_text, self.show_usage_settings, 'link')
            if not s.get('checked'):
                notice_links.addWidget(label('正在检查本机组件…','muted'))
            notice_links.addStretch()
            ack=CheckBox('我已阅读风险说明，并完成相机准备')
            ack.setObjectName('preparationAcknowledgement');ack.setChecked(self.preparation_acknowledged);h.addWidget(ack)
            ready=s.get('checked',False) and s.get('environment',{}).get('ready',False) and not self.inflight
            connect=button(h,'连接并自动准备驱动' if self.physical else '检查演示设备',lambda:self.command('prepare_and_inspect',acknowledged=True,prepared=True),'primary',ready and self.preparation_acknowledged)
            connect.setObjectName("preparationConnect")
            def acknowledge(value):
                self.preparation_acknowledged=value
                connect.setEnabled(ready and value)
            ack.toggled.connect(acknowledge)
        elif success:
            t=column(h,4,1);t.addWidget(label('还想管理其他功能？'));t.addWidget(label('完成机身检查后，重新连接 MSC；应用会重新检查当前状态。' if self.physical else '返回准备页，重新检查演示设备后可继续体验。','muted'))
            button(h,'继续操作，重新连接',lambda:self.command('restart_preparation'),'primary')
        else:
            h.addWidget(Symbol('cable' if self.physical else 'info',13,MUTED));h.addWidget(label(('相机检查已通过 · MSC 提示消失不等于断线，请保持 USB 连接' if s.get('compatible') else '请保持相机开机和 USB 连接，等待应用确认结果') if self.physical else '合成数据演示 · 所有操作均不访问相机','small',False));h.addStretch()
            if phase=='home' and self.physical and s.get('connected'):
                button(h,'断开相机',lambda:self.command('disconnect_camera'),'compactSecondary',not self.inflight and not s.get('busy'))
            if phase=='home':button(h,'重新连接',lambda:self.command('restart_preparation'),'link')
