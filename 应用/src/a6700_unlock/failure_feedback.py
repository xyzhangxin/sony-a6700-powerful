"""Allowlisted host failure reports. No device access and no raw log attachment."""
import io
import json
import platform
import re
import sys
import uuid
import time
import zipfile
from .host_diagnostics import host_events, host_runtime, usb_error_category
from .diagnostic_records import FEATURES, PACKAGE_REQUEST_LIMIT, custom_sound_runtime_summary, feature_rows

FAILURES = {
    'error', 'blocked', 'rejected', 'uncertain', 'verification-failed',
    'recovery-required', 'rolled-back', 'partial', 'connection-busy',
    'close-preparation-required', 'close-preparation-uncertain',
}
ACTIONS = {'inspect', 'unlock', 'close', 'update_fl23', 'update_ftp', 'recover_custom_sound', 'restore'}
CHECK_IDS = {'python', 'platform', 'pyusb', 'capture-compiler', 'libusb', 'payload-integrity'}
SUPERBLOCK_DIFFERENCES = {'magic_mismatch', 'runtime_fields_only', 'other_fields_changed'}
PACKAGE_PHASES = {
    'preflight': 'inspect', 'startup_pause': 'execute', 'carrier_replace': 'execute',
    'sound_menu': 'execute', 'cp_update': 'execute', 'startup_commit': 'execute',
    'carrier_clear': 'execute', 'clear_sound_lock': 'execute', 'final_verify': 'verify',
}
PACKAGE_REQUESTS = frozenset((
    'prepare_service', 'restore_service', 'reader', 'writer', 'menu_read', 'menu_write',
    'carrier_probe', 'carrier_read', 'carrier_begin', 'carrier_chunk', 'carrier_commit',
    'carrier_audit', 'carrier_clear', 'carrier_other', 'cp_read', 'cp_write', 'cp_save',
    'read_selection', 'read_ap_setting', 'csnd-wipe', 'csnd-clear-pending',
))
TRANSPORT_STAGES = frozenset((
    'mount_service', 'save_service_files', 'configuration', 'execute', 'fetch_reply',
    'restore_alias', 'restore_files', 'restore_readback', 'cp_read_terminator',
))
MENU_PARTS = frozenset(('part-01-append', 'part-02-size', 'part-03-index',
                        'part-04-prepare', 'part-05-lookup', 'part-06-publish'))
REPLY_STATES = {'not_observed': 'unknown', 'received': 'observed', 'accepted': 'observed',
                'rejected': 'failed', 'invalid': 'failed'}
COMPATIBILITY_DETAILS = {
    'structure': '相机固件结构与本版本的适配记录不一致',
    'target-content': '相机功能所在区域的内容与本版本的适配记录不一致',
    'unknown-feature-state': '发现本版本无法识别的功能状态',
    'feature-dependency': '功能依赖状态不符合预期',
}
STAGES = (
    ('首次连接需要准备 WinUSB', 'host_driver_prepare', 'connect'),
    ('正在寻找唯一的 MSC 相机', 'find_msc', 'connect'),
    ('第一次 USB 认证', 'authenticate_msc', 'connect'),
    ('等待相机进入服务模式', 'wait_service', 'connect'),
    ('第二次 USB 认证', 'authenticate_service', 'connect'),
    ('确认相机服务响应', 'confirm_service', 'connect'),
    ('正在认证相机 USB 服务模式', 'authenticate', 'connect'),
    ('正在准备相机服务暂存目录', 'mount', 'connect'),
    ('正在挂载', 'mount', 'connect'),
    ('首次接管需要 macOS 授权', 'request_macos_authorization', 'connect'),
    ('请在 macOS 弹窗授权接管 USB', 'request_macos_authorization', 'connect'),
    ('正在使用本机已授权的接管组件', 'claim_interface', 'connect'),
    ('正在使用本机已安装的固定接管组件', 'claim_interface', 'connect'),
    ('正在接管相机 MSC 接口', 'claim_interface', 'connect'),
    ('正在检查关闭前', 'check_settings', 'prepare_settings'),
    ('正在读取', 'read_targets', 'inspect'),
    ('检查完成：预计修改', 'plan_ready', 'plan'),
    ('正在执行所选功能', 'write_targets', 'execute'),
    ('正在从备份恢复', 'restore_targets', 'execute'),
    ('正在分段安装', 'install_package', 'execute'),
    ('正在安装所选创意外观', 'install_package', 'execute'),
    ('正在更新 FL2／FL3', 'update_package', 'execute'),
    ('正在提交', 'commit_package', 'execute'),
    ('正在独立回读', 'readback', 'verify'),
    ('写入及独立回读通过', 'readback_passed', 'verify'),
    ('FL2／FL3 写入及独立回读通过', 'readback_passed', 'verify'),
    ('正在退出', 'release_service', 'exit'),
)


