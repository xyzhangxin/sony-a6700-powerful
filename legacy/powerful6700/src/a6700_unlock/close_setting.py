"""Fixed native setting reset, independently observed before/after every call."""
import hashlib
from importlib.resources import files
import json
import secrets
import struct
import time

from .close_state import SETTINGS,read_close_state
from .device_protocol import DeviceError
from .desktop.aftercare import FL23_STARTUP_NOTICE
from .setting_diagnostics import observe_setting_transaction

TARGETS={'ftp':'off','sound':'on','shutter':'off','exposure':'pasm','cine_ei':'off'}
ORDER=('ftp','sound','shutter','exposure','cine_ei')
# Reviewed kind-76 implementations with the same pre-setter refusal contract.
# Keep this explicit: an unknown payload must not authorize recovery.
REFUSAL_PAYLOADS = frozenset((
    'dce5f2e0102a48012b0c3d71977ea7e9d0fe537984c1cab45261100f878b4a26',
    'bc11a2db16872a365246f8f36acbe4cb966141a81de5595e595c15e83da51ab7',
    '7f756300094568c554efe8f5227128bb23e667179ada42eed70507c30e1131f3',
))


class SettingRestartRequired(DeviceError):
    pass


RESTART_MESSAGE=('FTP已关闭并保存，传输及存储卡访问已停止，但网络退出尚未完成。'
                 '请正常关机、断开USB和外接供电、取出电池，等待10秒后重新开机，再连接检查；不会重复关闭FTP。'
                 +FL23_STARTUP_NOTICE)


def setting_assets():
    root=files('a6700_unlock');data=root.joinpath('data/native')
    try:
        m=json.loads(data.joinpath('close-setting.json').read_text(encoding='utf-8'))
        names={'close-setting-source.c','close-setting.c','close-setting-profile.h',
               'close-state-profile.h','close-state-sha256.h'}
        if (m.get('schema')!=1 or m.get('kind')!=76 or m.get('model')!='ILCE-6700' or
                m.get('firmware')!='2.00' or set(m.get('sources',{}))!=names or
                m.get('targets')!=TARGETS):raise DeviceError('自动复位组件清单不匹配')
        for name,digest in m['sources'].items():
            if hashlib.sha256(data.joinpath(name).read_bytes()).hexdigest()!=digest:
                raise DeviceError('自动复位组件来源校验失败')
        for name in ('close_state.c','close_setting.c'):
            raw=root.joinpath('native/'+name).read_bytes()
            if hashlib.sha256(raw).hexdigest()!=m['native_sources'][name]:
                raise DeviceError('自动复位组件尚未按当前源码重建')
        binary=data.joinpath('close-setting.elf').read_bytes()
        if len(binary)>1048572 or hashlib.sha256(binary).hexdigest()!=m['payload_sha256']:
            raise DeviceError('自动复位组件二进制校验失败')
        return binary,m
    except (OSError,KeyError,ValueError) as exc:
        raise DeviceError('自动复位组件缺失或损坏') from exc


def setting_request(feature,before,nonce):
    if feature not in TARGETS or before not in SETTINGS[feature][3]:raise DeviceError('未知复位请求')
    old=SETTINGS[feature][3].index(before)
    if old not in ((0,),(1,2),(0,),(1,),(2,3))[ORDER.index(feature)]:raise DeviceError('只允许已验证的开启到默认状态复位')
    if len(nonce)!=16:raise DeviceError('复位请求标识不正确')
    return struct.pack('<4sI16sIIII',b'A67P',1,nonce,76,ORDER.index(feature)+1,old,1024)


def parse_setting_reply(raw,cfg):
    if len(raw)!=1068:raise DeviceError('自动复位回复长度不符，执行状态待核对')
    header=struct.unpack_from('<4sI16sIIQI',raw)
    expected=(b'A67B',1,cfg[8:24],0,76,int.from_bytes(cfg[28:36],'little'),1024)
    if header!=expected:raise DeviceError('自动复位未获得成功回复，已停止后续修改')
    if struct.unpack_from('<2Q',raw,44+20*8)!=(1,1) or any(raw[44+22*8:300]):
        raise DeviceError('原生设置调用未确认返回')


