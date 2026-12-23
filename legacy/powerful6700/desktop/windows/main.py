"""Windows transport shell; Mac-aligned views live in views.py/design.py."""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
if not getattr(sys,'frozen',False):
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'src'))
from PySide6.QtCore import QSettings, QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QCloseEvent, QDesktopServices, QFont
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QMainWindow, QMessageBox, QVBoxLayout
from a6700_unlock.shutter_sound_market import ShutterSoundMarketClient, ShutterSoundMarketError
from audio_market import AudioMarketSession
from client import ServiceClient
from design import STYLE, ACCENT, FEATURES, Symbol, label
from feedback import FeedbackDialog, FailureFeedbackDialog
from dialogs import OperationConfirmation
from views import Views

DRIVER_HELP = '''首次连接时，应用会通过一次管理员授权启动专用驱动助手：

1. 自动检查并准备 MSC（0E76）的 WinUSB。
2. 相机进入维护服务（0336）后，由同一助手完成绑定。
3. 两种身份共用 Windows 自带 WinUSB；以后启动无需重复安装。
4. 主应用和固件操作不会提权，也不会自动安装其他设备的驱动。

更换为 WinUSB 后，资源管理器可能无法直接访问相机 SD 卡。
需要恢复普通文件传输时，在设备管理器找到实际替换的相机设备，
卸载该设备驱动并重新连接，使 Windows 恢复 USBSTOR；不要删除其他设备。

自动准备失败时，可使用 Zadig 仅为同一相机手动安装 WinUSB：
https://zadig.akeo.ie/
不要关闭驱动签名或 Windows 安全保护。'''


class _MarketTask(QThread):
    done = Signal(object, str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self):
        try:
            res = self._fn()
            self.done.emit(res, '')
        except (ShutterSoundMarketError, OSError, ValueError) as exc:
            self.done.emit(None, str(exc))
        except Exception:
            self.done.emit(None, '社区快门声服务请求失败。')