def compatibility_checks(plan):
    """Reduce local plan issues to categories safe for display and feedback."""
    categories = set()
    for issue in plan.get('issues', ()):
        kind = issue.get('kind')
        if kind == 'sector-guard-mismatch':
            categories.add('target-content' if issue.get('role') == 'target' else 'structure')
        elif kind == 'unknown-field':
            categories.add('unknown-feature-state')
        elif kind == 'feature-requirement':
            categories.add('feature-dependency')
    return [category for category in COMPATIBILITY_DETAILS if category in categories]


def safe_close_preparation(value):
    """Fixed setting enums only: never copy reason text, paths or FTP secrets."""
    from .close_preparation import RULES
    if not isinstance(value, dict):
        return None
    statuses = {'checking', 'required', 'planned', 'ready', 'uncertain', 'cancelled', 'restart-required'}
    if value.get('status') not in statuses:
        return None
    result = {'status': value['status']}
    for key in ('ready', 'settings_write_attempted', 'settings_verified', 'restart_required'):
        if type(value.get(key)) is bool:
            result[key] = value[key]
    for key in ('planned', 'completed'):
        result[key] = [f for f in value.get(key, ())[:len(RULES)] if isinstance(f, str) and f in RULES]
    checks = []
    reasons = {'observer_unavailable', 'unknown_value', 'camera_not_idle', 'unverified',
               'recall_active', 'saved_mismatch', 'ftp_release_unknown', 'automatic_reset_unavailable',
               'ftp_keys_bound','ftp_keys_unknown'}
    for row in value.get('checks', ())[:len(RULES)]:
        if not isinstance(row, dict) or row.get('id') not in RULES or row.get('status') not in {'unknown', 'blocked', 'safe', 'needs-reset'}:
            continue
        rule = RULES[row['id']]
        item = {'id': row['id'], 'status': row['status']}
        for key in ('current', 'saved', 'target'):
            if row.get(key) in rule.safe + rule.active:
                item[key] = row[key]
        if type(row.get('automatic')) is bool:
            item['automatic'] = row['automatic']
        if row.get('reason_code') in reasons:
            item['reason_code'] = row['reason_code']
        checks.append(item)
    result['checks'] = checks
    observation = value.get('observation')
    if isinstance(observation, dict) and observation.get('reason') in {'reply_length', 'reply_identity', 'native_rejected',
                                                                    'saved_read_invalid','model_saved_mismatch','choice_changed'}:
        result['observation'] = {'reason': observation['reason']}
        code = observation.get('native_status')
        if observation['reason'] == 'native_rejected' and type(code) is int and 0 <= code <= 0xffffffff:
            result['observation']['native_status'] = code
    return result


