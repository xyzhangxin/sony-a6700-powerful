"""Desktop state machine, independent of SwiftUI, USB, and the JSON transport."""
from __future__ import annotations

from copy import deepcopy
import sys
import uuid
from threading import Event, RLock

from .. import __version__ as CORE_VERSION
from ..catalog import load_catalog
from ..device_profile import load_device_profile
from ..preparation import assess, STEPS
from ..notice import operation_notice
from ..creative_looks import feature_definitions, pending_rows
from ..connection_takeover import TakeoverManager
from ..usb.backend import payloads
from .physical import PhysicalService
from .simulation import SCENARIOS, SimulationService
from .aftercare import MENU_CHECKS, build_aftercare
from .protocol import API_VERSION, capabilities as protocol_capabilities
from ..capability_packages import package_versions
from ..close_preparation import RULES as CLOSE_RULES
from ..failure_feedback import COMPATIBILITY_DETAILS, compatibility_checks, failure_error_code


SIMULATION_RESULT_LABELS = {
    'completed': ('模拟操作完成', '所选功能状态已更新，并通过独立回读。'),
    'no-op': ('已经是目标状态', '没有重复执行模拟写入。'),
    'blocked': ('兼容性检查未通过', '模拟内容与预期不一致，所选功能修改已停止。'),
    'error': ('未能完成检查', '检查模拟连接和准备状态后，再主动重新检查。'),
    'cancelled': ('已取消模拟操作', '尚未发送模拟写入。重新准备后可再检查状态。'),
    'uncertain': ('模拟结果待核实', '响应丢失或操作被中断；没有自动重发，请先重新检查状态。'),
    'verification-failed': ('模拟独立回读失败', '当前状态不能确认为目标状态，没有自动重写。'),
    'rolled-back': ('模拟失败，已回退', '回退后的内容已独立回读确认。'),
    'recovery-required': ('模拟回退未能确认', '保留本次结果，不自动重试。'),
    'rejected': ('模拟写前校验拒绝', '没有执行修改，且已核对写前状态。'),
    'backup-completed': ('模拟功能状态备份完成', '已保存模拟设备的功能相关扇区；不是整机镜像。'),
    'restored': ('模拟恢复完成', '已写回模拟备份中的功能字段，并通过独立回读。'),
}

PHYSICAL_RESULT_LABELS = {
    'partial': ('部分功能已完成', '已停止后续操作；下方列出已完成和未完成的功能，请先重新检查状态。'),
    'completed': ('操作完成', '写入与独立回读通过，待机身验收。请按下方步骤断电重启并检查菜单。'),
    'no-op': ('已经是目标状态', '没有重复发送写入器。'),
    'blocked': ('兼容性检查未通过', '设备内容或结构守卫与预期不一致，所选功能修改已停止。'),
    'error': ('未能完成检查', '检查 USB 连接、相机模式和准备状态后，再主动重新检查。'),
    'cancelled': ('已取消操作', '尚未发送写入器。重新准备后可再检查状态。'),
    'uncertain': ('结果待核实', '响应丢失或操作被中断；没有自动重发，请先重新检查状态。'),
    'verification-failed': ('独立回读失败', '当前状态不能确认为目标状态，没有自动重写。'),
    'rolled-back': ('操作失败，已回退', '回退后的内容已独立回读确认。'),
    'recovery-required': ('回退未能确认', '保留本次结果，不自动重试。'),
    'rejected': ('写前校验拒绝', '没有执行修改，且已核对写前状态。'),
    'backup-completed': ('功能状态备份完成', '已保存当前功能相关扇区；这不是整机镜像，不能恢复未由本工具管理的设置。'),
    'restored': ('恢复完成', '已写回备份中的功能字段，并通过独立回读。请正常退出后关机重开验收实际功能。'),
}

for _labels in (SIMULATION_RESULT_LABELS, PHYSICAL_RESULT_LABELS):
    _labels.update({
        'close-preparation-required': ('关闭前状态未获确认', '固件修改未开始。请按下方原因处理，再重新检查。'),
        'close-preparation-uncertain': ('机身设置结果待核实', '关闭前设置调整未获确认，已停止后续固件修改；请保留记录，不要直接重试。'),
        'close-preparation-restart-required': ('FTP已停止，请重启后继续', '设置已保存，固件尚未修改。请按说明重启，再重新连接检查。'),
        'close-preparation-cancelled': ('已停止关闭前准备', '已确认的设置调整保持，尚未开始固件修改。'),
        'settings-prepared': ('固件已关闭，机身设置已恢复', '固件此前已关闭；本次仅恢复相关机身设置并独立回读。菜单仍需完全断电重启后更新。'),
    })


