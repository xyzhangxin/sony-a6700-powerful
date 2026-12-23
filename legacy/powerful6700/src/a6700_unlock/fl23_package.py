"""FL23-only package loading, fixed planning and locked-session operations.

No research imports, addresses supplied by UI, device discovery or lock
bypass. The caller owns the same authenticated backend/device lock as the
four existing features. Host/source mismatches fail before payload upload.
"""
from __future__ import annotations

import contextlib
import hashlib
from importlib.resources import files
import json
import os
from pathlib import Path
import struct
import uuid

from .device_protocol import DeviceError,request,response
from .diagnostic_records import RequestTrace as PackageTrace
from .operations import save_json,make_directory,record_warning
from . import host_io
from .host_diagnostics import observe_exception

sha=lambda data:hashlib.sha256(data).hexdigest()


def _feature_target_revision(feature_id: str, carrier_target: int) -> int:
    """Return the minimum carrier revision where `feature_id` matches the packaged code.

    Revision 13 only upgraded custom_shutter_sound (2-second variable-length audio);
    fl23, creative_look_names, and cine_ei are bit-for-bit identical to revision 12.
    """
    if carrier_target == 13 and feature_id != 'custom_shutter_sound':
        return 12
    return carrier_target


# Exact v0.5.5 (rev=12) CP sector preimages for entries 17..19, which only changed in
# rev=13 to support 2-second variable-length custom shutter sound. FL23 itself is unchanged.
_REV12_CUSTOM_SOUND_CP_PREVIOUS_DIGESTS = frozenset((
    '056f0f6420c45fa1c26e4e6f11633236da7896f0afc48e63f8a6645055b9ff09',
    '29975fed94a355ccb5269814f0946aeca821779875686a611b1b26a20104bd0f',
    'f768952300865bbfb264fbe8c42d8ca5a68596ac3a143dd50fa988cc053fbeb1',
))

# These exact carriers publish FL23's menu lookups before the custom sound
# stage compares them with its factory preimages. Keep them recognizable so
# a device already running one can close either feature using the same tool.
_INCOMPATIBLE_MENU_CARRIERS = {
    5: '637f7aaf73ba2b2c2c8e8853e6ac23440a0fa982f6cc08383b5f2dd0e301e9b9',
    7: 'e974acbe0028ad51f4c5a5fa167b625289bf927c122ef795424f75f283c882db',
}


def save_bytes(path,data):
    fd=host_io.open_exclusive(path)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data);stream.flush();os.fsync(stream.fileno())
    host_io.sync_directory(Path(path).parent)