class FailureTrace:
    """Record fixed stage IDs only; progress text never enters a report."""
    def __init__(self):
        self.identity = None
        self.events = []
        self.started = 0

    def begin(self, identity, snapshot=None):
        self.identity, self.events, self.started = identity, [], time.monotonic()
        snapshot = snapshot or {}
        if sys.platform == 'darwin':
            os_version = platform.mac_ver()[0]
            if re.fullmatch(r'\d{1,4}(?:\.\d{1,4}){1,3}', os_version):
                self.add('macos_' + os_version, 'environment', 'observed')
        elif sys.platform == 'win32':
            os_version = platform.win32_ver()[1]
            if re.fullmatch(r'[0-9]{1,5}(?:\.[0-9]{1,5}){2,3}', os_version):
                self.add('windows_' + os_version, 'environment', 'observed')
        for check in snapshot.get('environment', {}).get('checks', []):
            if check.get('id') in CHECK_IDS and type(check.get('ok')) is bool:
                self.add('check_' + check['id'], 'environment', 'passed' if check['ok'] else 'failed')
        if snapshot.get('ready') is True:
            self.add('camera_preparation', 'preparation', 'user_confirmed', source='user')
        if snapshot.get('action') not in ('inspect', None):
            for feature in snapshot.get('features', []):
                if feature.get('id') in FEATURES and feature.get('selected') is True:
                    self.add('selected_feature', 'plan', 'user_confirmed', source='user', feature_id=feature['id'])

    def add(self, step, phase, status, **fields):
        fields.setdefault('source', 'core')
        elapsed = min(86400000, max(0, int((time.monotonic() - self.started) * 1000)))
        self.events.append(dict(step_id=step, phase=phase, status=status, elapsed_ms=elapsed, **fields))

    def progress(self, message):
        for marker, step, phase in STAGES:
            if message.startswith(marker):
                if len(self.events) < 64 and (not self.events or self.events[-1]['step_id'] != step):
                    self.add(step, phase, 'passed' if step in ('readback_passed', 'plan_ready') else 'started')
                return

    def report(self, snapshot, outcome=None, host_evidence=None):
        result = operation_failure(snapshot)
        if result and self.identity == snapshot.get('operation_id'):
            result['events'] = list(self.events)
            if self.events and self.events[-1]['status'] in ('started', 'passed') and self.events[-1]['phase'] != 'environment':
                result['stage_id'] = self.events[-1]['phase']
            elapsed = min(86400000, max(0, int((time.monotonic() - self.started) * 1000)))
            summary = snapshot['result']
            preparation = safe_close_preparation((outcome or {}).get('close_preparation'))
            if preparation and preparation.get('ready') is False:
                result['stage_id'] = 'prepare_settings'
                for row in preparation['checks']:
                    if row.get('reason_code'):
                        result['events'].append(dict(step_id='close_' + row['reason_code'], feature_id=row['id'],
                            phase='prepare_settings', status='failed', source='core', elapsed_ms=elapsed))
                observation = preparation.get('observation') or {}
                if observation:
                    result['events'].append(dict(step_id='close_observer_' + observation['reason'] +
                        ('_' + str(observation['native_status']) if 'native_status' in observation else ''),
                        phase='prepare_settings', status='failed', source='core', elapsed_ms=elapsed))
            flags = (('write_attempted', 'execute'), ('settings_write_attempted', 'prepare_settings'),
                     ('verified', 'verify'), ('rolled_back', 'verify'))
            for field, phase in flags:
                value = (outcome or {}).get(field, summary.get(field))
                if type(value) is bool:
                    step = field + ('_yes' if value else '_no')
                    result['events'].append(dict(step_id=step, phase=phase, status='observed', source='core', elapsed_ms=elapsed))
                elif field == 'write_attempted' and outcome is not None and field in outcome:
                    result['events'].append(dict(step_id='write_attempted_unknown', phase=phase, status='unknown',
                                                 source='core', elapsed_ms=elapsed))
            categories = summary.get('compatibility_checks', ())
            for category in COMPATIBILITY_DETAILS:
                if category in categories:
                    result['stage_id'] = 'inspect'
                    result['events'].append(dict(step_id='compatibility_' + category,
                                                 phase='inspect', status='failed',
                                                 source='core', elapsed_ms=elapsed))
            plan = (outcome or {}).get('plan')
            if isinstance(plan, dict):
                checks = (issue for issue in plan.get('issues', ())
                          if issue.get('kind') == 'sector-guard-mismatch')
                for count, issue in enumerate(checks):
                    if count == 16:
                        result['events'].append(dict(step_id='check_mismatch_more', phase='inspect',
                                                     status='observed', source='core', elapsed_ms=elapsed))
                        break
                    index, role = issue.get('index'), issue.get('role')
                    if valid_check_index(index) and role in ('guard', 'target'):
                        result['events'].append(dict(step_id=f'check_{role}_{index}', phase='inspect',
                                                     status='failed', source='core', elapsed_ms=elapsed))
                    difference = issue.get('superblock_difference')
                    if difference in SUPERBLOCK_DIFFERENCES:
                        result['events'].append(dict(step_id='superblock_' + difference, phase='inspect',
                                                     status='observed', source='core', elapsed_ms=elapsed))
                    if issue.get('known_ftp_variant') is True and valid_check_index(index):
                        result['events'].append(dict(step_id=f'check_known_ftp_variant_{index}', phase='inspect',
                                                     status='observed', source='core', elapsed_ms=elapsed))
            cleanup = (outcome or {}).get('cleanup_status') or summary.get('cleanup_status')
            if cleanup in ('stop-sent', 'msc-observed', 'unconfirmed'):
                result['events'].append(dict(step_id='exit_' + cleanup, phase='exit',
                                             status='unknown' if cleanup == 'unconfirmed' else 'observed', source='core', elapsed_ms=elapsed))
            if snapshot.get('action') == 'inspect' and summary.get('status') == 'blocked' and not categories:
                child = (outcome or {}).get('fl23_inspection') or {}
                if child.get('status') in FAILURES:
                    result['events'].append(dict(step_id='inspection_package_check_failed', phase='inspect',
                        status='failed', source='core', elapsed_ms=elapsed))
                    code = failure_error_code('error', str(child.get('error') or ''))
                    if not compatibility_checks(child.get('plan') or {}):
                        result['error_code'] = code
                    result['stage_id'] = 'inspect'
                elif not isinstance(plan, dict) or not plan.get('issues'):
                    message = str(summary.get('error') or '')
                    result['error_code'] = failure_error_code('error', message)
                    result['events'].append(dict(step_id='inspection_block_reason_unavailable', phase='inspect',
                        status='unknown', source='core', elapsed_ms=elapsed))
            for _, child in reversed(package_subtransactions(outcome or {})):
                if child.get('status') in FAILURES and child.get('transaction_phase') in PACKAGE_PHASES:
                    from .diagnostic_records import package_observation_summary
                    observation = package_observation_summary(child.get('package_observation')) or {}
                    for layer in ('startup','cp','native_fl23','names_state','custom_sound_state','menu_state'):
                        if layer in observation:
                            result['events'].append(dict(step_id='package_'+layer+'_'+observation[layer],
                                phase='inspect', status='observed', source='core', elapsed_ms=elapsed))
                    phase = PACKAGE_PHASES[child['transaction_phase']]
                    tail = safe_request_steps(child)
                    last = tail[-1] if tail else None
                    if last and last['operation'] == 'restore_service' and last['reply'] != 'accepted':
                        phase = 'exit'
                    result['stage_id'] = phase
                    if last and last['operation'] == 'restore_service' and last['reply'] == 'accepted':
                        last = tail[-2] if len(tail) > 1 else None
                    if last:
                        step_id = f"package_{last['phase']}_{last['operation']}"
                        if last.get('transport_stage'):
                            step_id += '_' + last['transport_stage']
                        step_id += '_' + last['reply']
                        result['events'].append(dict(step_id=step_id, phase=phase,
                                                     status=REPLY_STATES[last['reply']],
                                                     source='core', elapsed_ms=elapsed))
                    break
            if host_evidence:
                from .setting_diagnostics import safe_setting_transaction
                host_evidence = dict(host_evidence)
                if 'setting_transactions' in host_evidence:
                    raw_rows = host_evidence['setting_transactions']
                    host_evidence['setting_transactions'] = [clean for row in (raw_rows[-8:] if isinstance(raw_rows, list) else [])
                                                            if (clean := safe_setting_transaction(row)) is not None]
                result['host_connection'] = dict(host_evidence, runtime=host_runtime())
                result['events'].extend(host_events(host_evidence, result['stage_id'], elapsed))
                if result['error_code'] == 'unknown':
                    result['error_code'] = usb_error_category(host_evidence)
            reason = host_failure_reason(summary.get('error') or summary.get('detail') or '')
            if reason:
                result['events'].append(dict(step_id=reason, phase='connect', status='failed',
                                             source='core', elapsed_ms=elapsed))
            result['events'].append(dict(step_id='operation_result', phase=result['stage_id'],
                                         status='failed', source='core', elapsed_ms=elapsed))
        return result