def _returned_setting(run):
    """Only a returned native call with restored service permits observation."""
    try:
        r=json.loads((run/'result.json').read_text(encoding='utf-8'))
        cfg=(run/'request.bin').read_bytes()
        intent=json.loads((run/'intent.json').read_text(encoding='utf-8'))
        if not isinstance(r, dict) or not isinstance(intent, dict):return False
        if (r.get('service_restore_verified') is not True or
                hashlib.sha256(cfg).hexdigest()!=intent['request_sha256']):return False
        parse_setting_reply((run/'reply.bin').read_bytes(),cfg)
        return True
    except (OSError,KeyError,ValueError,DeviceError,struct.error):return False


def _not_applied_setting(run, *, require_restore=True):
    """Prove a reviewed payload refused BEFORE entering any setting setter.

    This is not successful reset verification and needs no camera access.
    Missing replies, unknown payloads and entered setters remain blocked.
    """
    from .setting_diagnostics import _read
    try:
        data = {}
        for name in ('intent', 'result', 'request', 'reply'):
            binary = name in ('request', 'reply')
            state, value = _read(run/(name + ('.bin' if binary else '.json')),
                                 1068 if binary else 128 * 1024, parse=not binary)
            if state != 'present': return False
            data[name] = value if binary else value[0]
        intent, result, cfg, raw = (data[k] for k in ('intent', 'result', 'request', 'reply'))
        if (intent.get('payload_sha256') not in REFUSAL_PAYLOADS or
                (require_restore and result.get('service_restore_verified') is not True) or
                result.get('write_attempted') is not False or
                result.get('status') != 'SETTING_RESET_UNCONFIRMED' or
                len(cfg) != 40 or len(raw) != 1068 or
                hashlib.sha256(cfg).hexdigest() != intent.get('request_sha256')): return False
        feature = intent['feature']
        if (result.get('feature') != feature or intent.get('target') != TARGETS[feature] or
                result.get('target') != TARGETS[feature]): return False
        before = intent['before']['features'][feature]
        if (before['current'] != before['saved'] or
                setting_request(feature, before['current'], cfg[8:24]) != cfg): return False
        h = struct.unpack_from('<4sI16sIIQI', raw)
        if (h[:3] != (b'A67B', 1, cfg[8:24]) or h[3] not in (3, 4, 5, 6, 7, 8) or
                h[4:] != (76, int.from_bytes(cfg[28:36], 'little'), 1024)): return False
        return (struct.unpack_from('<Q', raw, 44)[0] == 1 and
                struct.unpack_from('<2Q', raw, 44+20*8) == (0, 0) and
                not any(raw[44+22*8:300]))
    except (OSError, KeyError, ValueError, TypeError, DeviceError, struct.error):
        return False


def _refusal_proof(run):
    return dict(outcome='not_applied', **_proof(run, dict(service_library_restored=True, exchange_file_stable=True)),
                reply_sha256=hashlib.sha256((run/'reply.bin').read_bytes()).hexdigest())


def _refusal_resolved(run):
    if not _not_applied_setting(run, require_restore=False): return False
    if _not_applied_setting(run): return True
    try:
        return json.loads((run/'resolution.json').read_text(encoding='utf-8')) == _refusal_proof(run)
    except (OSError, ValueError): return False


def _observe_refused_service(backend, run):
    """Old releases lost the restore flag on rejected replies. Compare only;
    never restore service files from an old run or resend a setting command.
    """
    from .fl23_package import _command
    from .setting_diagnostics import _read
    state, original_library = _read(run/'service-2.before', 1048572)
    if state != 'present' or not original_library:
        raise DeviceError('上次设置调用已在修改前拒绝，但缺少服务恢复核对资料。请导出报告，保留原记录。')
    ensure = getattr(backend, 'ensure_jiritsu_mount', None)
    if callable(ensure): ensure()
    elif _command(backend, 0x4002, bytes(3)): raise DeviceError('服务文件只读核对挂载未确认')
    # Slot 0 is the volatile exchange file, not a library or setting. Reboot
    # and subsequent reads may legitimately change it; require stability, not
    # equality to old scratch bytes. Slot 2 must match the original library.
    for ident in (2, 0):
        a = _command(backend, 0x4008, bytes((0, ident, 0)))
        b = _command(backend, 0x4008, bytes((0, ident, 0)))
        if a != b or len(a) > 1048572 or (ident == 2 and a != original_library):
            raise DeviceError('上次设置调用未修改机身设置，但服务文件恢复尚未确认。'
                              '请上传日志或导出报告，不会覆盖服务文件或重复发送设置。')