def connection_recovery_hint(message):
    if message.startswith('无法访问本机相机连接锁'):
        return message
    code = failure_error_code('error', message)
    if code == 'device_busy':
        return 'USB 接口正在使用中。请先在其他相机软件中结束传输并断开连接，再回到此处重新连接。'
    if code == 'usb_disconnected':
        return 'USB 连接已中断。请唤醒相机，重新接好数据线，等待机身显示 MSC 后再点击连接。'
    if message.startswith(('Windows 未发现 MSC', 'Windows 检测到电脑遥控', 'Windows 当前仅识别',
                           'macOS 未发现 MSC', 'macOS 检测到电脑遥控', 'macOS 当前仅识别',
                           '等待 macOS 管理员授权超时', 'macOS 管理员授权已取消',
                           '检测到多台 Sony MSC', '本机授权接管组件连接中断')):
        return message
    return None


def preview_environment():
    """Validate preview prerequisites only; physical USB dependencies are unused."""
    checks = [dict(id='runtime', name='本地运行环境', ok=sys.version_info >= (3, 10),
                   detail='Python ' + sys.version.split()[0], remediation='使用 Python 3.10+ 重新构建预览。')]
    try:
        payloads(load_device_profile(load_catalog()))
        checks.append(dict(id='resources', name='核心程序与适配资源', ok=True,
                           detail='清单、源码与载荷哈希一致', remediation=''))
    except Exception:
        checks.append(dict(id='resources', name='核心程序与适配资源', ok=False,
                           detail='资源缺失或版本混用', remediation='重新构建同版本预览。'))
    checks.append(dict(id='simulation', name='模拟设备服务', ok=True,
                       detail='仅内存数据，不加载物理 USB 后端', remediation=''))
    return dict(ready=all(row['ok'] for row in checks), checks=checks, device_access=False)


def physical_environment(profile=None):
    """Run the real operation environment checks without enumerating USB."""
    from ..doctor import diagnose

    target_profile = profile if profile is not None else load_device_profile(load_catalog())
    environment = deepcopy(diagnose(target_profile))
    for row in environment['checks']:
        if row['id'] == 'payload-integrity':
            row['detail'] = '清单、源码与载荷哈希一致' if row['ok'] else '核心资源校验失败'
        elif not isinstance(row['detail'], str):
            row['detail'] = '检查通过' if row['ok'] else '检查未通过'
    return environment