def host_failure_reason(message):
    markers = (
        ('管理员授权超时', 'host_authorization_timeout'), ('管理员授权已取消', 'host_authorization_cancelled'),
        ('本机授权接管组件连接中断', 'host_helper_disconnected'), ('Windows USB 设备列表读取失败', 'host_inventory_failed'),
        ('多台 Sony MSC', 'host_multiple_msc'), ('multiple Sony MSC', 'host_multiple_msc'),
        ('WinUSB 绑定未获确认', 'host_driver_binding_unconfirmed'), ('WinUSB 准备程序返回', 'host_driver_installer_failed'),
    )
    return next((reason for marker, reason in markers if marker in message), None)


def failure_error_code(status, message):
    if status == 'connection-busy':
        return 'device_busy'
    if status in ('blocked', 'rejected'):
        return 'guard_mismatch'
    if status == 'verification-failed':
        return 'readback_failed'
    if 'macOS 管理员授权已取消' in message:
        return 'cancelled'
    if '本机授权接管组件连接中断' in message or 'Windows USB 设备列表读取失败' in message:
        return 'internal_error'
    if re.search(r'LIBUSB_ERROR_NO_DEVICE|no such device', message, re.I):
        return 'usb_disconnected'
    if re.search(r'LIBUSB_ERROR_BUSY|resource busy', message, re.I):
        return 'device_busy'
    if re.search(r'timeout|timed out|超时', message, re.I):
        return 'usb_timeout'
    if re.search(r'need exactly one Sony MSC camera|未找到唯一 Sony MSC 相机', message, re.I):
        return 'device_missing'
    if re.search(r'permission|access denied|权限|授权', message, re.I):
        return 'permission_denied'
    if re.search(r'no Sony|未发现|未找到|没有找到', message, re.I):
        return 'device_missing'
    return 'unknown'