def _ready(feature,row):
    good=row.get('verified') is True and row.get('current')==row.get('saved')==TARGETS[feature]
    if feature=='ftp':good=good and all(row.get(k) is True for k in ('transfer_idle','connection_idle','media_released'))
    if feature in ('exposure','cine_ei'):good=good and row.get('recall_inactive') is True
    return good


def _restart_ready(feature,state):
    row=state.get('features',{}).get('ftp',{})
    return (feature=='ftp' and state.get('camera_idle') is True and row.get('verified') is True and
            row.get('current')==row.get('saved')=='off' and row.get('io_idle') is True)


def _proof(run,state):
    return dict(state=state,intent_sha256=hashlib.sha256((run/'intent.json').read_bytes()).hexdigest(),
                result_sha256=hashlib.sha256((run/'result.json').read_bytes()).hexdigest())


def pending_settings(directory):
    """Call under the shared device lock, before authentication or a power cycle."""
    from pathlib import Path
    from .operations import default_state_dir
    pending=[]
    for root in {Path(directory),default_state_dir()}:
        for intent in (root/'runs').glob('close-setting-*/intent.json'):
            if _refusal_resolved(intent.parent):
                # Preserve every original record. The receipt, not this local
                # annotation, is revalidated on every subsequent scan.
                from .operations import save_json
                resolution = intent.with_name('resolution.json')
                proof = _refusal_proof(intent.parent)
                if not resolution.exists(): save_json(resolution, proof)
                observe_setting_transaction(intent.parent, 'not_applied')
                continue
            final=intent.with_name('result.json')
            try:result=json.loads(final.read_text(encoding='utf-8'))
            except (OSError,ValueError):result={}
            if not isinstance(result, dict):result={}
            if result.get('status')=='SETTING_RESET_VERIFIED' and result.get('service_restore_verified') is True:continue
            try:
                proof=json.loads(intent.with_name('verification.json').read_text(encoding='utf-8'))
                feature=result['feature'];state=proof['state']
                if (_returned_setting(intent.parent) and proof['intent_sha256']==hashlib.sha256(intent.read_bytes()).hexdigest()
                        and proof['result_sha256']==hashlib.sha256(final.read_bytes()).hexdigest()
                        and state['camera_idle'] is True and _ready(feature,state['features'][feature])):continue
            except (OSError,ValueError,KeyError,TypeError):pass
            pending.append(intent.parent)
    return pending


def guard_pending_settings(directory,*,observe_returned=False,allow_restart=False):
    for run in pending_settings(directory):
        if observe_returned and _returned_setting(run):continue
        if observe_returned and _not_applied_setting(run, require_restore=False):continue
        if allow_restart and _returned_setting(run):
            try:
                proof=json.loads((run/'restart.json').read_text(encoding='utf-8'))
                result=json.loads((run/'result.json').read_text(encoding='utf-8'))
                if proof==_proof(run,proof['state']) and _restart_ready(result['feature'],proof['state']):continue
            except (OSError,ValueError,KeyError):pass
        observe_setting_transaction(run, 'pending_guard')
        raise DeviceError('上次机身设置复位尚未独立确认，暂不能继续连接或写入。'
                          '请上传本次异常日志或导出报告交给维护者核对，不要删除记录：'+str(run))


def verify_pending_settings(backend,directory):
    """Observe only proven-returned calls; never resend a setting operation."""
    from .operations import save_json
    for run in pending_settings(directory):
        observe_setting_transaction(run, 'reobserve')
        if _not_applied_setting(run, require_restore=False):
            _observe_refused_service(backend, run)
            save_json(run/'resolution.json', _refusal_proof(run))
            observe_setting_transaction(run, 'not_applied')
            continue
        if not _returned_setting(run):raise DeviceError('上次原生调用是否退出未知，不能重新访问相机')
        old=json.loads((run/'result.json').read_text(encoding='utf-8'));feature=old['feature']
        state=read_close_state(backend,ORDER,secrets.token_hex(16))
        if not state['camera_idle'] or not _ready(feature,state['features'][feature]):
            if _restart_ready(feature,state):
                if not (run/'restart.json').exists():save_json(run/'restart.json',_proof(run,state))
                observe_setting_transaction(run, 'restart_required')
                raise SettingRestartRequired(RESTART_MESSAGE)
            raise DeviceError('原生调用已经返回，但设置或资源释放仍未完成；未重复发送设置')
        save_json(run/'verification.json',_proof(run,state))
        observe_setting_transaction(run, 'verified')