class Window(Views,QMainWindow):
    def __init__(self,demo=False, *, enable_usage_session=True, audio_library=None, audio_favorites=None,
                 market_client=None, enable_community_market=True):
        super().__init__()
        self.setWindowTitle('Powerful6700')
        self.resize(1060,770);self.setMinimumSize(980,720)
        self.client=ServiceClient(self)
        self.client.event.connect(self.on_event);self.client.exited.connect(self.on_exit)
        self.state={};self.pending_mode=None;self.closing=False;self.update_status=None;self.update_available=False;self._auto_update_check=False
        self._catalog_update_inflight = False
        self._pending_audio_catalog = False
        self.transitioning=False;self.inflight=None;self.operation_request=None;self.operation_started=False;self.page_key=None
        self.update_preferences = QSettings('Powerful6700', 'ApplicationUpdates')
        self.checked_app_at_startup = False
        self.enable_usage_session = enable_usage_session
        self.enable_community_market = enable_community_market
        self._market_client = market_client
        self._market_threads: list[_MarketTask] = []
        self._community_loaded = False
        self.app_update_request = None
        self.manual_app_update = False
        self.app_release = None
        self.app_update_archive = None
        self.app_download_progress = None
        self.feedback_dialog=None;self.failure_dialog=None;self.preparation_acknowledged=False
        self.feedback_toast = None
        self.feedback_toast_timer = QTimer(self)
        self.feedback_toast_timer.setSingleShot(True)
        self.feedback_toast_timer.timeout.connect(self.dismiss_feedback_toast)
        self.audio_market = AudioMarketSession(library=audio_library, favorites_store=audio_favorites, parent=self)
        self.audio_slots = None
        self.audio_slots_busy = False
        self.audio_slots_request = None
        self.audio_slots_loaded_op = None
        self.audio_import_flow_active = False
        self.audio_import_request = None
        self.audio_import_flow_slot = None
        self.audio_import_flow_message = ''
        self.audio_plan = None
        self.audio_confirmation = None
        self.audio_execute = None
        self.audio_error_text = ''
        self._pending_preview_request = None
        self.build_shell(demo)
        QTimer.singleShot(0,self.start)

    @property
    def physical(self):
        return self.mode.currentIndex() == 0

    def start(self):
        try:
            self.transitioning = False; self.inflight = None; self.operation_request = None; self.state = {}; self.page_key = None
            self.operation_started = False; self.preparation_acknowledged=False; self.scroll.setEnabled(True)
            self._catalog_update_inflight = False; self._pending_audio_catalog = False
            self.reset_audio_import_flow()
            self.audio_slots = None
            self.audio_slots_busy = False
            self.audio_slots_request = None
            self.audio_slots_loaded_op = None
            self.client.start(self.physical)
            self.app_update_request = None
            self.app_download_progress = None
            if self.app_update_archive is None:
                self.app_release = None
                self.dismiss_app_update()
            self.command('environment')
            if self.physical:
                if self.enable_usage_session:
                    self.client.send('start_usage')
                if not self.checked_app_at_startup and self.update_preferences.value('checkAtStartup', True, type=bool):
                    self.checked_app_at_startup = True
                    self.check_app_update(automatic=True)
                self.refresh_audio_catalog()
                self._auto_update_check=True
                self._catalog_update_inflight = True
                self.client.send('check_updates')
            else:
                self.audio_market.loading_catalog = False
        except Exception:
            self.render_interrupted('本机服务未能启动。请保留完整目录，重新解压应用。')

    def camera_operation_active(self):
        return bool(self.inflight or self.state.get('busy') or self.audio_import_flow_active or self.audio_slots_busy)

    def _current_phase(self):
        return 'progress' if self.state.get('busy') else self.state.get('phase', 'notice')

    def _is_camera_connected(self):
        return self._current_phase() == 'home' and bool(self.state.get('compatible')) and bool(self.state.get('connected'))

    def _feature_state(self, feature_id):
        for item in self.state.get('features', []):
            if item.get('id') == feature_id:
                return item.get('state', 'unknown')
        return 'unknown'

    def _custom_sound_state(self):
        cs = self.state.get('custom_sound')
        runtime_state = cs.get('state', 'unknown') if isinstance(cs, dict) else 'unknown'
        if runtime_state == 'error':
            return runtime_state
        for item in self.state.get('features', []):
            if item.get('id') == 'custom_shutter_sound':
                return item.get('state', 'unknown')
        return runtime_state

    def _custom_sound_recoverable(self):
        cs = self.state.get('custom_sound') or {}
        return (
            self.physical
            and self._custom_sound_state() == 'error'
            and bool(cs.get('installable'))
            and cs.get('recoverable') is True
        )

    def _can_install_audio(self):
        return (
            self._is_camera_connected()
            and self._feature_state('sound') == 'enabled'
            and self._custom_sound_state() == 'enabled'
            and self.state.get('camera_disconnect') is None
        )

    def _install_disabled_reason(self):
        if self.state.get('camera_disconnect') is not None:
            return '相机已断开维护模式，请重新连接后再安装声音。'
        if not self._is_camera_connected():
            return '请先连接并检查相机，再将声音安装到槽位'
        if self._feature_state('sound') != 'enabled':
            return '请先在「功能管理」解锁电子快门声音'
        custom_state = self._custom_sound_state()
        if custom_state == 'error':
            return '自定义快门声加载校验失败，请查看快门声市场的状态说明'
        if custom_state != 'enabled':
            return '当前相机未解锁自定义快门声'
        return '选择相机槽位 1～10 写入当前声音'

    def _get_market_client(self):
        if self._market_client is None:
            self._market_client = ShutterSoundMarketClient()
        return self._market_client

    def _run_market_task(self, fn, on_done):
        task = _MarketTask(fn, self)
        self._market_threads.append(task)

        def finish(result, err):
            if task in self._market_threads:
                self._market_threads.remove(task)
            task.deleteLater()
            if not self.closing:
                on_done(result, err)

        task.done.connect(finish)
        task.start()

    def refresh_community_catalog(self):
        if not self.enable_community_market:
            return
        sort_order = self.audio_market.sort_order
        self.audio_market.loading_catalog = True
        self.audio_market.changed.emit()

        def work():
            return self._get_market_client().list_sounds(sort=sort_order, limit=100, offset=0)

        def finish(result, err):
            self._community_loaded = True
            if isinstance(result, dict):
                self.audio_market.apply_community_catalog(result)
            else:
                self.audio_market.apply_community_catalog({'status': 'error', 'error': err})

        self._run_market_task(work, finish)

    def _upload_community_sound(self, *, sound, title, description, author, tags, license, callback):
        if not self.enable_community_market:
            callback(False, '当前处于离线自检模式，未连接社区服务。')
            return
        if not sound.personal or sound.file_path is None:
            callback(False, '仅支持上传「我的音频」中的本地快门声。')
            return
        self.audio_market.uploading_sound = True

        def work():
            return self._get_market_client().upload_sound(
                path=sound.file_path,
                title=title,
                description=description,
                author=author,
                tags=tags,
                license=license,
                local_id=sound.id,
            )

        def finish(result, err):
            self.audio_market.uploading_sound = False
            if isinstance(result, dict) and result.get('status') == 'uploaded' and isinstance(result.get('item'), dict):
                self.audio_market.apply_uploaded_sound(result['item'])
                callback(True, '')
            else:
                callback(False, err or '上传失败，请稍后重试。')

        self._run_market_task(work, finish)

    def _delete_community_sound(self, sound):
        if not self.enable_community_market or not sound.is_community or not sound.owned:
            return

        def work():
            return self._get_market_client().delete_uploaded_sound(sound.id)

        def finish(result, err):
            if isinstance(result, dict) and result.get('status') == 'deleted':
                self.audio_market.apply_deleted_community_sound(sound.id, sound.title)
            else:
                self.audio_market.error = err or '撤回失败，请稍后重试。'
                self.audio_market.changed.emit()

        self._run_market_task(work, finish)

    def _sync_sound_favorite(self, sound_id, favorited):
        if not self.enable_community_market:
            return

        def work():
            return self._get_market_client().set_favorite(sound_id, favorited)

        def finish(result, _err):
            if isinstance(result, dict) and result.get('status') == 'ok' and 'favorite_count' in result:
                self.audio_market.apply_authoritative_counts(sound_id, favorites=result['favorite_count'])

        self._run_market_task(work, finish)

    def _record_verified_sound_install(self, sound):
        if not self.enable_community_market or not self.physical or not sound.supports_cloud_stats:
            return
        event_id = self.state.get('operation_id')

        def work():
            return self._get_market_client().record_install(sound.id, event_id=event_id)

        def finish(result, _err):
            if isinstance(result, dict) and result.get('status') == 'ok' and 'install_count' in result:
                self.audio_market.apply_authoritative_counts(sound.id, installs=result['install_count'])

        self._run_market_task(work, finish)

    def open_market(self):
        if self.camera_operation_active():
            return
        self.return_to_market_after_connect = False
        self.viewing_market = True
        if not self._community_loaded and self.enable_community_market:
            self.refresh_community_catalog()
        self.ensure_audio_slots_loaded()
        self.refresh_chrome(self._current_phase())

    def open_camera_workspace(self):
        if self.camera_operation_active():
            return
        self.return_to_market_after_connect = False
        self.viewing_market = False
        self.render()

    def _connect_from_market(self):
        if self.camera_operation_active():
            return
        self.return_to_market_after_connect = True
        self.viewing_market = False
        self.render()

    def refresh_audio_catalog(self):
        if self.enable_community_market:
            self.refresh_community_catalog()
        if not (self.physical and self.client.alive()) or self.inflight or self.state.get('busy'):
            return
        if self._catalog_update_inflight:
            self._pending_audio_catalog = True
            self.audio_market.loading_catalog = True
            self.audio_market.changed.emit()
            return
        self._pending_audio_catalog = False
        self.audio_market.loading_catalog = True
        self.audio_market.changed.emit()
        self.client.send('list_audio', request_id=uuid4().hex)

    def ensure_audio_slots_loaded(self):
        if not (self.physical and self._is_camera_connected() and self._custom_sound_state() == 'enabled' and self.state.get('camera_disconnect') is None):
            return
        op_id = self.state.get('operation_id') or 'connected'
        if self.audio_slots_loaded_op == op_id:
            return
        self.refresh_audio_slots()

    def refresh_audio_slots(self):
        if not self.physical or self.camera_operation_active() or self.state.get('camera_disconnect') is not None:
            return
        self.audio_slots_busy = True
        self.mode.setEnabled(False)
        self.mode_segments.setEnabled(False)
        self.audio_slots = None
        self.reset_audio_import_flow()
        self.audio_slots_request = uuid4().hex
        try:
            self.client.send('refresh_audio_slots', request_id=self.audio_slots_request)
        except (OSError, RuntimeError):
            self.render_interrupted('相机槽位读取服务连接已中断，请重新启动本机服务后检查。')

    def reset_audio_import_flow(self):
        self.audio_import_flow_active = False
        self.audio_import_request = None
        self.audio_import_flow_slot = None
        self.audio_import_flow_message = ''
        self.audio_plan = None
        self.audio_confirmation = None
        self.audio_execute = None
        self.audio_error_text = ''

    def start_market_sound_import(self, sound, slot, target_name=None):
        if self.state.get('busy') or self.inflight or not (1 <= slot <= 10):
            return
        self.reset_audio_import_flow()
        self.audio_import_flow_active = True
        self.audio_import_flow_slot = slot
        self.audio_import_flow_message = f'正在校验音频并生成槽位 {slot} 导入计划…'
        extra = {'slot': slot, 'request_id': uuid4().hex}
        custom_name = (target_name or '').strip()
        if custom_name:
            extra['filename'] = custom_name
        if sound.source_kind in ('sample', 'personal') and sound.file_path is not None:
            extra.update(source='local', path=str(sound.file_path))
        elif sound.source_kind == 'catalog':
            extra.update(source='market', package_id=sound.package_id, sound_id=sound.sound_id)
        elif sound.source_kind == 'community':
            self.audio_import_flow_message = '正在下载并校验社区快门声…'

            def work():
                return self._get_market_client().download_sound(
                    sound.id,
                    expected_sha256=sound.wav_sha256 or None,
                )

            def finish(result, err):
                if not self.audio_import_flow_active or self.audio_import_flow_slot != slot:
                    return
                if isinstance(result, dict) and result.get('status') == 'ready' and result.get('path'):
                    self.audio_import_flow_message = f'正在校验音频并生成槽位 {slot} 导入计划…'
                    extra.update(source='local', path=str(result['path']))
                    self.send_audio_import('plan_audio_import', **extra)
                else:
                    self.audio_import_flow_active = False
                    self.audio_import_flow_message = ''
                    self.audio_error_text = err or '社区快门声下载或校验失败。'
                if hasattr(self, 'market_widget') and self.market_widget is not None:
                    self.market_widget.notify_install_state()

            self._run_market_task(work, finish)
            return
        else:
            self.audio_import_flow_active = False
            self.audio_import_flow_message = ''
            self.audio_error_text = '音频来源无效。'
            return
        self.send_audio_import('plan_audio_import', **extra)

    def send_audio_import(self, command, **values):
        self.audio_import_request = values.setdefault('request_id', uuid4().hex)
        try:
            self.client.send(command, **values)
        except (OSError, RuntimeError):
            self.render_interrupted('声音导入服务连接已中断，结果待核实；请保留记录，重新检查，不要直接重复写入。')

    def _preview_market_sound(self, sound):
        def fetch_catalog(pkg_id, snd_id, full_id):
            if not self.physical or self.camera_operation_active():
                self.audio_market.preparing_id = None
                self.audio_market.error = '当前模式下请直接导入或试听内置声音。'
                self.audio_market.changed.emit()
                return
            request_id = uuid4().hex
            self._pending_preview_request = (request_id, full_id)
            self.client.send('preview_audio', package_id=pkg_id, sound_id=snd_id, request_id=request_id)

        def fetch_community(snd):
            def work():
                return self._get_market_client().download_sound(
                    snd.id,
                    expected_sha256=snd.wav_sha256 or None,
                )

            def finish(result, err):
                if self.audio_market.preparing_id != snd.id:
                    return
                if isinstance(result, dict) and result.get('status') == 'ready' and result.get('wav_bytes'):
                    self.audio_market.play_wav_bytes(result['wav_bytes'], snd.id, snd.duration_ms)
                else:
                    self.audio_market.preparing_id = None
                    self.audio_market.error = err or '社区快门声试听暂不可用。'
                    self.audio_market.changed.emit()

            self._run_market_task(work, finish)

        self.audio_market.preview(sound, worker_preview_cb=fetch_catalog, community_preview_cb=fetch_community)

    def _market_controller(self):
        return {
            'is_physical': lambda: self.physical,
            'is_camera_connected': self._is_camera_connected,
            'is_busy': self.camera_operation_active,
            'electronic_sound_state': lambda: self._feature_state('sound'),
            'custom_sound_state': self._custom_sound_state,
            'custom_sound_recoverable': self._custom_sound_recoverable,
            'custom_sound_update_available': lambda: any(
                f.get('id') == 'custom_shutter_sound' and f.get('update_available')
                for f in self.state.get('features', [])
            ),
            'custom_sound_in_place_update': lambda: any(
                f.get('id') == 'custom_shutter_sound' and f.get('in_place_update')
                for f in self.state.get('features', [])
            ),
            'custom_sound_reason': lambda: (self.state.get('custom_sound') or {}).get('reason', ''),
            'recover_custom_sound': lambda: self.command('recover_custom_sound'),
            'camera_disconnect_result': lambda: self.state.get('camera_disconnect'),
            'can_install_audio': self._can_install_audio,
            'install_disabled_reason': self._install_disabled_reason,
            'get_camera_slots': lambda: self.audio_slots,
            'audio_slots_busy': lambda: self.audio_slots_busy,
            'audio_import_busy': lambda: self.audio_import_flow_active,
            'get_flow_message': lambda: self.audio_import_flow_message,
            'get_audio_execute': lambda: self.audio_execute,
            'get_audio_error': lambda: self.audio_error_text,
            'on_connect': self._connect_from_market,
            'on_go_features': self.open_camera_workspace,
            'disconnect': lambda: self.command('disconnect_camera'),
            'refresh_catalog': self.refresh_audio_catalog,
            'refresh_community': self.refresh_community_catalog,
            'upload_community': self._upload_community_sound,
            'delete_community': self._delete_community_sound,
            'sync_favorite': self._sync_sound_favorite,
            'record_install': self._record_verified_sound_install,
            'refresh_slots': self.refresh_audio_slots,
            'ensure_slots_loaded': self.ensure_audio_slots_loaded,
            'reset_import_flow': self.reset_audio_import_flow,
            'start_import': self.start_market_sound_import,
            'preview_sound': self._preview_market_sound,
        }

    def command(self, name, **values):
        if name in ('prepare_and_inspect', 'inspect', 'unlock', 'close', 'update_fl23', 'update_ftp', 'update_exposure', 'recover_custom_sound', 'check_updates', 'disconnect_camera'):
            if self.camera_operation_active():
                return
            if name == 'check_updates':
                self._catalog_update_inflight = True
                if self._auto_update_check:
                    self._auto_update_check=False
                    self.client.send('check_updates')
                    return
                self.update_status = None
                self.update_available = False
            self.inflight = 'inspect' if name=='prepare_and_inspect' else name
            self.operation_request = values.setdefault('request_id', uuid4().hex)
            self.operation_started = False
            self.mode.setEnabled(False)
            self.mode_segments.setEnabled(False)
            self.scroll.setEnabled(False)
        try:
            self.client.send(name, **values)
            return True
        except (OSError, RuntimeError):
            if name not in ('preview_failure_feedback', 'upload_failure_feedback'):
                self.render_interrupted('本机服务连接已中断；上一次操作不会自动重发。')
            return False

    def check_app_update(self, automatic=False):
        if not self.physical or self.inflight or self.state.get('busy') or self.app_update_request:
            return
        self.manual_app_update = not automatic
        try:
            self.request_app_update('check_app_update')
        except (OSError, RuntimeError):
            self.finish_app_update({'status': 'unavailable'})

    def request_app_update(self, command):
        self.app_update_request = uuid4().hex
        self.client.send(command, api_version=1, request_id=self.app_update_request)

    def update_app_download(self):
        if self.app_update_archive:
            archive = Path(self.app_update_archive)
            if archive.is_file():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(archive.parent)))
                return
            self.app_update_archive = None
        if not self.physical or not self.app_release or self.inflight or self.state.get('busy') or self.app_update_request:
            return
        self.app_download_progress = 0
        self.show_app_update()
        try:
            self.request_app_update('download_app_update')
        except (OSError, RuntimeError):
            self.finish_app_download({'status': 'unavailable'})

    def finish_app_download(self, result):
        self.app_update_request = None
        self.app_download_progress = None
        if result.get('status') == 'downloaded' and result.get('path'):
            self.app_update_archive = result['path']
        else:
            message = '安装包校验失败，请重新下载。' if result.get('status') == 'verification-failed' else '下载未完成，请重新检查应用更新或稍后重试。'
            QMessageBox.information(self, '应用更新', message)
        self.show_app_update()

    def show_app_update(self):
        if self.app_download_progress is not None:
            title = f'正在下载新版 · {self.app_download_progress}%'
        elif self.app_update_archive:
            title = '查看已下载的新版'
        else:
            title = f"下载新版 {self.app_release['version']}"
        self.app_update_button.setText(title)
        self.app_update_button.setEnabled(self.app_download_progress is None)
        self.app_update_button.show()
        self.dismiss_app_update_button.setVisible(self.app_download_progress is None)

    def finish_app_update(self, result):
        self.app_update_request = None
        status = result.get('status')
        if status == 'available' and result.get('version'):
            if self.app_release != result:
                self.app_update_archive = None
            self.app_release = result
            self.show_app_update()
            return
        # The worker invalidates its offer after every unsuccessful check.
        self.app_release = None
        self.app_update_archive = None
        self.dismiss_app_update()
        if self.manual_app_update:
            messages = {
                'up-to-date': '当前已是最新应用版本。',
                'offline': '暂时无法连接更新服务，请检查网络，或前往官网下载安装。',
                'rate-limited': '更新服务暂时繁忙，已暂停频繁查询。请稍后重试，或前往官网下载安装。',
                'checking': '正在检查应用更新，请稍候。',
            }
            QMessageBox.information(self, '应用更新', messages.get(status, '暂时无法检查应用更新，请稍后重试。'))

    def dismiss_app_update(self):
        self.app_update_button.hide()
        self.dismiss_app_update_button.hide()

    def show_failure_feedback(self):
        if self.state.get('busy') or self.inflight:
            return
        if self.failure_dialog is not None and self.failure_dialog.isVisible():
            return
        dialog = FailureFeedbackDialog(self)
        self.failure_dialog = dialog
        dialog.finished.connect(lambda _: self.clear_failure_feedback(dialog))
        dialog.show()
        self.dismiss_feedback_toast()
        if not self.command('preview_failure_feedback', request_id=dialog.preview_request):
            self.failure_dialog.service_exited()

    def clear_failure_feedback(self, dialog):
        if self.failure_dialog is dialog:
            self.failure_dialog = None

    def show_feedback_toast(self, receipt):
        self.dismiss_feedback_toast()
        bubble = QFrame(self)
        bubble.setObjectName('feedbackToast')
        bubble.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        bubble.setStyleSheet('QFrame#feedbackToast {background:#f1f8f5;border:1px solid #bbd8cc;border-radius:10px;}')
        layout = QHBoxLayout(bubble)
        layout.setContentsMargins(13, 9, 13, 9)
        layout.addWidget(Symbol('success', 20, ACCENT))
        messages = QVBoxLayout()
        messages.setSpacing(3)
        messages.addWidget(label('异常日志已上传', 'heading', False))
        if receipt:
            messages.addWidget(label(f'反馈编号 {receipt}', 'muted', False))
        layout.addLayout(messages)
        self.feedback_toast = bubble
        bubble.adjustSize()
        self.place_feedback_toast()
        bubble.show()
        bubble.raise_()
        self.feedback_toast_timer.start(5000)

    def place_feedback_toast(self):
        if getattr(self, 'feedback_toast', None) is not None:
            self.feedback_toast.move(max(12, self.width() - self.feedback_toast.width() - 24), 72)

    def dismiss_feedback_toast(self):
        if self.feedback_toast is not None:
            self.feedback_toast.hide()
            self.feedback_toast.deleteLater()
            self.feedback_toast = None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.place_feedback_toast()

    def show_feedback(self):
        if self.feedback_dialog is None:
            self.feedback_dialog = FeedbackDialog(self)
        self.feedback_dialog.show()

    def change_mode(self):
        if self.camera_operation_active():
            return
        self.pending_mode = self.mode.currentIndex()
        self.transitioning = True; self.mode.setEnabled(False)
        self.render_loading('正在正常结束原服务…')
        if self.client.alive():
            self.command('shutdown')
        else:
            self.on_exit(self.client.generation, 0)

    def on_exit(self, generation, code):
        if generation != self.client.generation:
            return
        if self.closing:
            QTimer.singleShot(0, self.close); return
        if self.transitioning:
            self.pending_mode = None; self.start(); return
        self._catalog_update_inflight = False
        self._pending_audio_catalog = False
        if self.app_download_progress is not None:
            self.finish_app_download({'status': 'download-failed'})
        self.app_update_request = None
        if self.feedback_dialog is not None:self.feedback_dialog.service_exited()
        if self.failure_dialog is not None:self.failure_dialog.service_exited()
        write_actions = ('unlock', 'close', 'restore', 'update_fl23', 'update_ftp', 'update_exposure', 'recover_custom_sound')
        uncertain = (self.audio_import_flow_active or self.inflight in write_actions
                     or (self.state.get('busy') and self.state.get('action') in write_actions))
        self.render_interrupted('结果待核实：服务在功能操作中退出。请保留本机记录，先重新检查，不要盲目重复写入。'
                                if uncertain else '本机服务已退出。重新启动服务后，重新准备并连接相机。')

    def on_event(self, generation, event):
        if generation != self.client.generation or self.transitioning or self.closing:
            return
        if self.feedback_dialog is not None:
            self.feedback_dialog.handle_event(event)
        if self.failure_dialog is not None and self.failure_dialog.isVisible():
            if self.failure_dialog.handle_event(event):
                return
        if event.get('type') == 'state':
            self.state = event['state']
            if self.state.get('phase') != 'result':
                self.dismiss_feedback_toast()
            matches_operation = bool(self.operation_request and event.get('request_id') == self.operation_request)
            if self.state.get('busy'):
                self.operation_started = True
                self.inflight = self.state.get('action')
            elif matches_operation or (self.operation_started and self.operation_request is None):
                self.inflight = None
                self.operation_request = None
                self.operation_started = False
            if (self.viewing_market
                    and self.state.get('phase') in ('running', 'result')
                    and self.state.get('action') == 'recover_custom_sound'):
                self.viewing_market = False
            self.scroll.setEnabled(not self.inflight or self.operation_started)
            self.render()
        elif event.get('type') == 'app-update-result':
            if self.app_update_request and event.get('request_id') == self.app_update_request:
                self.finish_app_update(event.get('result', {}))
        elif event.get('type') == 'app-update-download-progress':
            if self.app_update_request and event.get('request_id') == self.app_update_request:
                self.app_download_progress = event['percent']
                self.show_app_update()
        elif event.get('type') == 'app-update-download-result':
            if self.app_update_request and event.get('request_id') == self.app_update_request:
                self.finish_app_download(event.get('result', {}))
        elif event.get('type') == 'update-result':
            self._catalog_update_inflight = False
            result = event.get('result', {})
            status = result.get('status', 'error')
            sequence = result.get('sequence')
            labels = {
                'activated': '相机功能包已更新',
                'unchanged': '相机功能包已是最新',
                'not-modified': '相机功能包已是最新',
                'unconfigured': '更新暂不可用',
                'offline': '网络不可用',
                'unavailable': '更新暂不可用',
                'artifact-unavailable': '更新暂不可用',
                'rejected': '更新失败',
            }
            self.update_status = labels.get(status, None)
            if status == 'activated':
                self.update_available = True
            if self.inflight == 'check_updates' and event.get('request_id') == self.operation_request:
                self.inflight = None
                self.operation_request = None
            self.scroll.setEnabled(True)
            self.render()
            if self._pending_audio_catalog:
                self.refresh_audio_catalog()
        elif event.get('type') == 'progress':
            message=event.get('message', '正在等待结果…')
            self.progress.append(message)
            if getattr(self,'progress_log_label',None):
                self.progress_log_label.setText('\n'.join(self.progress))
            if getattr(self, 'progress_label', None) and not self.cancel_requested:
                self.progress_label.setText(message)
        elif event.get('type') == 'audio-result':
            result = event.get('result', {})
            incoming_slots = result.get('slots')
            if isinstance(incoming_slots, list) and (
                not self.audio_slots
                or not any(item.get('status') != 'unknown' for item in self.audio_slots)
                or any(item.get('status') != 'unknown' for item in incoming_slots)
            ):
                self.audio_slots = incoming_slots
            self.audio_market.set_catalog_from_worker(result.get('packages', []))
            if hasattr(self, 'market_widget') and self.viewing_market:
                self.market_widget.refresh()
        elif event.get('type') == 'audio-slots-result':
            if not self.audio_slots_request or event.get('request_id') != self.audio_slots_request:
                return
            result = event.get('result', {})
            self.audio_slots_request = None
            self.audio_slots_busy = False
            if result.get('status') in ('observed', 'ready') and isinstance(result.get('slots'), list) and not result.get('error'):
                self.audio_slots = result.get('slots')
                self.audio_slots_loaded_op = self.state.get('operation_id') or 'connected'
                self.audio_error_text = ''
            else:
                self.audio_slots = None
                self.audio_slots_loaded_op = None
                self.audio_error_text = result.get('error') or '相机槽位读取失败。'
            if hasattr(self, 'market_widget'):
                self.market_widget.notify_install_state()
            self.render()
        elif event.get('type') == 'audio-preview-result':
            result = event.get('result', {})
            pending = self._pending_preview_request
            if pending is None or pending[0] != event.get('request_id'):
                return
            sid = pending[1]
            self._pending_preview_request = None
            if sid != self.audio_market.preparing_id:
                return
            if result.get('status') == 'ready' and result.get('path'):
                try:
                    raw = Path(result['path']).read_bytes()
                    self.audio_market._play_wav_bytes(raw, sid, result.get('duration_ms', 350))
                except OSError:
                    self.audio_market.preparing_id = None
                    self.audio_market.error = '音频试听文件读取失败。'
                    self.audio_market.changed.emit()
            else:
                self.audio_market.preparing_id = None
                self.audio_market.error = result.get('error') or '音频试听准备失败。'
                self.audio_market.changed.emit()
        elif event.get('type') == 'audio-import-plan-result':
            if self.audio_import_request and event.get('request_id') != self.audio_import_request:
                return
            result = event.get('result', {})
            self.audio_plan = result
            if self.audio_import_flow_active:
                if result.get('status') == 'ready' and result.get('can_execute') and result.get('digest'):
                    slot = (result.get('target') or {}).get('slot', self.audio_import_flow_slot)
                    self.audio_import_flow_message = f'音频检查通过，正在确认导入槽位 {slot}…'
                    self.send_audio_import('confirm_audio_import', plan_digest=result['digest'], confirmed=True)
                else:
                    self.audio_import_flow_active = False
                    self.audio_import_flow_message = ''
                    reasons = result.get('reasons') or []
                    self.audio_error_text = result.get('error') or (reasons[0].get('message') if reasons else '音频校验或导入计划生成未通过。')
            if hasattr(self, 'market_widget'):
                self.market_widget.notify_install_state()
        elif event.get('type') == 'audio-import-confirmation-result':
            if self.audio_import_request and event.get('request_id') != self.audio_import_request:
                return
            result = event.get('result', {})
            self.audio_confirmation = result
            if self.audio_import_flow_active:
                digest = result.get('plan_digest')
                if result.get('user_confirmation') == 'confirmed' and digest and self.audio_plan and digest == self.audio_plan.get('digest'):
                    slot = (self.audio_plan.get('target') or {}).get('slot', self.audio_import_flow_slot)
                    self.audio_import_flow_message = f'正在写入相机槽位 {slot} 并执行独立回读…'
                    self.send_audio_import('execute_audio_import', plan_digest=digest)
                else:
                    self.audio_import_flow_active = False
                    self.audio_import_flow_message = ''
                    self.audio_error_text = result.get('error') or '未能确认导入计划。'
            if hasattr(self, 'market_widget'):
                self.market_widget.notify_install_state()
        elif event.get('type') == 'audio-import-execute-progress':
            if self.audio_import_flow_active:
                self.audio_import_flow_message = event.get('message') or '正在写入相机槽位…'
                if hasattr(self, 'market_widget'):
                    self.market_widget.notify_install_state()
        elif event.get('type') == 'audio-import-execute-result':
            if self.audio_import_request and event.get('request_id') != self.audio_import_request:
                return
            self.audio_import_request = None
            result = event.get('result', {})
            self.audio_execute = result
            self.audio_import_flow_active = False
            self.audio_import_flow_message = ''
            if result.get('status') == 'completed' and result.get('independent_readback') is True:
                self.audio_error_text = ''
                slot_num = result.get('target_slot', self.audio_import_flow_slot)
                if slot_num is not None:
                    slot_int = int(slot_num)
                    fname = ((self.audio_plan or {}).get('candidate') or {}).get('filename') or result.get('filename') or '已写入'
                    base_slots = self.audio_slots or [
                        dict(slot=i, name='[未读取]', label=f'{i} [未读取]', status='unknown', generation=None, playable=False)
                        for i in range(1, 11)
                    ]
                    self.audio_slots = [
                        (dict(
                            item,
                            name=fname,
                            label=f'{slot_int} {fname}',
                            status='imported',
                            generation=result.get('generation', item.get('generation')),
                            playable=True,
                        ) if int(item.get('slot', 0)) == slot_int else item)
                        for item in base_slots
                    ]
            else:
                self.audio_error_text = result.get('error') or '声音槽位写入未完成。'
                if result.get('write_attempted'):
                    self.audio_slots = None
                    self.audio_slots_loaded_op = None
            if hasattr(self, 'market_widget'):
                self.market_widget.notify_install_state()
        elif event.get('type') == 'error':
            request_id = event.get('request_id')
            if self.app_update_request and request_id == self.app_update_request:
                if self.app_download_progress is not None:
                    self.finish_app_download({'status': 'unavailable'})
                else:
                    self.finish_app_update({'status': 'unavailable'})
                return
            if self.operation_request and request_id == self.operation_request:
                self._catalog_update_inflight = False
                self.inflight = None
                self.operation_request = None
            if self.audio_slots_request and request_id == self.audio_slots_request:
                self.audio_slots_request = None
                self.audio_slots_busy = False
                self.audio_error_text = event.get('message') or '相机槽位读取请求未能执行。'
                if hasattr(self, 'market_widget'):
                    self.market_widget.notify_install_state()
            if self.audio_import_request and request_id == self.audio_import_request:
                self.reset_audio_import_flow()
                self.audio_error_text = event.get('message') or '声音导入请求未能执行。'
                if hasattr(self, 'market_widget'):
                    self.market_widget.notify_install_state()
            self.scroll.setEnabled(not self.inflight or self.operation_started)
            self.render()
            QMessageBox.information(self, '暂时无法继续', event.get('message', '请先完成前置步骤。'))


    def driver_help(self):
        box=QMessageBox(self);box.setWindowTitle('Windows 驱动说明与恢复');box.setText(DRIVER_HELP)
        link=box.addButton('打开 Zadig 官方网站',QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Close);box.exec()
        if box.clickedButton()==link:QDesktopServices.openUrl(QUrl('https://zadig.akeo.ie/'))

    def confirm_write(self, action, *, fl23_update=False, feature_id="fl23"):
        if self.camera_operation_active():
            return
        features = self.state.get('features', [])
        revision = self.state.get('revision')
        if fl23_update:
            rows = [r for r in features if r['id'] == feature_id
                    and r.get('available', True) and r.get('update_available')]
        else:
            rows = [r for r in features if r.get('selected') and r.get('available', True) and self.feature_selectable(r)]
        if not rows:
            return
        migration = ((self.state.get('reinstallation_updates') or {}).get(feature_id)
                     if fl23_update else self.state.get('reinstallation') if action == 'unlock' else None)
        target='enabled' if action=='unlock' else 'disabled'
        if migration and not fl23_update:
            affected = [r for r in features if r.get('available', True) and r['id'] in migration['install_features']]
        else:
            affected = [r for r in rows if r.get('state') != target or (action == 'unlock' and r.get('update_available'))]
        if not affected:
            return
        selection={r['id'] for r in rows}
        skipped = 0 if migration else len(rows) - len(affected)
        dialog=OperationConfirmation(self,action,affected,self.physical,skipped, migration=migration)
        try:
            result=dialog.exec()
        finally:
            dialog.dim.hide();dialog.dim.deleteLater();dialog.deleteLater()
        current={r['id'] for r in self.state.get('features',[])
                 if r.get('selected') and r.get('available',True) and self.feature_selectable(r)}
        if result != OperationConfirmation.DialogCode.Accepted or self.camera_operation_active() or not self.state.get('compatible'):
            return
        if self.state.get('revision') != revision:
            return
        extra = {'reinstall_confirmation': migration['confirmation']} if migration else {}
        if fl23_update:
            if feature_id != 'fl23':
                extra['feature_id'] = feature_id
            self.command('update_fl23', **extra)
        elif current == selection:
            self.command(action, **extra)

    def closeEvent(self, event: QCloseEvent):
        if self.camera_operation_active():
            detail = ('正在读取相机声音槽位，请等待读取结果后关闭。' if self.audio_slots_busy else
                      '正在操作，暂不能关闭。可请求取消并等待明确结果。')
            QMessageBox.information(self, '请等待当前操作', detail)
            event.ignore(); return
        if self.client.alive():
            self.closing = True; self.mode.setEnabled(False); self.command('shutdown'); event.ignore(); return
        for task in list(self._market_threads):
            task.wait(1500)
        self.audio_market.cleanup()
        event.accept()


def main():
    parser = argparse.ArgumentParser(); parser.add_argument('--demo', action='store_true')
    parser.add_argument('--offline-self-test', action='store_true')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    if args.offline_self_test and args.report is None:
        parser.error('--offline-self-test requires --report')
    app = QApplication(sys.argv[:1]); app.setStyle('Fusion')
    font=QFont('Microsoft YaHei UI' if sys.platform=='win32' else 'PingFang SC');font.setPixelSize(12);app.setFont(font);app.setStyleSheet(STYLE)
    smoke_dir = TemporaryDirectory(prefix='powerful-win-smoke-') if args.offline_self_test else None
    try:
        window = Window(
            args.demo or args.offline_self_test,
            enable_usage_session=not args.offline_self_test,
            enable_community_market=not args.offline_self_test,
            audio_library=(Path(smoke_dir.name) / 'audio-library') if smoke_dir else None,
            audio_favorites={} if args.offline_self_test else None,
        )
        if args.offline_self_test:
            window.checked_app_at_startup = True
        window.show()
        if args.offline_self_test:
            from smoke import run
            return run(window, args.report)
        return app.exec()
    finally:
        if smoke_dir is not None:
            smoke_dir.cleanup()


if __name__ == '__main__':
    raise SystemExit(main())