def operation_failure(snapshot):
    result = snapshot.get('result') or {}
    if snapshot.get('simulation') or snapshot.get('busy'):
        return None
    if snapshot.get('action') not in ACTIONS or result.get('status') not in FAILURES:
        return None
    operation_id = str(uuid.UUID(snapshot['operation_id']))
    message = str(result.get('error') or result.get('detail') or '')
    code = failure_error_code(result['status'], message)
    status_code = re.search(r'状态[：:]\s*([0-9a-fA-F]{8})(?![0-9a-fA-F])', message)
    transaction = {
        'verification-failed': 'error', 'recovery-required': 'uncertain',
        'connection-busy': 'blocked', 'rejected': 'blocked',
        'close-preparation-required': 'blocked',
        'close-preparation-uncertain': 'uncertain', 'rolled-back': 'rolled_back',
    }.get(result['status'], result['status'])
    report = dict(
        status='operation_failure', mode='operation_failure',
        operation_id=operation_id, action=snapshot['action'],
        transaction_status=transaction, error_code=code,
        stage_id='connect' if snapshot['action'] == 'inspect' else 'verify' if code == 'readback_failed' else 'execute',
        camera_status_code=status_code.group(1).lower() if status_code else None,
        events=[],
    )
    digest = snapshot.get('adapter_set_sha256')
    if isinstance(digest, str) and re.fullmatch(r'[0-9a-f]{64}', digest):
        report['package_set_sha256'] = digest
    return report


def valid_check_index(value):
    return type(value) is int and 0 <= value <= 65535


def package_subtransactions(outcome):
    """Take only the current result and its known, directly linked stages."""
    stages = [(name, outcome.get(name)) for name in
              ('package_unlock_preflight', 'package_close_preflight', 'fl23_inspection', 'ordinary_close_preflight')]
    for component in outcome.get('components', ())[:8]:
        if component.get('name') in ('ordinary', 'fl23'):
            stages.append((component['name'], component.get('result')))
        elif component.get('action') in ('close', 'unlock'):
            stages.append(('reinstall_' + component['action'], component.get('result')))
    if 'transaction_phase' in outcome:
        stages.append(('fl23', outcome))
    return [(name, child) for name, child in stages if isinstance(child, dict)]