class Profile:
    def __init__(self,recipe):
        self.data=recipe;self.entries=recipe['entries'];self.digest=recipe['profile_sha256']
    def masks(self,**unused):
        result=[]
        for row in self.entries:
            mask=bytearray(64)
            for edit in row['edits']:
                for at in range(edit['offset'],edit['offset']+len(bytes.fromhex(edit['disabled']))):
                    mask[at//8]|=1<<(at%8)
            result.append(bytes(mask))
        return result


class Package:
    def __init__(self,root=None,*,menu_ui=None):
        from concurrent.futures import ThreadPoolExecutor
        self.root=root or files('a6700_unlock').joinpath('data/fl23')
        self.manifest=json.loads(self.root.joinpath('manifest.json').read_text(encoding='utf-8'))
        self.recipe=json.loads(self.root.joinpath('recipe.json').read_text(encoding='utf-8'))
        canonical=dict(self.recipe);digest=canonical.pop('profile_sha256')
        if (sha(json.dumps(canonical,sort_keys=True,separators=(',',':')).encode())!=digest or
            self.manifest.get('profile_sha256')!=digest or self.manifest.get('names') is not False or
            self.manifest.get('deployment')!='file-carrier' or self.recipe.get('model')!='ILCE-6700' or
            self.recipe.get('firmware')!='2.00' or self.recipe.get('names') is not False):
            raise DeviceError('FL23 安装包内容或适配不匹配')
        self.profile=Profile(self.recipe);self.carrier=self.root.joinpath('carrier.bin').read_bytes()
        if sha(self.carrier)!=self.manifest['carrier_sha256'] or len(self.carrier)!=self.manifest['carrier_bytes']:
            raise DeviceError('FL23 外部载荷校验失败')
        self.payloads={}
        if set(self.manifest['payloads'])!={'reader','writer','files'}:raise DeviceError('FL23 固定载荷清单不完整')
        for name,row in self.manifest['payloads'].items():
            data=self.root.joinpath(name+'.elf').read_bytes()
            if sha(data)!=row['sha256'] or len(data)!=row['bytes']:raise DeviceError('FL23 原生事务校验失败')
            self.payloads[name]=data
        checks=[]
        for name,digest in self.manifest['source_sha256'].items():
            checks.append((self.root.joinpath(name),digest,'FL23 原生源码与载荷不一致'))
        for name,digest in self.manifest.get('upstream_source_sha256',{}).items():
            checks.append((files('a6700_unlock').joinpath(name),digest,'FL23 源码变化后尚未重新构建安装组件'))
        if 'runtime_source_sha256' in self.manifest:
            raw=self.root.joinpath('runtime/manifest.json').read_bytes()
            if sha(raw)!=self.manifest['runtime_source_sha256']:raise DeviceError('FL23 运行库源码清单不一致')
            rt_manifest=json.loads(raw)
            rt_base=self.root if rt_manifest.get('file_root')=='fl23' else self.root.joinpath('runtime')
            for name,digest in rt_manifest['files'].items():
                path=Path(name)
                if path.is_absolute() or '..' in path.parts:
                    raise DeviceError('FL23 运行库源码与构建不一致')
                checks.append((rt_base.joinpath(name),digest,'FL23 运行库源码与构建不一致'))
        self.carriers={1:self.carrier}
        variants=self.manifest.get('variants',{})
        if variants and set(variants) not in ({'2','3'},{'2','3','4','5','6','7'},{str(i) for i in range(2,16)}):
            raise DeviceError('创意外观／快门声组合清单不完整')
        for flags,row in variants.items():
            folder=self.root.joinpath('variants/'+flags)
            data=folder.joinpath('carrier.bin').read_bytes()
            runtime=folder.joinpath('runtime/manifest.json').read_bytes()
            if len(data)!=row['bytes'] or sha(data)!=row['sha256'] or sha(runtime)!=row['runtime_sha256']:
                raise DeviceError('创意外观组合载荷校验失败')
            runtime_manifest=json.loads(runtime)
            check_base=self.root if runtime_manifest.get('file_root')=='fl23' else folder.joinpath('runtime')
            for name,digest in runtime_manifest['files'].items():
                path=Path(name)
                if path.is_absolute() or '..' in path.parts:
                    raise DeviceError('创意外观组合源码与载荷不一致')
                checks.append((check_base.joinpath(name),digest,'创意外观组合源码与载荷不一致'))
            self.carriers[int(flags)]=data
        if checks:
            def verify(item):
                resource,expected_digest,message=item
                if sha(resource.read_bytes())!=expected_digest:
                    return message
                return None
            with ThreadPoolExecutor(max_workers=min(8,len(checks))) as pool:
                for failure in pool.map(verify,checks):
                    if failure is not None:
                        raise DeviceError(failure)
        revision=self.manifest.get('carrier_revision',1)
        legacy=self.manifest.get('legacy_carriers',{})
        if type(revision) is not int or not 1<=revision<=13:
            raise DeviceError('FL23 功能包版本清单不匹配')
        if legacy:
            if revision<2:raise DeviceError('FL23 功能包版本清单不匹配')
            if revision==2 and set(legacy)!={'5','7'}:raise DeviceError('FL23 功能包版本清单不匹配')
        self.file_specs={f:dict(flags=f,revision=revision if (revision>=3 or f&1) else 1,bytes=len(data),sha256=sha(data))
                         for f,data in self.carriers.items()}
        for ident,row in legacy.items():
            numeric=int(ident)
            expected_flags=(numeric&15) if numeric>=256 else (numeric&3)
            expected_rev=(numeric>>8) if numeric>=256 else 1
            if (row.get('flags')!=expected_flags or row.get('revision')!=expected_rev or
                    not 1<=expected_rev<revision or
                    type(row.get('bytes')) is not int or not 1024<=row['bytes']<=2098176 or
                    len(bytes.fromhex(row['sha256']))!=32 or
                    row['sha256'] in {r['sha256'] for r in self.file_specs.values()}):
                raise DeviceError('FL23 旧版识别清单不匹配')
            self.file_specs[numeric]=dict(row)
        self.menu_ui=menu_ui
        if self.menu_ui is None and root is None and set(self.carriers)>={4,5,6,7}:
            from .custom_sound_capability_package import load_custom_sound_capability_package, load_custom_sound_menu_ui_assets
            from .custom_sound_native import load_custom_sound_payload
            load_custom_sound_capability_package()
            load_custom_sound_payload()
            self.menu_ui=load_custom_sound_menu_ui_assets()


_AVAILABILITY_CACHE=None


def availability():
    """Verify bundled FL23/creative-look assets once per process."""
    global _AVAILABILITY_CACHE
    if _AVAILABILITY_CACHE is not None:
        return _AVAILABILITY_CACHE[:2]
    try:
        pkg=Package()
        flags=(True,{1,2,3}<=set(pkg.carriers),
               {1,2,3,4,5,6,7}<=set(pkg.carriers) and pkg.menu_ui is not None,
               set(range(1,16))<=set(pkg.carriers))
    except (OSError,ValueError,KeyError,DeviceError):
        return (False,False)
    _AVAILABILITY_CACHE=flags
    return flags[:2]


def available():
    return availability()[0]


def names_available():
    return availability()[1]


def custom_sound_availability():
    availability()
    return bool(_AVAILABILITY_CACHE and _AVAILABILITY_CACHE[2])


def cine_ei_availability():
    availability()
    return bool(_AVAILABILITY_CACHE and _AVAILABILITY_CACHE[3])


def _entry_scope(row):
    if 'scope' in row:
        return row['scope']
    return 'cp_fl23' if row['device'] == 2 else 'resident'


def plan_blocks(package,sectors,action):
    if action not in ('inspect','unlock','close'):raise ValueError('Unknown FL23 action')
    if len(sectors)!=len(package.profile.entries) or any(len(s)!=512 for s in sectors):
        raise DeviceError('FL23 固定范围读取不完整')
    resident_states=[];native_states=[];cp_states=[];cp_gamma_states=[];cp_native_only_states=[]
    after=[];changes=0
    cp_update_pending=False
    fl23_cp_update_pending=False
    for row,raw,mask in zip(package.profile.entries,sectors,package.profile.masks()):
        normalized=bytes(0 if mask[i//8]&(1<<(i%8)) else v for i,v in enumerate(raw))
        if sha(normalized)!=row['unmanaged_sha256']:raise DeviceError('FL23 非目标内容发生变化')
        target=bytearray(raw)
        scope=_entry_scope(row)
        native_only=bool(row.get('native_only'))
        sector_state=None
        if 'sector_states' in row:
            raw_digest=sha(raw)
            sector_state=row['sector_states'].get(raw_digest)
            if sector_state not in ('disabled','enabled','previous'):
                raise DeviceError('FL23 当前扇区与已验证的完整版本不匹配')
            if sector_state=='previous':
                cp_update_pending=True
                if raw_digest not in _REV12_CUSTOM_SOUND_CP_PREVIOUS_DIGESTS:
                    fl23_cp_update_pending=True
        for edit in row['edits']:
            at=edit['offset'];old=bytes.fromhex(edit['disabled']);new=bytes.fromhex(edit['enabled']);actual=raw[at:at+len(old)]
            allowed=(old,new,*(bytes.fromhex(v) for v in edit.get('legacy',[])))
            if len(old)!=len(new) or (sector_state!='previous' and actual not in allowed):raise DeviceError('FL23 当前代码不是已支持状态')
            st='enabled' if actual==new else 'disabled' if actual==old else 'legacy'
            if sector_state:
                st='disabled' if sector_state=='disabled' else 'enabled'
            if scope=='native_fl23':
                native_states.append(st)
            elif scope=='cp_fl23' or row['device']==2:
                cp_states.append(st)
                if native_only or edit.get('native_only', False):
                    cp_native_only_states.append(st)
                else:
                    cp_gamma_states.append(st)
            else:
                resident_states.append(st)
            desired=new if action=='unlock' else old if action=='close' else actual
            target[at:at+len(old)]=desired
        if sector_state and action!='inspect':
            expected_state='enabled' if action=='unlock' else 'disabled'
            if row['sector_states'].get(sha(target))!=expected_state:
                raise DeviceError('FL23 计划扇区与目标版本不匹配')
        changes+=sum(a!=b for a,b in zip(raw,target));after.append(bytes(target))
    combined=lambda items:'enabled' if items and set(items)=={'enabled'} else 'disabled' if items and set(items)=={'disabled'} else 'partial'
    cp_legacy_gamma=(bool(cp_native_only_states) and set(cp_native_only_states)=={'disabled'}
                     and bool(cp_gamma_states) and set(cp_gamma_states)<={'enabled','legacy'})
    return dict(
        startup=combined(resident_states),
        native_fl23=combined(native_states) if native_states else None,
        cp=combined(cp_states),
        cp_legacy_gamma=cp_legacy_gamma,
        cp_update_pending=cp_update_pending,
        fl23_cp_update_pending=fl23_cp_update_pending,
        changed_bytes=changes,
    ),after


def _command(backend,code,data):
    body=backend._command(code,data)
    if len(body)<4 or body[:4]!=bytes(4):raise DeviceError('FL23 服务命令失败；不自动重发')
    return body[4:]


@contextlib.contextmanager
def service_files(backend,directory,*,trace=None):
    """Preserve both service files; restore library via non-executing alias."""
    directory=Path(directory);make_directory(directory);original={};dirty=False;uncertain=False
    backend._fl23_transport_uncertain=False
    preparation = trace.start('prepare_service') if trace is not None else {}
    preparation.update(request='attempted', transport_stage='mount_service')
    ensure=getattr(backend,'ensure_jiritsu_mount',None)
    if callable(ensure):ensure()
    elif _command(backend,0x4002,bytes(3)):raise DeviceError('FL23 服务挂载返回异常')
    preparation['transport_stage'] = 'save_service_files'
    def get(ident):return _command(backend,0x4008,bytes((0,ident,0)))
    for ident in (0,2):
        a,b=get(ident),get(ident)
        if not a or a!=b or len(a)>1048572:raise DeviceError('FL23 服务文件前态不稳定或不受支持')
        original[ident]=a
        path=directory/('service-'+str(ident)+'.before')
        save_bytes(path,a)
    preparation['reply'] = 'accepted'
    def invoke(binary,config):
        nonlocal dirty,uncertain
        if uncertain:raise DeviceError('FL23 传输结果未知；请保留报告，不重发执行器')
        dirty=True
        try:
            step = trace.steps[-1] if trace is not None else None
            if step is not None:
                step['transport_stage'] = 'configuration'
            if _command(backend,0x4010,b'\0\0\0'+config):raise DeviceError('Unexpected FL23 configuration reply')
            if step is not None:
                step['transport_stage'] = 'execute'
            if _command(backend,0x4007,b'\0\2\0'+binary):raise DeviceError('Unexpected FL23 execution reply')
            if step is not None:
                step['transport_stage'] = 'fetch_reply'
            return get(0)
        except BaseException:
            uncertain=True;raise
    try:yield invoke
    finally:
        uncertain=uncertain or backend._fl23_transport_uncertain
        if dirty and not uncertain:
            step = trace.start('restore_service') if trace is not None else {}
            step.update(request='attempted', transport_stage='restore_alias')
            if _command(backend,0x400f,b'\0/tmp/jiritsu/./libJit.so'):raise DeviceError('FL23 服务恢复路径未确认')
            step['transport_stage'] = 'restore_files'
            for ident,data in ((255,original[2]),(0,original[0])):
                if _command(backend,0x4010,bytes((0,ident,0))+data):raise DeviceError('FL23 服务恢复返回异常')
            step['transport_stage'] = 'restore_readback'
            if any(get(ident)!=original[ident] for ident in (2,0)):raise DeviceError('FL23 服务文件恢复回读不一致')
            step['reply'] = 'accepted'
        elif uncertain:
            backend.cleanup_warning='FL23 执行结果未知，服务文件待独立恢复；请保留本机记录，不重复写入。'


def _transaction_progress(callback, result):
    def report(message):
        try:
            callback(message)
        except KeyboardInterrupt:
            if not result.get('write_attempted'):
                raise
            # Finish the bounded package transaction and independent readback.
            # Interrupting between startup pause and commit strands a half install.
            result['cancellation_deferred'] = True
    return report


def transaction_reply(raw, nonce, expected_count, recipe):
    """Decode a nonce-bound optional digest trailer, never raw guard sectors."""
    if len(raw) < 44:
        return response(raw, nonce, expected_count)
    flags = struct.unpack_from('<I', raw, 40)[0]
    diagnostic = None
    if flags & 2:
        size = 44 + expected_count * 512
        if len(raw) != size + 112:
            raise DeviceError('FL23 失败诊断回包长度不匹配')
        magic, phase, kind, index, expected, actual, actual_raw = struct.unpack_from('<4sIII32s32s32s', raw, size)
        if magic != b'F67D' or phase not in (1,2) or kind not in (1,2,3):
            raise DeviceError('FL23 失败诊断格式不匹配')
        result = response(raw[:size], nonce, expected_count)
        rows = recipe['guards'] if kind == 1 else recipe['entries']
        global_index = len(recipe['entries']) + index if kind == 1 else index
        if result['status'] != 1 or index >= len(rows) or result['failed_index'] != global_index:
            raise DeviceError('FL23 失败诊断与固定适配范围不匹配')
        row = rows[index]
        if kind in (1,2) and expected.hex() != row['sha256' if kind == 1 else 'unmanaged_sha256']:
            raise DeviceError('FL23 失败诊断期望摘要不匹配')
        normalized = kind == 2 or (kind == 1 and bool(row.get('ignored_offsets')))
        diagnostic = dict(phase='preflight' if phase == 1 else 'write-recheck',
                          comparison='guard' if kind == 1 else 'target-content' if kind == 2 else 'preimage',
                          expected_sha256=expected.hex(), actual_sha256=actual.hex(), actual_raw_sha256=actual_raw.hex(),
                          hash_scope='normalized' if normalized else 'raw',
                          guard_index=index if kind == 1 else None, entry_index=index if kind != 1 else None,
                          device=recipe['devices'][row['device']], device_offset=row['device_offset'])
    else:
        result = response(raw, nonce, expected_count)
    if diagnostic is not None:
        result['transaction_failure'] = diagnostic
    return result


def transaction_failure_context(recipe, result, writing=False):
    diagnostic = result.get('transaction_failure')
    if isinstance(diagnostic, dict):
        return dict(diagnostic, request_type='writer' if writing else 'reader')
    index = result.get('failed_index')
    if type(index) is not int or index < 0:
        return None
    count = len(recipe['entries'])
    guard = index >= count
    rows = recipe['guards'] if guard else recipe['entries']
    relative = index - count if guard else index
    if relative >= len(rows):
        return None
    row = rows[relative]
    return dict(phase='native-validation', comparison='guard' if guard else 'target-content',
                request_type='writer' if writing else 'reader', guard_index=relative if guard else None,
                entry_index=relative if not guard else None, device=recipe['devices'][row['device']],
                device_offset=row['device_offset'],
                expected_sha256=row['sha256' if guard else 'unmanaged_sha256'], actual_sha256=None)


def _transaction_rejection(label, result, diagnostic=None):
    # Raw sectors stay in the local request/reply journal, never in UI errors.
    fields = {k: result[k] for k in ('status', 'failed_index', 'touched', 'rolled_back')
              if type(result.get(k)) in (int, bool)}
    if result.get('error') == 'preimage changed':
        fields['error'] = 'preimage changed'
    hint = ('当前前态与已验证版本不一致；请保留本次记录并上传诊断报告，'
            '不要反复解锁／关闭或手动补写。' if result.get('error') == 'preimage changed'
            else '请保留本次记录并上传诊断报告。')
    detail = ''
    if diagnostic:
        name = ('守卫 ' + str(diagnostic['guard_index']) if diagnostic.get('guard_index') is not None
                else '目标 ' + str(diagnostic.get('entry_index')))
        phase = {'preflight':'写入前检查', 'write-recheck':'提交前再次校验',
                 'native-validation':'原生校验（旧回包未细分阶段）'}[diagnostic['phase']]
        detail = ('\n阶段：' + phase + '；' + name + '；请求：' + diagnostic['request_type']
                  + '\n设备：' + diagnostic['device'] + '；偏移：' + str(diagnostic['device_offset'])
                  + '\n期望摘要：' + diagnostic['expected_sha256']
                  + '\n实际摘要：' + (diagnostic.get('actual_sha256') or '旧载荷未提供'))
        if diagnostic.get('actual_raw_sha256') and diagnostic.get('actual_raw_sha256') != diagnostic.get('actual_sha256'):
            detail += '\n实际原始摘要：' + diagnostic['actual_raw_sha256']
    exc = DeviceError(label + '：' + str(fields) + detail + '。' + hint)
    if diagnostic:
        exc.transaction_failure = diagnostic
    return exc


class Session:
    def __init__(self,package,backend,invoke,directory):
        self.package,self.backend,self.invoke,self.directory=package,backend,invoke,Path(directory)
        self.events=0;self.uncertain=False
        self.trace = PackageTrace()
    def exchange_payload(self,label,binary,config,parser,*,operation=None,**fields):
        self.events+=1;prefix=self.directory/f'{self.events:03d}-{label}'
        step = self.trace.start(operation or label, local_sequence=self.events, **fields)
        save_json(prefix.with_suffix('.intent.json'),dict(payload_sha256=sha(binary),request_sha256=sha(config)))
        save_bytes(prefix.with_suffix('.request'),config)
        step['request'] = 'attempted'
        raw=self.invoke(binary,config)
        step['reply'] = 'received'
        save_bytes(prefix.with_suffix('.reply'),raw)
        try:
            result = parser(raw)
        except (ValueError, DeviceError):
            if step['reply'] == 'received':
                step['reply'] = 'invalid'
            raise
        status = result.get('status', 0)
        step.update(reply='rejected' if status else 'accepted', native_status=status)
        return result
    def exchange(self,name,config,parser,**fields):
        return self.exchange_payload(name,self.package.payloads[name],config,parser,**fields)
    def blocks(self,before=None,after=None):
        nonce=uuid.uuid4().bytes;writing=before is not None;p=self.package.profile
        cfg=request(p,nonce,before,after)
        result=self.exchange('writer' if writing else 'reader',cfg,lambda raw:transaction_reply(raw,nonce,0 if writing else len(p.entries),self.package.recipe))
        if result['status']:raise _transaction_rejection('FL23 固定事务拒绝', result, transaction_failure_context(self.package.recipe,result,writing))
        return result['sectors']
    def menu_part_blocks(self,part,before=None,after=None):
        from .custom_sound_capability_package import menu_ui_request,menu_ui_response
        nonce=uuid.uuid4().bytes;writing=before is not None
        cfg=menu_ui_request(part,nonce,before,after)
        binary=part['writer'] if writing else part['reader']
        label=part['name']+('-writer' if writing else '-reader')
        result=self.exchange_payload(label,binary,cfg,lambda raw:menu_ui_response(raw,nonce,part,writing=writing),
                                     operation='menu_write' if writing else 'menu_read', menu_part=part['name'])
        if result['status']:raise _transaction_rejection('自定义快门声菜单UI事务拒绝', result)
        return result['sectors']
    def inspect_menu_ui(self):
        assets=getattr(self.package,'menu_ui',None)
        if not assets:return None
        from .custom_sound_capability_package import plan_menu_ui_part
        records=[];part_states=[]
        for part in assets['parts']:
            observed=self.menu_part_blocks(part)
            detail,_=plan_menu_ui_part(part,observed,'inspect')
            records.append(dict(detail=detail,part=part['name']))
            part_states.append(detail['state'])
        state='enabled' if part_states and set(part_states)=={'enabled'} else 'disabled' if part_states and set(part_states)=={'disabled'} else 'partial'
        return dict(state=state,parts=records)
    def apply_menu_ui(self,action,progress=lambda _:None):
        if action not in ('unlock','close'):raise ValueError('Unsupported menu UI action')
        assets=getattr(self.package,'menu_ui',None)
        if not assets:raise DeviceError('缺少自定义快门声菜单UI资产')
        from .custom_sound_capability_package import plan_menu_ui_part
        parts=list(assets['parts']) if action=='unlock' else list(reversed(assets['parts']))
        wanted='enabled' if action=='unlock' else 'disabled'
        changed_bytes=0
        for part in parts:
            observed=self.menu_part_blocks(part)
            detail,target=plan_menu_ui_part(part,observed,action)
            if detail['changed_bytes']==0 and detail['state']==wanted:
                continue
            progress(('正在写入' if action=='unlock' else '正在恢复')+'自定义快门声菜单UI：'+part['name']+'…')
            self.menu_part_blocks(part,observed,target)
            readback=self.menu_part_blocks(part)
            check,_=plan_menu_ui_part(part,readback,'inspect')
            if readback!=target or check['state']!=wanted:
                raise DeviceError('自定义快门声菜单UI独立回读不一致：'+part['name'])
            changed_bytes+=detail['changed_bytes']
        return changed_bytes
    def wipe_csnd(self):
        from .custom_sound_native import custom_sound_wipe_request,custom_sound_response,load_custom_sound_payload
        nonce=uuid.uuid4().bytes
        result=self.exchange_payload('csnd-wipe',load_custom_sound_payload(),
            custom_sound_wipe_request(nonce),lambda raw:custom_sound_response(raw,nonce))
        if result['status']:raise DeviceError('清除 /setting/csnd 目录及音频文件失败：'+str(result))
        return result
    def clear_pending_autoload(self):
        from .custom_sound_native import custom_sound_clear_pending_request,custom_sound_response,load_custom_sound_payload
        nonce=uuid.uuid4().bytes
        result=self.exchange_payload('csnd-clear-pending',load_custom_sound_payload(),
            custom_sound_clear_pending_request(nonce),lambda raw:custom_sound_response(raw,nonce))
        if result['status']:raise DeviceError('清理自定义快门声开机锁残留失败：'+str(result))
        return result
    def file(self,op=0,offset=0,data=b'',length=0,flags=1):
        p=self.package;nonce=uuid.uuid4().bytes
        cfg=struct.pack('<4sI16s32s4I',b'A67F',1,nonce,bytes.fromhex(p.profile.digest),op,offset,len(data) if op==2 else length,flags if flags!=1 else 0)+data
        def parse(raw):
            if len(raw)<44:raise DeviceError('FL23 文件事务回复不完整')
            magic,version,returned,status,n,detail,_,_=struct.unpack_from('<4sI16s5I',raw)
            if magic!=b'A67F' or version!=1 or returned!=nonce or len(raw)!=44+n or n>65536:
                raise DeviceError('FL23 文件事务版本／nonce／长度不匹配')
            if status:
                self.trace.steps[-1].update(reply='rejected', native_status=status)
                raise DeviceError('FL23 文件事务拒绝：'+str(status))
            if op in (7, 8):
                return dict(present=bool(detail&1),created=bool(detail&2),mask=detail&255,file_id=0,flags=0,revision=0,data=b'')
            ident=(detail>>8 or 1) if detail&1 else 0
            spec=getattr(p,'file_specs',{}).get(ident)
            if detail&1 and hasattr(p,'file_specs') and spec is None:raise DeviceError('FL23 功能包版本不在识别清单中')
            return dict(present=bool(detail&1),mask=detail&255,file_id=ident,
                flags=spec['flags'] if spec else ident,revision=spec['revision'] if spec else 1,data=raw[44:])
        operations = {0: 'carrier_read' if length else 'carrier_probe', 1: 'carrier_begin',
                      2: 'carrier_chunk', 3: 'carrier_commit', 5: 'carrier_audit', 6: 'carrier_clear',
                      7: 'gen_ensure', 8: 'gen_clear'}
        transfer = {'chunk_index': offset // 65536} if op == 2 or (op == 0 and length) else {}
        return self.exchange('files',cfg,parse,operation=operations.get(op, 'carrier_other'),**transfer)
    def cp_unit(self,row,value=None):
        key=row['key'];writing=value is not None
        cfg=struct.pack('<HHII',0x603,0x41 if writing else 0x40,key,1)+(value if writing else b'')
        self.events+=1;prefix=self.directory/f'{self.events:03d}-cp'
        step = self.trace.start('cp_write' if writing else 'cp_read', local_sequence=self.events)
        save_json(prefix.with_suffix('.intent.json'),dict(key=key,writing=writing,request_sha256=sha(cfg)))
        save_bytes(prefix.with_suffix('.request'),cfg)
        step['request'] = 'attempted'
        try:
            code,body=self.backend.channel.send(0x40,cfg)
            step.update(reply='received', native_status=code)
            if body and len(body)%512==0:
                step['transport_stage'] = 'cp_read_terminator'
                target=self.backend.channel.target
                tail=bytes(target.device.read(target.endpoint_in,512,timeout=10000))
                if tail:raise DeviceError('FL23 CP 数据终止包异常')
        except BaseException:
            self.backend._fl23_transport_uncertain=True;raise
        if code or (writing and body) or (not writing and len(body)!=row['bytes']):
            step['reply'] = 'rejected' if code else 'invalid'
            raise DeviceError('FL23 CP 参数传输未确认')
        save_json(prefix.with_suffix('.result.json'),dict(code=code,bytes=len(body),sha256=sha(body)))
        step['reply'] = 'accepted'
        return body
    def units(self):
        result=[]
        for index,row in enumerate(self.package.recipe['cp_units']):
            a,b=self.cp_unit(row),self.cp_unit(row)
            first,second=sha(a),sha(b)
            if a!=b or first not in (row['before_sha256'],row['after_sha256']):
                consistent=a==b
                detail=dict(unit_index=index,unit_bytes=row['bytes'],read_consistent=consistent,
                    reason='unsupported-content' if consistent else 'unstable-read',
                    actual_sha256=first,second_sha256=second,
                    expected_original_sha256=row['before_sha256'],expected_enabled_sha256=row['after_sha256'])
                message=('FL23 CP 参数内容不属于已验证版本；USB 读取已完成，请保留记录并上传异常报告，'
                         '不要反复连接、解锁或手动修改守卫。' if consistent else
                         'FL23 CP 参数连续两次读取不一致；请保留本次记录并上传异常报告，暂不能继续修改。')
                exc=DeviceError(message+'（参数组 '+str(index)+'，'+str(row['bytes'])+' 字节）')
                exc.cp_unit_failure=detail
                raise exc
            result.append(a)
        return result
    def selection(self):
        step = self.trace.start('read_selection')
        step['request'] = 'attempted'
        code,value=self.backend.channel.send(0x40,struct.pack('<HHI',0x603,1,0x02cf036f))
        step.update(reply='rejected' if code else 'received', native_status=code)
        if code or len(value)!=1 or value[0] not in (*range(16),17,18):
            if not code:
                step['reply'] = 'invalid'
            raise DeviceError('FL23 当前外观选择无法确认')
        step['reply'] = 'accepted'
        return value[0]
    def ap_values(self):
        # The normal/MR keys already verified for all six custom slots in
        # current/still/movie groups, plus the native main selection pair.
        specs=[(base+2*i+attribute,13 if attribute else 1)
            for base in (0x02cf0ccc,0x02cf0fa9,0x02cf0fc9)
            for i in range(6) for attribute in (0,1)]
        specs.extend(((0x02cf036f,1),(0x02cf0370,13)))
        values={}
        for ordinal,(key,width) in enumerate(specs):
            step = self.trace.start('read_ap_setting', parameter_index=ordinal)
            step['request'] = 'attempted'
            try:code,value=self.backend.channel.send(0x40,struct.pack('<HHI',0x603,1,key))
            except BaseException:
                self.backend._fl23_transport_uncertain=True;raise
            step.update(reply='rejected' if code else 'invalid' if len(value)!=width else 'accepted',
                        native_status=code)
            if code or len(value)!=width:raise DeviceError('FL23 原有外观／MR 设置读取未确认')
            values[hex(key)]=value.hex()
        return values
    def cine_ei_values(self):
        # Fixed Backup keys verified on A6700 2.00:
        # - 0x02cf1018 (1B): PRM 0x467 setting_log_shooting (0=Off, 1=Flexible ISO, 2=Cine EI Quick, 3=Cine EI)
        # - 0x02cf0427..0x02cf0437 (4B LE): 10 movie custom keys (0x03ea = Base ISO Switch / model 0x046b)
        log_reads=[]
        for attempt in range(2):
            step = self.trace.start('read_cine_log_setting', parameter_index=attempt)
            step['request'] = 'attempted'
            try:code,value=self.backend.channel.send(0x40,struct.pack('<HHI',0x603,1,0x02cf1018))
            except BaseException:
                self.backend._fl23_transport_uncertain=True;raise
            step.update(reply='rejected' if code else 'invalid' if len(value)!=1 else 'accepted',
                        native_status=code)
            if code or len(value)!=1:raise DeviceError('Cine EI Log拍摄保存值读取未确认')
            log_reads.append(value[0])
        if log_reads[0]!=log_reads[1]:
            raise DeviceError('Cine EI Log拍摄保存值在读取期间发生变化，请等待保存后重试。')
        movie_key_backup_ids=(
            0x02cf0427,0x02cf0428,0x02cf0429,0x02cf0430,0x02cf0431,
            0x02cf0432,0x02cf0433,0x02cf0435,0x02cf0436,0x02cf0437,
        )
        key_values={}
        for ordinal,key in enumerate(movie_key_backup_ids):
            step = self.trace.start('read_cine_key_setting', parameter_index=ordinal)
            step['request'] = 'attempted'
            try:code,value=self.backend.channel.send(0x40,struct.pack('<HHI',0x603,1,key))
            except BaseException:
                self.backend._fl23_transport_uncertain=True;raise
            step.update(reply='rejected' if code else 'invalid' if len(value)!=4 else 'accepted',
                        native_status=code)
            if code or len(value)!=4:raise DeviceError('视频自定义键保存值读取未确认')
            key_values[hex(key)]=int.from_bytes(value,'little')
        return dict(log_shooting=log_reads[0],movie_keys=key_values)


def inspect(session):
    before=session.blocks();detail,_=plan_blocks(session.package,before,'inspect')
    units=session.units();file=session.file();audit=session.file(5);selected=session.selection()
    menu=session.inspect_menu_ui() if getattr(session.package,'menu_ui',None) is not None and hasattr(session,'inspect_menu_ui') else None
    file['owned_mask']=audit['mask']
    unit_enabled=all(sha(value)==row['after_sha256'] for row,value in zip(session.package.recipe['cp_units'],units))
    unit_original=all(sha(value)==row['before_sha256'] for row,value in zip(session.package.recipe['cp_units'],units))
    flags=file.get('flags',1) if file['present'] else 0
    native_state=detail.get('native_fl23')
    legacy_gamma_enabled=(
        native_state=='disabled' and detail.get('cp_legacy_gamma',False)
        and file.get('revision',1)<=6
    )
    fl23_blocks_enabled=(
        (detail['cp']=='enabled' and native_state in (None,'enabled'))
        or legacy_gamma_enabled
    )
    enabled=detail['startup']=='enabled' and fl23_blocks_enabled and unit_enabled and bool(flags&1)
    disabled=detail['cp']=='disabled' and native_state in (None,'disabled') and unit_original and (
        (detail['startup']=='disabled' and not file['owned_mask']) or
        (detail['startup']=='enabled' and file['present'] and not (flags&1)))
    if hasattr(session.package,'carriers') and len(session.package.carriers)>1:
        detail['flags']=flags if detail['startup']=='enabled' else 0
        detail['names_state']=(('enabled' if flags&2 else 'disabled') if detail['startup']=='enabled' and file['present'] else
            ('disabled' if detail['startup']=='disabled' and not file['owned_mask'] else 'partial'))
        if 4 in session.package.carriers:
            menu_state=menu['state'] if menu is not None else ('enabled' if (flags&4 and detail['startup']=='enabled' and file['present']) else 'disabled')
            if detail['startup']=='enabled' and file['present'] and (flags&4) and menu_state=='enabled':
                detail['custom_sound_state']='enabled'
            elif menu_state=='disabled' and ((detail['startup']=='disabled' and not file['owned_mask']) or (detail['startup']=='enabled' and file['present'] and not (flags&4))):
                detail['custom_sound_state']='disabled'
            else:
                detail['custom_sound_state']='partial'
            detail['menu']=menu
        if 8 in session.package.carriers:
            detail['cine_ei_state']=(('enabled' if flags&8 else 'disabled') if detail['startup']=='enabled' and file['present'] else
                ('disabled' if detail['startup']=='disabled' and not file['owned_mask'] else 'partial'))
    state='enabled' if enabled else 'disabled' if disabled else 'partial'
    row=dict(id='fl23',name='FL2／FL3 创意外观',state=state,available=True)
    if file['present'] and file.get('revision') and flags:
        detail['observed_carrier_revision'] = file['revision']
        if flags & 1 and state == 'partial' and unit_original and fl23_blocks_enabled and detail['startup'] == 'enabled':
            row['reinstallable'] = True
            row['inspection_note'] = '已识别载体与原始 CP 参数组合，可确认后关闭并重装本版。'
    carrier_target=getattr(session.package,'manifest',{}).get('carrier_revision',1)
    fl23_target=_feature_target_revision('fl23', carrier_target)
    installed=file.get('revision',1) if enabled else 0 if disabled else None
    update_available=enabled and (installed<fl23_target or bool(detail.get('fl23_cp_update_pending')))
    row.update(installed_revision=installed,target_revision=fl23_target,
        carrier_target_revision=carrier_target,
        update_available=update_available,
        update_state=('available' if update_available else 'current') if enabled else 'uninstalled' if disabled else 'unknown')
    return row,detail,before,units,file,selected


def _whole_package_close(selected, valid_ids, observed, detail, file):
    """A complete removal needs no inference about an unselected option.

    Called only after fixed-sector/CP/file/menu readers validated every owned
    byte. This never accepts unknown content or a pending carrier upload.
    """
    states = {'enabled', 'disabled', 'partial'}
    menu = detail.get('menu')
    supported_flags = sum({'fl23':1, 'creative_look_names':2, 'custom_shutter_sound':4, 'cine_ei':8}[i] for i in valid_ids)
    installed = {row['id'] for row in observed if row.get('state') != 'disabled'}
    return bool(
        'fl23' in selected and installed <= set(selected) <= set(valid_ids)
        and any(row.get('state') == 'partial' for row in observed)
        and all(row.get('state') in states for row in observed)
        and detail.get('startup') in states and detail.get('cp') in states
        and detail.get('native_fl23') in (None, *states)
        and type(file.get('owned_mask')) is int and not file['owned_mask'] & ~5
        and (not file['present'] or (type(file.get('flags')) is int and 1 <= file['flags'] <= supported_flags
                                     and not file['flags'] & ~supported_flags))
        and ('custom_shutter_sound' not in valid_ids or (isinstance(menu,dict) and menu.get('state') in states)))


def _package_observation(row, detail, file, units, package):
    """Scalar evidence only: never attach sectors, CP bytes or carrier data."""
    return dict(fl23_state=row.get('state'), startup=detail.get('startup'), cp=detail.get('cp'), native_fl23=detail.get('native_fl23'),
                names_state=detail.get('names_state'), custom_sound_state=detail.get('custom_sound_state'),
                cine_ei_state=detail.get('cine_ei_state'),
                carrier_present=bool(file['present']), carrier_flags=file.get('flags', 0),
                active_flags=detail.get('flags', 0), owned_mask=file.get('owned_mask', 0),
                carrier_revision=file.get('revision', 0),
                cp_unit_states=[('original' if sha(value)==spec['before_sha256'] else
                                 'enabled' if sha(value)==spec['after_sha256'] else 'unknown')
                                for spec,value in zip(package.recipe['cp_units'], units)],
                menu_state=(detail.get('menu') or {}).get('state'),
                menu_parts=[dict(part=p.get('part'),state=p.get('detail',{}).get('state'))
                            for p in (detail.get('menu') or {}).get('parts',[])])


def pause_startup_branches(package,before):
    """Pause only the two existing activation instructions for a file update."""
    after=list(before);branches=[]
    for i,entry in enumerate(package.profile.entries):
        if not entry.get('boot_entry'):continue
        if entry['device'] not in (0,1) or len(entry['edits'])!=1:raise DeviceError('FL23 启动入口结构不匹配')
        edit=entry['edits'][0];at=edit['offset'];old=bytes.fromhex(edit['disabled']);on=bytes.fromhex(edit['enabled'])
        if len(old)!=4 or len(on)!=4 or before[i][at:at+4]!=on:raise DeviceError('FL23 更新前启动入口状态不完整')
        raw=bytearray(before[i]);raw[at:at+4]=old;after[i]=bytes(raw);branches.append(entry['device'])
    if sorted(branches)!=[0,1]:raise DeviceError('FL23 更新需要已知的两个启动入口')
    return after


def require_stock_values(values):
    # Preserve custom settings, rather than clearing an entire settings bank.
    for key,value in values.items():
        raw=bytes.fromhex(value)
        if len(raw)==1 and raw[0]>(15 if key==hex(0x02cf036f) else 9):
            raise DeviceError('请先将当前外观及使用FL2／FL3的自定义槽切回原有外观，再完整卸载。')


def require_stock_cine_ei_values(values):
    log_mode=values.get('log_shooting')
    if type(log_mode) is not int or log_mode not in (0,1):
        raise DeviceError('请先在相机「菜单 → 拍摄 → 影像质量/记录 → Log拍摄设置」中将 Log拍摄 切回「关」或「灵活ISO」，正常关机保存后再关闭 Cine EI。')
    movie_keys=values.get('movie_keys',{})
    if any(value==0x03ea for value in movie_keys.values()):
        raise DeviceError('请先在相机「设置 → 操作自定义 → [视频]自定义键/转盘设置」中取消所有「Base ISO切换」按键绑定，再关闭 Cine EI。')


def update_units(session,units,action,*,trace=None):
    """Restore or enable only fixed CP deltas, preserving original AP/MR values."""
    wanted='after_sha256' if action=='unlock' else 'before_sha256'
    destination='enabled' if action=='unlock' else 'disabled'
    source='disabled' if action=='unlock' else 'enabled'
    specs=session.package.recipe['cp_units']
    if all(sha(value)==row[wanted] for row,value in zip(specs,units)):return
    ap_before=session.ap_values()
    if action=='close':require_stock_values(ap_before)
    save_json(session.directory/'ap-before.json',ap_before)
    for row,current in zip(specs,units):
        if sha(current)==row[wanted]:continue
        if session.cp_unit(row)!=current:raise DeviceError('FL23 CP 参数写前发生变化')
        target=bytearray(current)
        for edit in row['edits']:
            at=edit['offset'];old=bytes.fromhex(edit[source]);new=bytes.fromhex(edit[destination])
            if target[at:at+len(old)]!=old:raise DeviceError('FL23 CP 参数字段变化')
            target[at:at+len(old)]=new
        if sha(target)!=row[wanted]:raise DeviceError('FL23 CP 参数目标校验失败')
        session.cp_unit(row,bytes(target))
        if session.cp_unit(row)!=target:raise DeviceError('FL23 CP 参数独立回读失败')
    cfg=struct.pack('<HHH',0x603,3,0x2a4)
    save_json(session.directory/'cp-save-intent.json',dict(action=action,request_hex=cfg.hex(),unit_sha256=[r[wanted] for r in specs]))
    step = trace.start('cp_save') if trace is not None else {}
    step['request'] = 'attempted'
    try:code,body=session.backend.channel.send(0x40,cfg)
    except BaseException:
        session.backend._fl23_transport_uncertain=True;raise
    step.update(reply='rejected' if code else 'invalid' if body else 'accepted', native_status=code)
    if code or body:raise DeviceError('FL23 CP 保存回复未确认')
    saved=session.units()
    if any(sha(value)!=row[wanted] for row,value in zip(specs,saved)):
        raise DeviceError('FL23 保存后 CP 参数状态不一致')
    ap_after=session.ap_values();save_json(session.directory/'ap-after.json',ap_after)
    if ap_after!=ap_before:raise DeviceError('FL23 CP 保存改变了原有外观／MR 设置')


def perform(backend,action,directory,progress=lambda _:None,features=None,*,validate_close=False,validate_unlock=False,defer_cine_ei_setting_reset=False):
    """Caller holds device lock; install is journaled, never auto-replayed."""
    if (action not in ('inspect','unlock','close','recover-custom-sound')
            or ((validate_close or validate_unlock) and action!='inspect')
            or (validate_close and validate_unlock)):
        raise ValueError('未知创意外观操作')
    package=Package()
    if len(getattr(package,'carriers',{}))>1:
        return perform_options(package,backend,action,directory,progress,features,
                               validate_close=validate_close,validate_unlock=validate_unlock,
                               defer_cine_ei_setting_reset=defer_cine_ei_setting_reset)
    if action=='recover-custom-sound':raise DeviceError('当前功能包不支持自定义快门声无损恢复')
    if features is not None and set(features)!={'fl23'}:raise DeviceError('中文名称安装组件尚未准备完成')
    run=Path(directory)/'runs'/('fl23-'+uuid.uuid4().hex)
    make_directory(run)
    trace = PackageTrace()
    result=dict(action=action,status='error',device_access=True,write_attempted=False,verified=False,
        service_restore_verified=False,
        run_directory=str(run),feature='fl23',profile_sha256=package.profile.digest,full_backup=False)
    progress = _transaction_progress(progress, result)
    try:
        with service_files(backend,run,trace=trace) as invoke:
            session=Session(package,backend,invoke,run)
            session.trace = trace
            progress('正在读取 FL2／FL3 固定代码、参数与载荷状态…')
            row,detail,before,units,file,selected=inspect(session)
            result['plan']=dict(compatible=True,features=[row],read_sectors=len(package.profile.entries)+len(package.recipe['guards']),
                read_bytes=(len(package.profile.entries)+len(package.recipe['guards']))*512,selected_features=['fl23'],changed_bytes=0)
            if action=='close' or validate_close:
                require_stock_values(session.ap_values())
                if not file['owned_mask'] and detail['startup']!='disabled':
                    raise DeviceError('当前是旧研究启动版本，请先完成 FL2／FL3 安装迁移，再使用本版关闭。')
                result['close_ready']=True
            if action=='inspect':result['status']='inspected'
            elif (action=='unlock' and row['state']=='enabled') or (action=='close' and row['state']=='disabled'):
                result.update(status='no-op',verified=True,final_features=[row])
            else:
                if action=='close' and selected in (17,18):raise DeviceError('请先在相机把创意外观切回 ST，再关闭 FL2／FL3。')
                if action=='close' and not file['owned_mask'] and detail['startup']!='disabled':
                    raise DeviceError('当前是旧研究启动版本，请先完成 FL2／FL3 安装迁移，再使用本版关闭。')
                if action=='close':require_stock_values(session.ap_values())
                detail,after=plan_blocks(package,before,action)
                save_json(run/'preimages.json',dict(sectors=[s.hex() for s in before],cp_units=[v.hex() for v in units],full_backup=False))
                intent = dict(action=action,profile_sha256=package.profile.digest,changed_bytes=detail['changed_bytes'])
                save_json(run/'write-intent.json',intent)
                result['write_intent'] = intent
                result['write_attempted']=True
                if action=='unlock':
                    trace.phase = 'carrier_replace'
                    if not file['present']:
                        progress('正在分段安装 FL2／FL3 外部载荷…');session.file(1)
                        for at in range(0,len(package.carrier),65536):session.file(2,at,package.carrier[at:at+65536])
                        session.file(3)
                    # Independent file reads, not the commit ACK, establish
                    # the installed carrier before any startup entry changes.
                    observed=b''.join(session.file(0,at,length=min(65536,len(package.carrier)-at))['data'] for at in range(0,len(package.carrier),65536))
                    if observed!=package.carrier:raise DeviceError('FL23 载荷独立回读失败')
                    trace.phase = 'cp_update'
                    update_units(session,units,'unlock',trace=trace)
                else:
                    # Make persistent startup inert before removing its CP
                    # dependencies. All stages remain in this locked session.
                    inert=[target if row['device']!=2 else current
                           for row,current,target in zip(package.profile.entries,before,after)]
                    if inert!=before:
                        trace.phase = 'startup_pause'
                        progress('正在撤回 FL23 AP／WBI 启动入口…')
                        session.blocks(before,inert)
                        if session.blocks()!=inert:raise DeviceError('FL23 启动入口撤回独立回读失败')
                        before=inert
                    progress('正在恢复 FL23 专属 CP 参数…')
                    trace.phase = 'cp_update'
                    update_units(session,units,'close',trace=trace)
                if before!=after:
                    trace.phase = 'startup_commit'
                    progress('正在提交 FL2／FL3 代码与启动入口…')
                    session.blocks(before,after)
                    if session.blocks()!=after:raise DeviceError('FL23 代码独立回读不一致')
                if action=='close':
                    trace.phase = 'carrier_clear'
                    progress('正在清除已校验的 FL23 功能包及停用副本…')
                    session.file(6)
                    if session.file(5)['mask']:raise DeviceError('FL23 功能包清除后仍有残留')
                trace.phase = 'final_verify'
                final,_,_,_,_,_=inspect(session)
                wanted='enabled' if action=='unlock' else 'disabled'
                if final['state']!=wanted:raise DeviceError('FL23 最终安装状态不一致')
                result['plan']['changed_bytes']=detail['changed_bytes']
                result.update(status='completed',verified=True,final_features=[final],restart_required=True)
                progress('FL2／FL3 写入及独立回读通过；冷启动后检查菜单和成像。')
        result['service_restore_verified']=True
    except BaseException as exc:
        observe_exception(exc)
        result.update(status='uncertain' if result['write_attempted'] else 'error',error=str(exc) or type(exc).__name__)
        if isinstance(getattr(exc, 'transaction_failure', None), dict):
            result['transaction_failure'] = exc.transaction_failure
        if isinstance(getattr(exc, 'cp_unit_failure', None), dict):
            result['cp_unit_failure'] = exc.cp_unit_failure
    result.update(transaction_phase=trace.phase, request_steps=list(trace.steps))
    save_json(run/'result.json',result)
    return result


def _upload_and_verify_carrier(session,file,carrier,target,repair_update,progress):
    if file.get('owned_mask',0)&2:raise DeviceError('存在未完成的共享常驻载体暂存事务，未重复上传')
    progress('正在更新共享常驻功能载体…' if repair_update else '正在安装所选共享常驻功能组合…');session.file(1,flags=target)
    for at in range(0,len(carrier),65536):session.file(2,at,carrier[at:at+65536],flags=target)
    session.file(3,flags=target)
    data=b''.join(session.file(0,at,length=min(65536,len(carrier)-at),flags=target)['data'] for at in range(0,len(carrier),65536))
    if data!=carrier:raise DeviceError('共享常驻功能载体独立回读失败')


def perform_options(package,backend,action,directory,progress,features=None,*,validate_close=False,validate_unlock=False,defer_cine_ei_setting_reset=False):
    """One shared loader, independent flags 1..15, CP for FL23, 23-sector menu-ui + /setting/csnd wipe for custom sound, boot-mounted RAM for Cine EI."""
    from .creative_looks import FEATURES,FEATURE_IDS
    has_custom=4 in getattr(package,'carriers',{})
    has_cine_ei=8 in getattr(package,'carriers',{})
    valid_ids=tuple(
        fid for fid in FEATURE_IDS
        if fid in ('fl23','creative_look_names')
        or (fid=='custom_shutter_sound' and has_custom)
        or (fid=='cine_ei' and has_cine_ei)
    )
    bits={'fl23':1,'creative_look_names':2,'custom_shutter_sound':4,'cine_ei':8}
    default_features=('custom_shutter_sound',) if action=='recover-custom-sound' else ('fl23',)
    selected=tuple(features or default_features)
    if (action not in ('inspect','unlock','close','recover-custom-sound')
            or not set(selected)<=set(valid_ids)
            or len(set(selected))!=len(selected)):
        raise ValueError('未知或重复的功能包选项')
    run=Path(directory)/'runs'/('looks-'+uuid.uuid4().hex);make_directory(run)
    trace = PackageTrace()
    result=dict(action=action,status='error',device_access=True,write_attempted=False,verified=False,
        service_restore_verified=False,
        run_directory=str(run),selected_features=list(selected),profile_sha256=package.profile.digest,full_backup=False)
    progress = _transaction_progress(progress, result)
    def rows(row,detail):
        items=[row,dict(id='creative_look_names',name=FEATURES[1]['name'],state=detail['names_state'],available=True)]
        if has_custom:
            items.append(dict(id='custom_shutter_sound',name=FEATURES[2]['name'],requires=['sound'],
                              state=detail['custom_sound_state'],available=True))
        if has_cine_ei:
            items.append(dict(id='cine_ei',name=FEATURES[3]['name'],state=detail['cine_ei_state'],available=True))
        carrier_target = getattr(package, 'manifest', {}).get('carrier_revision', 1)
        revision = detail.get('observed_carrier_revision')
        in_place_rev12_sound_upgrade = bool(
            carrier_target == 13
            and revision == 12
            and (detail['flags'] & 4)
            and all(item['state'] in ('enabled', 'disabled') for item in items)
            and detail.get('startup') == 'enabled'
        )
        for item in items:
            item_target = _feature_target_revision(item['id'], carrier_target)
            if revision and (bits[item['id']] & detail['flags']):
                item['observed_carrier_revision'] = revision
                item['target_revision'] = item_target
                item['carrier_revision_label'] = (
                    '历史载体' if revision < item_target else
                    '本版载体' if revision <= carrier_target else '机身载体'
                )
            if item['id'] == 'custom_shutter_sound' and in_place_rev12_sound_upgrade and item['state'] == 'enabled':
                item['reinstall_required'] = False
                item['in_place_update'] = True
                item['update_available'] = True
                item['inspection_note'] = '可原位无损升级至 2 秒变长快门声（修订 13），完整保留现有 1～10 号音频槽。'
            else:
                needs_reinstall = bool(
                    item.get('reinstallable') or
                    (item['state'] == 'enabled' and revision and revision < item_target)
                )
                item['reinstall_required'] = needs_reinstall
                item['in_place_update'] = False
                if needs_reinstall:
                    item['update_available'] = True
        return items
    try:
        with service_files(backend,run,trace=trace) as invoke:
            session=Session(package,backend,invoke,run)
            session.trace = trace
            progress('正在读取共享常驻功能载体、参数与菜单状态…')
            row,detail,before,units,file,main=inspect(session)
            observed=rows(row,detail)
            result['package_observation'] = _package_observation(row, detail, file, units, package)
            menu_read_sectors=sum(p['manifest']['sector_count'] for p in package.menu_ui['parts']) if getattr(package,'menu_ui',None) else 0
            total_read_sectors=len(package.profile.entries)+len(package.recipe['guards'])+menu_read_sectors
            result['plan']=dict(compatible=True,features=observed,selected_features=list(selected),
                read_sectors=total_read_sectors,read_bytes=total_read_sectors*512,changed_bytes=0)
            legacy_condition=(
                'fl23' in selected and detail['startup']=='disabled' and not file['present']
                and not (file['owned_mask']&~4) and any(r['state']=='partial' for r in observed)
            )
            custom_only_partial=(
                has_custom and 'custom_shutter_sound' in selected
                and all(r['state'] in ('enabled','disabled') for r in observed if r['id']!='custom_shutter_sound')
                and detail.get('custom_sound_state')=='partial'
                and (file['present'] or detail['startup']=='disabled')
            )
            known_original_units = (
                row.get('reinstallable') and 'fl23' in selected
                and all(r['state'] in ('enabled', 'disabled') for r in observed if r['id'] != 'fl23')
            )
            current=detail['flags']
            target=current
            planned_action = 'unlock' if validate_unlock else 'close' if validate_close else action
            whole_close = planned_action == 'close' and _whole_package_close(selected, valid_ids, observed, detail, file)
            result['package_observation']['whole_close_ready'] = whole_close
            if planned_action != 'inspect':
                for feature in selected:
                    bit=bits[feature]
                    target=(target|bit) if planned_action=='unlock' else (target&~bit)
            # A missing startup/carrier can hide an installed sound menu. Never
            # infer consent to repair that menu or erase its slots from selecting
            # another shared option, including the legacy FL23 cleanup path.
            menu_needs_work=has_custom and (
                (bool(target&4) and detail.get('custom_sound_state')!='enabled') or
                (not (target&4) and (bool(current&4) or detail.get('custom_sound_state')!='disabled'))
            )
            if (planned_action in ('unlock','close') and menu_needs_work
                    and 'custom_shutter_sound' not in selected):
                raise DeviceError('自定义快门声菜单处于待处理状态，本次未选择该功能，未开始修改。'
                                  '请同时选中相关已安装或部分安装的共享功能完整关闭后再安装；'
                                  '关闭自定义快门声会清空十槽音频和设置，请先保留原始音频。')
            candidate=package.carriers.get(target)
            refused_digest=_INCOMPATIBLE_MENU_CARRIERS.get(target)
            blocked=(planned_action!='inspect' and candidate is not None and refused_digest
                     and sha(candidate)==refused_digest)
            if (not blocked and planned_action=='unlock' and any(r['state']=='partial' for r in observed)
                    and not custom_only_partial):
                raise DeviceError('共享功能包处于部分安装，未开始解锁任何所选功能。'
                                  '请先同时选中已安装或部分安装的共享功能完整关闭（关闭自定义快门声会清空声音槽），重新检查后再安装。'
                                  '若完整关闭仍被拦截，请保留记录并上传异常报告。')
            if not blocked and planned_action=='close':
                if any(r['state']=='partial' for r in observed) and not legacy_condition and not custom_only_partial and not known_original_units and not whole_close:
                    raise DeviceError('共享功能包处于部分安装，未开始关闭任何所选功能。'
                                      '请同时选中显示已安装或部分安装的共享功能（FL2／FL3、创意外观中文名称、自定义快门声、Cine EI／Cine EI快速）完整关闭；'
                                      '未启用项不用选，关闭自定义快门声会清空声音槽。若仍被拦截，请保留记录并上传异常报告。')
                if 'fl23' in selected:
                    require_stock_values(session.ap_values())
                if 'cine_ei' in selected and not (validate_close and defer_cine_ei_setting_reset):
                    require_stock_cine_ei_values(session.cine_ei_values())
                result['close_ready']=True
            if blocked:
                result['plan']['compatible']=False
                error='当前版本的 FL2／FL3 与自定义快门声共用菜单入口，联合冷启动校验失败。'
                if planned_action=='close':
                    error+='请同时关闭 FL2／FL3 或自定义快门声。'
                result.update(error=error, after_flags=target)
            elif action=='inspect':
                result['status']='inspected'
            elif action=='recover-custom-sound':
                if not (has_custom and file['present'] and detail['startup']!='disabled'
                        and bool(current&4) and detail.get('custom_sound_state')=='enabled'):
                    raise DeviceError('自定义快门声尚未完整安装或菜单结构不完整，不能执行无损清锁恢复；未写入任何数据。')
                from .custom_sound_native import load_custom_sound_payload
                load_custom_sound_payload()
                target_rev=getattr(package,'manifest',{}).get('carrier_revision',1)
                installed_rev=file.get('revision',1)
                repair_update=installed_rev<target_rev or bool(current&1 and detail.get('cp_update_pending'))
                carrier=package.carriers.get(current)
                if carrier is None:raise DeviceError('当前功能组合缺少对应常驻载荷')
                has_native_fl23=any(_entry_scope(e)=='native_fl23' for e in package.profile.entries)
                _,on_blocks=plan_blocks(package,before,'unlock')
                _,off_blocks=plan_blocks(package,before,'close')
                after_blocks=[
                    (on_blocks if (current&1 if _entry_scope(entry) in ('cp_fl23','native_fl23') else current) else off_blocks)[i]
                    for i,entry in enumerate(package.profile.entries)
                ]
                blocks_upgrade=repair_update and after_blocks!=before
                inert=pause_startup_branches(package,before) if repair_update else before
                changed_blocks=sum(sum(a!=b for a,b in zip(x,y)) for x,y in zip(before,after_blocks)) if repair_update else 0
                save_json(run/'preimages.json',dict(sectors=[s.hex() for s in before],cp_units=[u.hex() for u in units],full_backup=False))
                intent = dict(action=action,before_flags=current,after_flags=current,
                    selected_features=selected,carrier_sha256=sha(carrier),changed_bytes=changed_blocks,
                    package_update=repair_update,installed_revision=installed_rev,target_revision=target_rev)
                save_json(run/'write-intent.json',intent)
                result['write_intent'] = intent
                result['write_attempted']=True
                if repair_update:
                    if before!=inert:
                        trace.phase = 'startup_pause'
                        progress('正在暂停开机常驻加载入口…');session.blocks(before,inert)
                        if session.blocks()!=inert:raise DeviceError('开机加载入口暂停回读失败')
                    if has_native_fl23 and (current&1):
                        trace.phase = 'gen_ensure'
                        progress('正在校验原生启动代际日志 /setting/fl23gen…')
                        session.file(7)
                    trace.phase = 'carrier_replace'
                    _upload_and_verify_carrier(session,file,carrier,current,True,progress)
                    commit_target=after_blocks if blocks_upgrade else before
                    if inert!=commit_target:
                        trace.phase = 'startup_commit'
                        progress('正在提交更新后的常驻加载入口…');session.blocks(inert,commit_target)
                        if session.blocks()!=commit_target:raise DeviceError('代码变更独立回读失败')
                trace.phase = 'clear_sound_lock'
                progress('正在无损清除自定义快门声开机锁残留（保留全部 10 槽音频）…')
                clear_result=session.clear_pending_autoload()
                trace.phase = 'final_verify'
                final,fd,_,final_units,final_file,_=inspect(session);final_rows=rows(final,fd)
                if fd['flags']!=current or fd.get('custom_sound_state')!='enabled':
                    raise DeviceError('无损恢复后功能包最终状态不一致')
                if repair_update and (final_file.get('revision',1)<target_rev or final.get('update_available')
                                      or any(r.get('update_available') for r in final_rows if r['id'] == 'custom_shutter_sound')):
                    raise DeviceError('自定义快门声升级独立回读未通过')
                if final_units!=units:raise DeviceError('无损恢复改变了原有 CP 参数')
                result.update(status='completed',verified=True,final_features=final_rows,restart_required=True,
                    before_flags=current,after_flags=current,package_updated=repair_update,
                    custom_sound_recovered=True,markers_cleared=bool(clear_result.get('markers_cleared')))
                progress('开机锁残留已无损清除（10 槽音频完整保留）；断电重启后请确认声音菜单和实际播放。')
            else:
                legacy_close=action=='close' and (legacy_condition or whole_close)
                # Do not infer an unselected option from incomplete state.
                if any(r['state']=='partial' for r in observed) and not legacy_close and not custom_only_partial and not (action == 'close' and known_original_units):
                    raise DeviceError('功能包安装状态不完整；请先核对记录并完成恢复，未自动覆盖另一选项。')
                target_rev=getattr(package,'manifest',{}).get('carrier_revision',1)
                installed_rev=file.get('revision',1)
                repair_update=action=='unlock' and (
                    (bool(target&1) and row.get('update_available',False)) or
                    (bool(target) and file['present'] and any(
                        (bits[f]&current) and installed_rev<_feature_target_revision(f, target_rev)
                        for f in selected
                    ))
                )
                if target==current and not legacy_close and not repair_update and not menu_needs_work:
                    result.update(status='no-op',verified=True,final_features=observed)
                else:
                    if (current&1 or legacy_close) and not target&1:
                        require_stock_values(session.ap_values())
                    if has_cine_ei and (current&8 or (legacy_close and 'cine_ei' in selected)) and not target&8:
                        require_stock_cine_ei_values(session.cine_ei_values())
                    has_native_fl23=any(_entry_scope(e)=='native_fl23' for e in package.profile.entries)
                    _,on=plan_blocks(package,before,'unlock');_,off=plan_blocks(package,before,'close')
                    after=[(on if (target&1 if _entry_scope(entry) in ('cp_fl23','native_fl23') else target) else off)[i]
                           for i,entry in enumerate(package.profile.entries)]
                    has_boot_entries=sum(1 for e in package.profile.entries if e.get('boot_entry'))==2
                    startup_only_pause=(
                        not menu_needs_work and not legacy_close and detail['startup']=='enabled'
                        and ((repair_update and target==current)
                             or (has_boot_entries and bool(current) and bool(target)
                                 and bool(current&1)==bool(target&1)
                                 and not detail.get('cp_update_pending')))
                    )
                    inert=(pause_startup_branches(package,before) if startup_only_pause else
                        [off[i] if entry['device']!=2 else raw for i,(entry,raw) in enumerate(zip(package.profile.entries,before))])
                    save_json(run/'preimages.json',dict(sectors=[s.hex() for s in before],cp_units=[u.hex() for u in units],full_backup=False))
                    changed=sum(sum(a!=b for a,b in zip(x,y)) for x,y in zip(before,after))
                    intent = dict(action=action,before_flags=current,after_flags=target,selected_features=selected,
                        carrier_sha256=sha(package.carriers[target]) if target else None,changed_bytes=changed,
                        package_update=repair_update,installed_revision=row.get('installed_revision'),target_revision=row.get('target_revision'))
                    save_json(run/'write-intent.json',intent)
                    result['write_intent'] = intent
                    result['write_attempted']=True
                    if before!=inert:
                        trace.phase = 'startup_pause'
                        progress('正在暂停开机常驻加载入口…');session.blocks(before,inert)
                        if session.blocks()!=inert:raise DeviceError('开机加载入口暂停回读失败')
                        before=inert
                    if has_native_fl23 and (target&1) and (not (current&1) or repair_update or installed_rev<target_rev):
                        trace.phase = 'gen_ensure'
                        progress('正在校验原生启动代际日志 /setting/fl23gen…')
                        session.file(7)
                    if target:
                        trace.phase = 'carrier_replace'
                        carrier=package.carriers[target]
                        if file.get('flags')!=target or not file['present'] or repair_update:
                            _upload_and_verify_carrier(session,file,carrier,target,repair_update,progress)
                        else:
                            data=b''.join(session.file(0,at,length=min(65536,len(carrier)-at),flags=target)['data'] for at in range(0,len(carrier),65536))
                            if data!=carrier:raise DeviceError('共享常驻功能载体独立回读失败')
                    menu_changed=0
                    trace.phase = 'sound_menu'
                    if has_custom and getattr(package,'menu_ui',None) is not None:
                        if target&4 and detail.get('custom_sound_state')!='enabled':
                            menu_changed+=session.apply_menu_ui('unlock',progress)
                        elif not (target&4) and (bool(current&4) or detail.get('custom_sound_state')!='disabled'):
                            menu_changed+=session.apply_menu_ui('close',progress)
                            progress('正在彻底清除 /setting/csnd 所有自定义音频与状态文件…')
                            session.wipe_csnd()
                    elif has_custom and not (target&4) and bool(current&4):
                        progress('正在彻底清除 /setting/csnd 所有自定义音频与状态文件…')
                        session.wipe_csnd()
                    if (current^target)&1 or legacy_close:
                        trace.phase = 'cp_update'
                        progress('正在更新 FL2／FL3 专属 CP 依赖…')
                        update_units(session,units,'unlock' if target&1 else 'close',trace=trace)
                    if before!=after:
                        trace.phase = 'startup_commit'
                        progress('正在恢复开机常驻加载入口…' if (startup_only_pause and changed==0) else '正在提交代码变更与开机加载入口…')
                        session.blocks(before,after)
                        if session.blocks()!=after:raise DeviceError('代码变更独立回读失败')
                    if has_native_fl23 and not (target&1) and ((current&1) or legacy_close):
                        trace.phase = 'gen_clear'
                        progress('正在清理原生启动代际日志 /setting/fl23gen…')
                        session.file(8)
                    if not target:
                        trace.phase = 'carrier_clear'
                        session.file(6)
                        if session.file(5)['mask']:raise DeviceError('/setting/fl23 功能包仍有残留')
                    trace.phase = 'final_verify'
                    final,fd,_,final_units,_,_=inspect(session);final_rows=rows(final,fd)
                    if fd['flags']!=target or any(r['state']!=('enabled' if target&bits[r['id']] else 'disabled') for r in final_rows):
                        raise DeviceError('功能包组合最终状态不一致')
                    if repair_update and (final.get('update_available')
                                          or any(r.get('update_available') for r in final_rows if r['id'] in selected)):
                        raise DeviceError('功能包升级版本独立回读未通过')
                    if not (current^target)&1 and not legacy_close and final_units!=units:
                        raise DeviceError('功能包更新改变了原有 CP 参数')
                    result['plan']['changed_bytes']=changed+menu_changed
                    result.update(status='completed',verified=True,final_features=final_rows,restart_required=True,
                        before_flags=current,after_flags=target,package_updated=repair_update)
                    progress('所选功能写入及回读通过；冷启动后生效。')
        result['service_restore_verified']=True
    except BaseException as exc:
        observe_exception(exc)
        result.update(status='uncertain' if result['write_attempted'] else 'error',error=str(exc) or type(exc).__name__)
        if isinstance(getattr(exc, 'transaction_failure', None), dict):
            result['transaction_failure'] = exc.transaction_failure
        if isinstance(getattr(exc, 'cp_unit_failure', None), dict):
            result['cp_unit_failure'] = exc.cp_unit_failure
    if any(step.get('operation')=='restore_service' and step.get('reply')=='accepted' for step in trace.steps):
        result['service_restore_verified'] = True
    result.update(transaction_phase=trace.phase, request_steps=list(trace.steps))
    save_json(run/'result.json',result)
    return result