def reset_close_setting(backend,feature,target):
    from .operations import default_state_dir,make_directory,save_json
    from .fl23_package import service_files,save_bytes,PackageTrace
    if TARGETS.get(feature)!=target:raise DeviceError('自动复位目标不受支持')
    binary,manifest=setting_assets()
    before=read_close_state(backend,ORDER,secrets.token_hex(16))
    if before['camera_idle'] is not True or before['features']['exposure']['recall_inactive'] is not True:
        raise DeviceError('请停止录像并退出存储调用后再关闭功能')
    current=before['features'][feature]
    if current['current']!=current['saved']:raise DeviceError('运行设置与保存设置尚未一致')
    cfg=setting_request(feature,current['current'],secrets.token_bytes(16))
    run=default_state_dir()/'runs'/('close-setting-'+secrets.token_hex(12));make_directory(run)
    result=dict(action='reset-close-setting',feature=feature,target=target,status='NOT_SENT',
                write_attempted=False,settings_write_attempted=False,verified=False,service_restore_verified=False)
    trace = PackageTrace()
    try:
        with service_files(backend,run,trace=trace) as invoke:
            save_json(run/'intent.json',dict(feature=feature,target=target,before=before,
                payload_sha256=manifest['payload_sha256'],request_sha256=hashlib.sha256(cfg).hexdigest()))
            save_bytes(run/'request.bin',cfg)
            result.update(status='SETTING_RESET_UNCONFIRMED',settings_write_attempted=True)
            step = trace.start('reset_setting')
            step['request'] = 'attempted'
            raw=invoke(binary,cfg);step['reply'] = 'received'
            save_bytes(run/'reply.bin',raw)
            try:
                parse_setting_reply(raw,cfg)
            except Exception:
                step['reply'] = 'invalid'
                raise
            step['reply'] = 'accepted'
        result['service_restore_verified']=True
        # Only observations repeat. The setting command is sent exactly once.
        deadline=time.monotonic()+15
        for attempt in range(30):
            state=read_close_state(backend,ORDER,secrets.token_hex(16))
            row=state['features'][feature]
            if not state['camera_idle']:raise DeviceError('复位后相机进入录像状态，已停止')
            if any(state['features'][f]!=before['features'][f] for f in ORDER if f!=feature):
                raise DeviceError('复位影响了其他功能设置，已停止后续修改')
            good=row['current']==row['saved']==target
            if feature=='ftp':good=good and all(row[k] for k in ('transfer_idle','connection_idle','media_released'))
            if feature in ('exposure','cine_ei'):good=good and row['recall_inactive']
            result['last_observed']=state
            if good:
                result.update(status='SETTING_RESET_VERIFIED',verified=True)
                return
            if time.monotonic()>=deadline:break
            time.sleep(.25)
        if _restart_ready(feature,state):
            result['status']='SETTING_RESET_RESTART_REQUIRED'
            raise SettingRestartRequired(RESTART_MESSAGE)
        raise DeviceError('复位后的运行、保存或资源释放未在限定时间内确认；不会重复发送设置')
    except BaseException as exc:
        result['error']=str(exc) if isinstance(exc,DeviceError) else type(exc).__name__
        raise
    finally:
        result['transport_steps'] = list(trace.steps)
        # The context manager can restore files while propagating a rejected
        # native receipt. Preserve that fact without accepting the receipt.
        if any(step.get('operation') == 'restore_service' and step.get('reply') == 'accepted'
               for step in trace.steps):
            result['service_restore_verified'] = True
        try:
            save_json(run/'result.json',result)
        finally:
            observe_setting_transaction(run, 'reset')
        if result['status']=='SETTING_RESET_RESTART_REQUIRED':
            save_json(run/'restart.json',_proof(run,result['last_observed']))