def safe_request_steps(child):
    output = []
    for row in child.get('request_steps', ())[-PACKAGE_REQUEST_LIMIT:]:
        if (not isinstance(row, dict) or row.get('phase') not in PACKAGE_PHASES
                or row.get('operation') not in PACKAGE_REQUESTS
                or row.get('request') not in ('not_attempted', 'attempted')
                or row.get('reply') not in REPLY_STATES or not valid_check_index(row.get('sequence'))):
            continue
        step = {key: row[key] for key in ('sequence', 'phase', 'operation', 'request', 'reply')}
        for key in ('local_sequence', 'chunk_index', 'parameter_index'):
            if valid_check_index(row.get(key)):
                step[key] = row[key]
        code = row.get('native_status')
        if type(code) is int and 0 <= code <= 0xffffffff:
            step['native_status'] = code
        if row.get('menu_part') in MENU_PARTS:
            step['menu_part'] = row['menu_part']
        if row.get('transport_stage') in TRANSPORT_STAGES:
            step['transport_stage'] = row['transport_stage']
        output.append(step)
    return output


def subtransaction_files(outcome):
    files = {}
    for index, (name, child) in enumerate(package_subtransactions(outcome), 1):
        prefix = f'subtransactions/{index:02d}-{name}'
        result = {}
        if child.get('action') in ACTIONS | {'recover-custom-sound', 'update'}:
            result['action'] = child['action']
        status = child.get('status')
        if status in FAILURES | {'inspected', 'completed', 'no-op', 'dry-run', 'settings-prepared'}:
            result['status'] = status
            if status in FAILURES:
                result['error_code'] = failure_error_code(status, str(child.get('error') or ''))
        for key in ('write_attempted', 'settings_write_attempted', 'verified', 'service_restore_verified',
                    'rolled_back', 'restart_required', 'package_updated'):
            if type(child.get(key)) is bool:
                result[key] = child[key]
        if child.get('transaction_phase') in PACKAGE_PHASES:
            result['transaction_phase'] = child['transaction_phase']
        plan = child.get('plan') or {}
        checks = compatibility_checks(plan)
        if checks:
            result['compatibility_checks'] = checks
        from .diagnostic_records import safe_fl23_transaction_failure, package_observation_summary
        failure = safe_fl23_transaction_failure(child.get('transaction_failure'))
        if failure is not None:
            result['fl23_transaction_failure'] = failure
        observation = package_observation_summary(child.get('package_observation'))
        if observation is not None:
            result['package_observation'] = observation
        result['observed_features'] = feature_rows(plan.get('features'))
        result['final_features'] = feature_rows(child.get('final_features'))
        files[prefix + '/result.json'] = result
        intent = child.get('write_intent')
        if isinstance(intent, dict):
            safe = {}
            if intent.get('action') in ('unlock', 'close', 'recover-custom-sound'):
                safe['action'] = intent['action']
            for key, limit in (('before_flags', 7), ('after_flags', 7), ('installed_revision', 255),
                               ('target_revision', 255), ('changed_bytes', 1048576)):
                value = intent.get(key)
                if type(value) is int and 0 <= value <= limit:
                    safe[key] = value
            if type(intent.get('package_update')) is bool:
                safe['package_update'] = intent['package_update']
            selected = intent.get('selected_features', ())
            safe['selected_features'] = sorted({f for f in selected if isinstance(f, str) and f in FEATURES})
            files[prefix + '/write-intent.json'] = safe
        steps = safe_request_steps(child)
        if steps:
            files[prefix + '/requests.json'] = {'steps': steps}
    return files