class DesktopController:
    def __init__(self, directory, environment_provider=None, mode='simulation',
                 physical_state_dir=None, physical_backend_factory=None,
                 physical_backup_dir=None):
        if mode not in ('simulation', 'physical'):
            raise ValueError('未知桌面模式。')
        self.mode = mode
        self.directory = directory
        self.lock = RLock()
        self.cancel = Event()
        self.busy = False
        self.revision = 0
        if mode == 'simulation':
            self.service = SimulationService(directory, 'enabled')
            self.scenario = 'enabled'
            self.scenarios = SCENARIOS
            self.result_labels = SIMULATION_RESULT_LABELS
            default_env = preview_environment
        else:
            self.service = PhysicalService(physical_state_dir, physical_backend_factory,
                                           physical_backup_dir)
            self.scenario = ''
            self.scenarios = {}
            self.result_labels = PHYSICAL_RESULT_LABELS
            default_env = lambda: physical_environment(self.service.profile)
        self.environment_provider = environment_provider or default_env
        self.takeover_manager = TakeoverManager(physical_state_dir) if mode == 'physical' else None
        self._initialize_state()

    def _initialize_state(self):
        self.operation_id = uuid.uuid4().hex
        if self.takeover_manager is not None:
            self.takeover_manager.pending = None
        self.confirmed = set()
        self.environment = dict(ready=False, checks=[], device_access=False)
        self.checked = self.compatible = False
        self.notice_acknowledged = False
        self.features = []
        self.reinstall_confirmation = None
        self.custom_sound = None
        self.camera_disconnect = None
        self.result = None
        self.last_report = None
        self.phase = 'notice'
        self.action = ''
        self.backup_id = None
        self.inspect_summary = None
        self.selected_features = set(self._feature_ids())
        self.device_access = False
        self.write_attempted = False
        self.cancel.clear()

    def reset(self, scenario=None):
        with self.lock:
            if self.busy:
                raise ValueError('操作进行中，请先取消并等待结果。')
            if self.mode == 'physical':
                if scenario not in (None, 'physical'):
                    raise ValueError('真实设备模式不支持模拟场景。')
                self._initialize_state()
                self.service.connected = False
                self.service.reset_capture()
            else:
                if scenario not in SCENARIOS:
                    raise ValueError('未知模拟场景。')
                self.scenario = scenario
                self.service = SimulationService(self.directory, scenario)
                self._initialize_state()
            self.revision += 1

    def check_environment(self):
        with self.lock:
            if self.busy:
                raise ValueError('请等待当前操作结束。')
            if self.mode == 'physical':
                # A recheck is also the user's recovery entry: release any
                # captured/stale session before diagnosing a fresh connection.
                self.service.close_session()
            self.environment = deepcopy(self.environment_provider())
            if self.mode == 'simulation' and self.scenario == 'environment-missing':
                self.environment['checks'].append(dict(id='demo-missing', name='模拟组件故障', ok=False,
                    detail='演示依赖缺失，并非本机检测结论', remediation='切换到其他模拟场景后重新检查。'))
                self.environment['ready'] = False
            self.checked = True
            self.operation_id = uuid.uuid4().hex
            self.confirmed.clear()
            self.compatible = False
            self.features = []
            self.custom_sound = None
            self.selected_features = set(self._feature_ids())
            self.inspect_summary = None
            self.result = None
            self.phase = 'notice'
            self.revision += 1
        return self.snapshot()

    def acknowledge_notice(self, value):
        with self.lock:
            if self.busy or self.phase != 'notice' or type(value) is not bool:
                raise ValueError('当前不能更改阅读确认。')
            self.notice_acknowledged = value
            if not value:
                self.confirmed.clear()
                self.compatible = False
                self.features = []
                self.custom_sound = None
                self.selected_features = set(self._feature_ids())
                self.inspect_summary = None
            self.revision += 1
        return self.snapshot()

    def begin_preparation(self):
        with self.lock:
            if self.busy or not self.checked or not self.environment['ready'] or not self.notice_acknowledged:
                raise ValueError('请先阅读操作前须知，并通过启动检查。')
            self.phase = 'preparation'
            self.revision += 1
        return self.snapshot()

    def confirm(self, identifier, value):
        with self.lock:
            if self.busy or self.phase != 'preparation' or not self.environment['ready'] or not self.notice_acknowledged:
                raise ValueError('当前不能修改准备项。')
            if identifier not in {step.id for step in STEPS} or type(value) is not bool:
                raise ValueError('无效准备项。')
            self.confirmed.add(identifier) if value else self.confirmed.discard(identifier)
            self.compatible = False
            self.revision += 1
        return self.snapshot()

    def confirm_preparation(self, value):
        """One explicit human declaration for the four displayed settings."""
        with self.lock:
            if (self.busy or self.phase != 'preparation' or not self.checked
                    or not self.environment['ready'] or not self.notice_acknowledged
                    or type(value) is not bool):
                raise ValueError('请先阅读须知并完成启动检查。')
            self.confirmed = {step.id for step in STEPS} if value else set()
            self.compatible = False
            self.revision += 1
        return self.snapshot()

    def prepare_and_reserve(self, acknowledged, prepared):
        """One-page declaration, then the existing readiness and inspect guards."""
        with self.lock:
            if acknowledged is not True or prepared is not True:
                raise ValueError('请阅读须知并确认相机准备已完成。')
            if self.phase not in ('notice', 'preparation') or self.busy:
                raise ValueError('当前不能开始连接。')
            if self.phase == 'preparation':
                self.phase = 'notice'
            self.acknowledge_notice(True)
            self.begin_preparation()
            self.confirm_preparation(True)
            self.reserve('inspect')

    def restart_preparation(self):
        """Release the current session before the user changes the connection."""
        with self.lock:
            if self.busy:
                raise ValueError('请等待当前操作结束。')
            if self.mode == 'physical':
                self.service.close_session()
            self.operation_id = uuid.uuid4().hex
            self.confirmed.clear()
            self.compatible = False
            self.features = []
            self.custom_sound = None
            self.inspect_summary = None
            self.result = None
            self.phase = self._preparation_phase()
            self.revision += 1
        return self.snapshot()

    def disconnect(self):
        if self.mode == 'physical':
            raise ValueError('真实设备模式由每次操作重新建立连接，不支持模拟断开。')
        with self.lock:
            self.service.backend.connected = False
            self.confirmed.clear()
            self.compatible = False
            self.features = []
            self.custom_sound = None
            self.selected_features = set(self._feature_ids())
            self.inspect_summary = None
            if self.busy:
                self.cancel.set()
            else:
                self.phase = self._preparation_phase()
                self.result = None
            self.revision += 1
        return self.snapshot()

    def reconnect(self):
        if self.mode == 'physical':
            raise ValueError('真实设备模式由每次操作重新建立连接，不支持模拟重连。')
        with self.lock:
            if self.busy:
                raise ValueError('请等待当前操作结束。')
            self.service.backend.connected = True
            self.confirmed.clear()
            self.compatible = False
            self.features = []
            self.custom_sound = None
            self.selected_features = set(self._feature_ids())
            self.inspect_summary = None
            self.result = None
            self.phase = self._preparation_phase()
            self.revision += 1
        return self.snapshot()

    def cancel_operation(self):
        with self.lock:
            if self.busy:
                self.cancel.set()
            else:
                self.confirmed.clear()
                self.compatible = False
                self.features = []
                self.custom_sound = None
                self.selected_features = set(self._feature_ids())
                self.phase = 'notice'
            self.revision += 1
        return self.snapshot()

    def _feature_ids(self):
        return [row['id'] for row in self._feature_definitions() if row.get('available', True)]

    def _feature_definitions(self):
        return feature_definitions(self.service.profile.catalog, simulation=self.mode == 'simulation',
                                   fl23_available=getattr(self.service,'fl23_available',False),
                                   names_available=getattr(self.service,'names_available',False),
                                   custom_sound_available=getattr(self.service,'custom_sound_available',False),
                                   cine_ei_available=getattr(self.service,'cine_ei_available',False))

    def _feature_rows(self, rows):
        # Sparse physical inspection cannot observe external package state.
        # Display its options without inventing a disabled/enabled result.
        rows = list(rows)
        if self.mode == 'physical':
            known = {row['id'] for row in rows}
            rows.extend(row for row in pending_rows(fl23_available=getattr(self.service,'fl23_available',False),
                names_available=getattr(self.service,'names_available',False),
                custom_sound_available=getattr(self.service,'custom_sound_available',False),
                cine_ei_available=getattr(self.service,'cine_ei_available',False)) if row['id'] not in known)
        return [dict(row, unlock_notice=MENU_CHECKS.get(row['id'], {}).get('unlock_notice'),
                     close_notice=(CLOSE_RULES[row['id']].instruction if row['id'] in CLOSE_RULES else None))
                for row in rows]

    def _require_selection_editable(self):
        if self.busy or self.phase != 'home' or not self.compatible:
            raise ValueError('请先完成只读检查并回到功能主页。')

    def _selectable_feature_ids(self, action):
        if action not in (None, 'unlock', 'close'):
            raise ValueError('未知功能操作方式。')
        ids = set(self._feature_ids())
        if action is None:
            return ids
        if action == 'unlock':
            return {row['id'] for row in self.features if row['id'] in ids
                    and (row.get('state') != 'enabled' or row.get('update_available'))}
        return {row['id'] for row in self.features if row['id'] in ids and row.get('state') != 'disabled'}

    def set_feature_selection(self, identifier, value, *, action=None):
        with self.lock:
            self._require_selection_editable()
            if identifier not in self._feature_ids() or type(value) is not bool:
                raise ValueError('无效功能选择。')
            eligible = self._selectable_feature_ids(action)
            if value and identifier not in eligible:
                raise ValueError('此功能的当前状态不适用于所选操作。')
            if value:
                self.selected_features.add(identifier)
            else:
                self.selected_features.discard(identifier)
            self.revision += 1
        return self.snapshot()

    def select_features(self, mode, *, action=None):
        with self.lock:
            self._require_selection_editable()
            ids = self._selectable_feature_ids(action)
            if mode == 'all':
                self.selected_features = set(ids)
            elif mode == 'none':
                self.selected_features = set()
            elif mode == 'missing':
                self.selected_features = {row['id'] for row in self.features
                                          if row['id'] in ids and (row.get('state') != 'enabled' or row.get('update_available'))}
            elif mode == 'enabled':
                self.selected_features = {row['id'] for row in self.features
                                          if row['id'] in ids and row.get('state') != 'disabled'}
            else:
                raise ValueError('未知功能选择模式。')
            self.revision += 1
        return self.snapshot()

    def reserve_update(self, identifier, reinstall_confirmation=None):
        """Target exactly one supported feature, preserving all other options."""
        with self.lock:
            self._require_selection_editable()
            if identifier not in ('fl23', 'ftp', 'creative_look_names', 'custom_shutter_sound', 'cine_ei'):
                raise ValueError('当前功能不支持独立更新。')
            row = next((r for r in self.features if r['id'] == identifier), {})
            if (row.get('state') != 'enabled' and not row.get('reinstallable')) or row.get('update_available') is not True:
                label = row.get('name', identifier)
                raise ValueError(f'当前没有可更新的旧版 {label}；请重新检查状态。')
            self.selected_features = {identifier}
            self.reserve('unlock', reinstall_confirmation=reinstall_confirmation)

    def reserve_fl23_update(self, reinstall_confirmation=None):
        return self.reserve_update('fl23', reinstall_confirmation)

    def reserve_ftp_update(self):
        return self.reserve_update('ftp')

    def _is_exposure_update_eligible(self):
        row = next((r for r in self.features if r['id'] == 'exposure'), {})
        return (row.get('state') == 'enabled' and row.get('base_state') == 'enabled'
                and row.get('update_available') is True
                and row.get('update_state') in ('available', 'incomplete'))

    def _require_exposure_update(self):
        if not self._is_exposure_update_eligible():
            raise ValueError('当前没有可更新的旧版灵活曝光；请重新检查状态。')

    def reserve_exposure_update(self):
        """Reserve only the additive exposure revision, never a reinstall."""
        with self.lock:
            self._require_selection_editable()
            self._require_exposure_update()
            selected = self.selected_features
            self.selected_features = {'exposure'}
            try:
                self.reserve('update_exposure')
            except BaseException:
                self.selected_features = selected
                raise

    def reserve_custom_sound_recovery(self):
        """Losslessly clear autoload lock markers while keeping all 10 custom audio slots."""
        with self.lock:
            self._require_selection_editable()
            if self.mode != 'physical' or not getattr(self.service, 'custom_sound_available', False):
                raise ValueError('当前模式不支持自定义快门声无损恢复。')
            cs = self.custom_sound or {}
            if cs.get('state') != 'error' or not cs.get('installable'):
                raise ValueError('当前自定义快门声状态不需要或不支持无损恢复；请先重新检查状态。')
            if cs.get('recoverable') is False:
                raise ValueError('当前为断电等待类状态，请先断开供电取出电池至少 10 秒，保持 USB 断开开机，待「电子快门声」显示槽位后再检查。')
            self.cancel.clear()
            self.inspect_summary = None
            self.operation_id = str(uuid.uuid4())
            self.busy = True
            self.reinstall_confirmation = None
            self.action = 'recover_custom_sound'
            self.backup_id = None
            self.phase = 'running'
            self.result = None
            self.revision += 1

    def end_session(self):
        with self.lock:
            if self.busy:
                raise ValueError('请等待当前操作结束。')
            if self.mode == 'physical':
                self.service.close_session()
            self.compatible = False
            self.features = []
            self.custom_sound = None
            self.inspect_summary = None
            self.result = None
            self.phase = self._preparation_phase()
            self.revision += 1
        return self.snapshot()

    def disconnect_camera(self):
        with self.lock:
            if self.mode != 'physical' or self.busy:
                raise ValueError('请等待当前相机操作结束。')
            try:
                cleanup = self.service.close_session(verify_msc=True)
            except Exception as exc:
                cleanup = dict(cleanup_status='unconfirmed',
                               cleanup_warning=str(exc) or '无法确认 USB 服务已退出。')
            self.camera_disconnect = cleanup
            self.confirmed.clear()
            self.compatible = False
            self.features = []
            self.custom_sound = None
            self.inspect_summary = None
            if self.phase != 'result' or not (self.result or {}).get('success'):
                self.phase = self._preparation_phase()
                self.result = None
            self.revision += 1
        return self.snapshot()

    def acknowledge_check(self):
        with self.lock:
            if self.busy or self.phase != 'home':
                raise ValueError('当前不能关闭检查结果。')
            self.inspect_summary = None
            self.revision += 1
        return self.snapshot()

    def _available_backups(self):
        # The desktop backup UI is hidden. Do not make ordinary connection
        # snapshots enumerate Documents (which may be offline/network-backed).
        # Explicit developer backup/restore commands still receive their list.
        if self.mode == 'physical' and self.action not in ('backup', 'restore'):
            return []
        try:
            rows = self.service.list_backups()
        except (OSError, ValueError):
            return []
        digest = self.service.profile.digest
        return [row for row in rows if row.get('profile_sha256') == digest]

    def reserve(self, action, backup_id=None, *, reinstall_confirmation=None):
        """Reserve on the transport thread before starting asynchronous work."""
        with self.lock:
            ready = assess(self.service.profile, self.confirmed, self.environment)['ready']
            if action not in ('inspect', 'unlock', 'close', 'backup', 'restore', 'update_exposure'):
                raise ValueError('未知操作；当前支持检查、解锁、关闭、功能状态备份与恢复。')
            if self.busy:
                raise ValueError('已有操作正在进行，不能重复启动。')
            if not self.checked or not ready or not self.notice_acknowledged:
                raise ValueError('请先阅读操作前须知，完成启动检查与相机准备。')
            if action != 'inspect' and not self.compatible:
                raise ValueError('请先完成只读兼容性检查。')
            if action in ('unlock', 'close', 'restore') and not self.selected_features:
                raise ValueError('请至少选择一个功能。')
            if action in ('unlock', 'close', 'restore') and not self.selected_features <= set(self._feature_ids()):
                raise ValueError('所选功能包含暂未开放的功能。')
            if (action == 'unlock' and reinstall_confirmation is None
                    and self.selected_features == {'exposure'}
                    and self._is_exposure_update_eligible()):
                action = 'update_exposure'
            if action == 'update_exposure':
                if self.selected_features != {'exposure'} or 'exposure' not in self._feature_ids():
                    raise ValueError('灵活曝光更新仅允许选择灵活曝光。')
                self._require_exposure_update()
            if action == 'restore':
                rows = self._available_backups()
                if not isinstance(backup_id, str) or not any(row['id'] == backup_id for row in rows):
                    raise ValueError('请选择一个本机功能状态备份。')
            elif backup_id is not None:
                raise ValueError('只有恢复操作可以选择备份。')
            from ..reinstallation import plan_reinstallation
            migration = plan_reinstallation(self.features, self.selected_features) if action == 'unlock' else None
            if migration and reinstall_confirmation != migration['confirmation']:
                raise ValueError('请先确认关闭旧版并重装，音频清理范围见确认弹窗。')
            if reinstall_confirmation and not migration:
                raise ValueError('重装计划已变化，请重新检查。')
            self.reinstall_confirmation = reinstall_confirmation
            self.cancel.clear()
            self.inspect_summary = None
            self.operation_id = str(uuid.uuid4())
            self.busy = True
            self.action = action
            self.backup_id = backup_id
            self.phase = 'running'
            self.result = None
            self.revision += 1

    def reserve_takeover(self, confirmation, confirmed):
        with self.lock:
            if (self.mode != 'physical' or self.busy or not self.result
                    or self.result.get('status') != 'connection-busy'
                    or not self.result.get('takeover', {}).get('available')
                    or confirmed is not True):
                raise ValueError('请先检查当前连接占用，并明确确认强制接管。')
            self.takeover_request = (confirmation, confirmed)
            self.operation_id = str(uuid.uuid4())
            self.busy = True
            self.action = 'takeover'
            self.phase = 'running'
            self.revision += 1

    def run_takeover(self, progress):
        with self.lock:
            if not self.busy or self.action != 'takeover':
                raise ValueError('没有已确认的连接接管操作。')
        self.takeover_manager.execute(*self.takeover_request, progress=progress)
        with self.lock:
            self.busy = self.compatible = self.device_access = self.write_attempted = False
            self.confirmed.clear()
            self.features = []
            self.custom_sound = None
            self.inspect_summary = None
            self.phase = 'result'
            self.result = dict(status='connection-released', title='连接占用已释放',
                detail='请重新准备并连接相机，应用会重新读取当前状态。', success=False,
                error='', simulation=False, device_access=False, write_attempted=False)
            self.revision += 1
        return self.snapshot()

    def _display_progress(self, message):
        if self.mode != 'simulation':
            return message
        if '检查完成：预计修改' in message:
            return '模拟目标与兼容性检查完成。'
        if '个扇区；' in message:
            return '正在应用所选功能模拟修改，执行前再次检查状态。'
        if '结构守卫' in message:
            return '正在检查模拟设备与已有功能。'
        if '写入及独立回读通过' in message:
            return '模拟操作与独立核验完成。'
        if '备份已保存' in message:
            return '模拟功能状态备份已保存。'
        if '备份恢复及独立回读通过' in message:
            return '模拟恢复与独立核验完成。'
        return message.replace('相机', '模拟设备')

    def run_reserved(self, progress=lambda _message: None):
        with self.lock:
            if not self.busy:
                raise ValueError('没有已预约的操作。')
            action, backup_id = self.action, self.backup_id
            features = (sorted(self.selected_features)
                        if action in ('unlock', 'close', 'restore', 'update_exposure') else None)
            rows_by_id = {row['id']: row for row in self.features}
            update_only = (action == 'unlock' and bool(features)
                           and all(rows_by_id.get(fid, {}).get('state') == 'enabled'
                                   and rows_by_id.get(fid, {}).get('update_available') is True
                                   for fid in features))

        def checkpoint(message):
            progress(self._display_progress(message))
            if self.cancel.is_set():
                raise KeyboardInterrupt()

        options = {}
        if getattr(self, 'reinstall_confirmation', None):
            options['reinstall_confirmation'] = self.reinstall_confirmation
        result = self.service.perform('update' if action == 'update_exposure' else action,
                                      checkpoint, backup_id=backup_id, features=features, **options)
        with self.lock:
            self.busy = False
            status = result['status']
            self.device_access = bool(result.get('device_access', self.mode == 'physical'))
            self.write_attempted = bool(result.get('write_attempted', False))
            if action == 'inspect' and status == 'inspected':
                self.compatible = result['plan']['compatible']
                if self.camera_disconnect is not None and self.compatible and self.service.connected:
                    self.camera_disconnect = None
                self.features = self._feature_rows(result['plan']['features'])
                if self.mode == 'simulation':
                    sim_enabled = self.scenario in ('enabled', 'close-active')
                    cs_row = next((r for r in self.features if r.get('id') == 'custom_shutter_sound'), None)
                    sim_state = cs_row.get('state', 'enabled' if sim_enabled else 'disabled') if cs_row else ('enabled' if sim_enabled else 'disabled')
                    self.custom_sound = dict(
                        id='custom_shutter_sound',
                        name='自定义快门声',
                        state=sim_state,
                        requires=['sound'],
                        available=False,
                        installable=False,
                        mode='simulation-enabled' if sim_state == 'enabled' else 'simulation-disabled',
                        reason=('演示模式已模拟十槽自定义快门声已解锁，可体验完整市场导入流程。'
                                if sim_state == 'enabled'
                                else '模拟设备尚未开启十槽自定义快门声；切换至“已解锁可恢复”或“关闭确认演示”场景可体验市场导入。'),
                    )
                else:
                    self.custom_sound = result.get('custom_sound') or dict(
                        id='custom_shutter_sound', name='自定义快门声', state='unknown',
                        requires=['sound'], available=False, installable=False, mode='unknown', reason='',
                    )
                self.selected_features = {row['id'] for row in self.features
                                          if row['id'] in self._feature_ids() and (row.get('state') != 'enabled' or row.get('update_available'))}
                self.inspect_summary = dict(
                    compatible=self.compatible,
                    read_sectors=result['plan'].get('read_sectors'),
                    read_bytes=result['plan'].get('read_bytes'),
                    features=[dict(id=row['id'], name=row['name'], state=row['state'])
                              for row in self.features])
                self.phase = 'home'
                self.result = None
            else:
                self.compatible = (status in ('completed', 'restored', 'no-op', 'backup-completed', 'settings-prepared')
                                   and result.get('verified', False))
                if action == 'backup':
                    self.features = self._feature_rows(result.get('features', result.get('plan', {}).get('features', [])))
                else:
                    self.features = self._feature_rows(result.get('final_features', result.get('plan', {}).get(
                        'features', []))) if self.compatible else []
                title, detail = self.result_labels.get(status, ('操作未完成', '请重新检查状态。'))
                if action == 'update_exposure' and status == 'completed':
                    title = '灵活曝光更新完成' if self.mode == 'physical' else '模拟灵活曝光更新完成'
                elif action == 'unlock' and status == 'completed' and update_only:
                    title = '功能更新完成' if self.mode == 'physical' else '模拟功能更新完成'
                if self.mode == 'physical' and action == 'inspect' and status == 'error':
                    hint = connection_recovery_hint(result.get('error') or '')
                    if hint:
                        title, detail = '相机连接未完成', hint
                checks = []
                if self.mode == 'physical' and action == 'inspect' and status == 'blocked':
                    checks = compatibility_checks(result.get('plan', {}))
                    if 'structure' in checks or 'target-content' in checks:
                        title = '已读取相机，固件兼容性检查未通过'
                    if checks:
                        detail = '。'.join(COMPATIBILITY_DETAILS[check] for check in checks)
                        detail += '。本次未写入。可上传诊断报告供排查。'
                if result.get('cancellation_deferred') is True:
                    detail += ' 取消请求已延后至当前功能包写入和独立核验结束处理，请核对本次结果。'
                if (result.get('close_preparation') or {}).get('completed'):
                    detail += ' 关闭前已确认的机身设置调整保持，具体项目见下方记录。'
                reinstallation = result.get('reinstallation')
                if reinstallation:
                    detail += ' 已按确认范围执行关闭与重装。请检查各阶段结果。'
                    if reinstallation.get('clears_audio') and any(c.get('action') == 'close' and c['result'].get('verified') for c in result.get('components', [])):
                        detail += ' 自定义声音槽已在关闭阶段清理，安装后请重新导入音频。'
                error = result.get('error', '')
                if self.mode == 'simulation':
                    error = error.replace('相机', '模拟设备')
                self.result = dict(status=status, title=title, detail=detail, success=self.compatible,
                                   error=error, simulation=self.mode == 'simulation',
                                   device_access=self.device_access, write_attempted=self.write_attempted,
                                   backup_path=result.get('backup_path', ''),
                                   backup_sha256=result.get('backup_sha256', ''),
                                   backup_id=result.get('backup_id', ''),
                                   cleanup_warning=result.get('cleanup_warning') or '',
                                   cleanup_status=result.get('cleanup_status'),
                                   verified=result.get('verified'),
                                   reinstalled=bool(reinstallation and result.get('verified')),
                                   audio_cleared=bool(reinstallation and reinstallation.get('clears_audio') and
                                       any(c.get('action') == 'close' and c['result'].get('verified') for c in result.get('components', []))),
                                   close_preparation=result.get('close_preparation'),
                                   aftercare=build_aftercare(action, result, features,
                                                             self.mode == 'simulation'))
                if checks:
                    self.result['compatibility_checks'] = checks
                if not self.compatible or action in ('unlock', 'close', 'recover_custom_sound', 'update_exposure'):
                    self.custom_sound = None
                if action in ('unlock', 'close', 'recover_custom_sound', 'update_exposure'):
                    # The result remains visible, but its inspection cannot
                    # authorize another operation after a camera power cycle.
                    self.compatible = False
                self.phase = 'result'
            if not self.compatible:
                self.confirmed.clear()
            self.revision += 1
            self.last_report = result
        return self.snapshot()

    def operate(self, action, progress=lambda _message: None, backup_id=None):
        self.reserve(action, backup_id)
        return self.run_reserved(progress)

    def home(self):
        with self.lock:
            if self.busy or not self.compatible:
                raise ValueError('请先重新检查%s状态。' % ('模拟' if self.mode == 'simulation' else '设备'))
            self.phase = 'home'
            self.revision += 1
        return self.snapshot()

    def snapshot(self):
        with self.lock:
            prepared = assess(self.service.profile, self.confirmed, self.environment)
            connected = self.service.backend.connected if self.mode == 'simulation' else self.service.connected
            backups = self._available_backups()
            from ..reinstallation import plan_reinstallation, ReinstallationStateError
            reinstall_error = None
            def migration(ids, *, record_error=False):
                nonlocal reinstall_error
                try:
                    return plan_reinstallation(self.features, ids)
                except ReinstallationStateError as exc:
                    if record_error:
                        reinstall_error = str(exc)
                    return None
                except ValueError:
                    return None
            reinstall = migration(self.selected_features, record_error=True) if self.compatible else None
            updates = {row['id']: migration([row['id']]) for row in self.features if row.get('update_available')}
            selectable = {action: self._selectable_feature_ids(action) for action in ('unlock', 'close')}
            def selection_visual(row, action):
                if row.get('available', True) is False:
                    return 'unavailable'
                if row['id'] in selectable[action]:
                    return 'selectable'
                if action == 'unlock' and row.get('state') == 'enabled':
                    return 'satisfied_enabled'
                return 'satisfied_disabled'
            return deepcopy(dict(api_version=API_VERSION, capabilities=protocol_capabilities(self.mode),
                operation_id=self.operation_id, core_version=CORE_VERSION,
                profile_sha256=self.service.profile.digest,
                adapter_set_sha256=self.service.adapter_set['digest'],
                capability_packages=package_versions(self.service.adapter_set),
                revision=self.revision, phase=self.phase, scenario=self.scenario,
                scenarios=[dict(id=key, name=name) for key, name in self.scenarios.items()],
                environment=self.environment, checked=self.checked, steps=prepared['steps'],
                notice=operation_notice(), notice_acknowledged=self.notice_acknowledged,
                ready=prepared['ready'] and self.notice_acknowledged, compatible=self.compatible, connected=connected,
                features=[dict(row, selected=row['id'] in self.selected_features,
                               selectable_actions=[action for action, ids in selectable.items() if row['id'] in ids],
                               selection_visuals={action: selection_visual(row, action) for action in ('unlock', 'close')},
                               requires=next((f.get('requires', []) for f in
                                   self._feature_definitions() if f['id'] == row['id']), []))
                          for row in self.features],
                reinstallation=reinstall, reinstallation_updates=updates,
                reinstallation_error=reinstall_error,
                custom_sound=self.custom_sound,
                camera_disconnect=self.camera_disconnect,
                inspect_summary=self.inspect_summary,
                backups=backups, backup_dir=str(self.service.backup_dir),
                busy=self.busy, action=self.action, result=self.result,
                simulation=self.mode == 'simulation', device_access=self.device_access,
                write_attempted=self.write_attempted))

    def _preparation_phase(self):
        return 'preparation' if self.checked and self.environment['ready'] and self.notice_acknowledged else 'notice'