def failure_details(report, outcome, snapshot, known_edits=()):
    """Use the same allowlist for the ZIP and the desktop's offline export."""
    outcome = outcome or {}
    result = {key: report[key] for key in ('operation_id', 'action', 'error_code', 'events')}
    result.update(status=report['transaction_status'], stage=report['stage_id'])
    if report.get('host_connection'):
        result['host_connection'] = report['host_connection']
    if report.get('camera_status_code'):
        result['camera_status_code'] = report['camera_status_code']
    preparation = safe_close_preparation(outcome.get('close_preparation'))
    if preparation is not None:
        result['close_preparation'] = preparation
    for key in ('write_attempted', 'settings_write_attempted', 'verified', 'rolled_back'):
        value = outcome.get(key, (snapshot.get('result') or {}).get(key))
        if type(value) is bool:
            result[key] = value
    cleanup = outcome.get('cleanup_status')
    if cleanup in ('stop-sent', 'msc-observed', 'unconfirmed'):
        result['cleanup_status'] = cleanup
    for key in ('selected_features', 'completed_features', 'remaining_features'):
        value = outcome.get(key, (outcome.get('plan') or {}).get(key))
        if isinstance(value, list):
            result[key] = sorted({item for item in value if isinstance(item, str) and item in FEATURES})
    if report.get('package_set_sha256'):
        result['adapter_set_sha256'] = report['package_set_sha256']
    fl23_inspection = outcome.get('fl23_inspection')
    runtime_source = (fl23_inspection.get('custom_sound_runtime')
                      if isinstance(fl23_inspection, dict) else None)
    if runtime_source is None and isinstance(outcome.get('custom_sound'), dict):
        custom_row = outcome['custom_sound']
        if isinstance(custom_row.get('diagnostic'), dict):
            runtime_source = dict(status=custom_row.get('state'),
                                  native_status=custom_row['diagnostic'].get('native_status'),
                                  diagnostic=custom_row['diagnostic'])
    runtime_summary = custom_sound_runtime_summary(runtime_source)
    if runtime_summary is not None:
        result['custom_sound_runtime'] = runtime_summary

    from .diagnostic_records import safe_fl23_transaction_failure
    candidate = outcome.get('transaction_failure')
    if candidate is None and isinstance(fl23_inspection, dict):
        candidate = fl23_inspection.get('transaction_failure')
    failure = safe_fl23_transaction_failure(candidate)
    if failure is not None:
        result['fl23_transaction_failure'] = failure

    files = {'result.json': result}
    plan = outcome.get('plan')
    if isinstance(plan, dict):
        issues = []
        for row in plan.get('issues', [])[:512]:
            kind = row.get('kind')
            if kind == 'sector-guard-mismatch' and row.get('role') in ('guard', 'target'):
                issue = {'kind': kind, 'role': row['role']}
                if valid_check_index(row.get('index')):
                    issue['check_index'] = row['index']
                difference = row.get('superblock_difference')
                if difference in SUPERBLOCK_DIFFERENCES:
                    issue['superblock_difference'] = difference
                if row.get('known_ftp_variant') is True:
                    issue['known_ftp_variant'] = True
                issues.append(issue)
            elif kind == 'unknown-field':
                issue = {'kind': kind}
                edit = row.get('edit_id')
                if isinstance(edit, str) and edit in known_edits:
                    issue['check_id'] = edit
                issues.append(issue)
            elif kind == 'feature-requirement':
                issue = {'kind': kind}
                for key in ('feature', 'requires'):
                    value = row.get(key)
                    if isinstance(value, str) and value in FEATURES:
                        issue[key] = value
                issues.append(issue)
        safe_plan = dict(issues=issues, features=feature_rows(plan.get('features')))
        for key in ('read_sectors', 'read_bytes'):
            count = plan.get(key)
            if type(count) is int and 0 <= count <= 2**32:
                safe_plan[key] = count
        if isinstance(plan.get('issues'), list):
            safe_plan['issue_count'] = len(plan['issues'])
        if type(plan.get('compatible')) is bool:
            safe_plan['compatible'] = plan['compatible']
        # The adapter and profile digests identify shipped definitions, rather
        # than hashing unknown camera contents into a support report.
        profile = plan.get('profile_sha256')
        if isinstance(profile, str) and re.fullmatch(r'[0-9a-f]{64}', profile):
            safe_plan['profile_sha256'] = profile
        recognized = plan.get('guard_compatibility', [])
        known_indices = sorted({row['index'] for row in recognized
                                if valid_check_index(row.get('index'))})
        if known_indices:
            safe_plan['recognized_guard_indices'] = known_indices
        files['plan.json'] = safe_plan
    files.update(subtransaction_files(outcome))
    return files


def build_failure_archive(report, files):
    """Make the failure ZIP from this operation's allowlisted data."""
    manifest = dict(schema_version=1, kind='operation-failure-diagnostics',
                    operation_id=report['operation_id'], files=list(files))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, data in {'report.json': manifest, **files}.items():
            # A fixed ZIP timestamp keeps retry bytes and their digest stable.
            archive.writestr(zipfile.ZipInfo(name), json.dumps(data, ensure_ascii=False, separators=(',', ':')))
    return buffer.getvalue()
