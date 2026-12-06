"""Fixed language and custom-key observations; no setting writes or generic reads."""
from contextlib import nullcontext
import hashlib
from importlib.resources import files
import json
import struct

from .device_protocol import DeviceError

SIZE=1280
KIND=77
FTP_CHOICES=(0x4a8,0x4c7)
# Only the ten video keys whose availability is extended by exposure revision 2.
# Other keys may legally retain these stock choices after exposure is removed.
EXPOSURE_KEY_IDS=(0x614,0x615,0x616,0x61d,0x61e,0x61f,0x620,0x622,0x623,0x625)
EXPOSURE_CHOICES=(0x171,0x172,0x173)
CINE_EI_CHOICES=(0x46b,)
MANIFEST_SHA256='7a734f47e93e380389fd05c6554b662c1fb21ce5e726f992eb19150845d9beb3'


def observer_assets(root=None):
    root=root or files('a6700_unlock').joinpath('data/native')
    try:
        manifest_raw=root.joinpath('choice-state.json').read_bytes()
        if hashlib.sha256(manifest_raw).hexdigest()!=MANIFEST_SHA256:
            raise DeviceError('语言和自定义键固定读取清单身份不符')
        manifest=json.loads(manifest_raw)
        if (manifest['schema']!=1 or manifest['kind']!=KIND or manifest['response_bytes']!=SIZE or
            manifest['model']!='ILCE-6700' or manifest['firmware']!='2.00' or len(manifest['fields'])!=53):
            raise DeviceError('语言和自定义键读取组件范围不符')
        for name,digest in manifest['sources'].items():
            if '/' in name or '\\' in name or name in ('.','..'):
                raise DeviceError('读取组件源码名称无效')
            if hashlib.sha256(root.joinpath(name).read_bytes()).hexdigest()!=digest:
                raise DeviceError('读取组件源码校验失败')
        native=files('a6700_unlock').joinpath('native/choice_state.c').read_bytes()
        if (hashlib.sha256(native).hexdigest()!=manifest['native_source_sha256'] or
            native not in root.joinpath('choice-state-source.c').read_bytes()):
            raise DeviceError('语言和自定义键读取组件尚未按当前源码重建')
        binary=root.joinpath('choice-state.elf').read_bytes()
        if len(binary)>1048572 or hashlib.sha256(binary).hexdigest()!=manifest['payload_sha256']:
            raise DeviceError('读取组件二进制校验失败')
        return binary,manifest
    except (OSError,KeyError,ValueError,TypeError) as exc:
        raise DeviceError('语言和自定义键读取组件缺失或损坏') from exc


def observer_request(nonce):
    from .close_state import observer_request as checked_request
    raw=bytearray(checked_request(nonce))
    struct.pack_into('<I',raw,24,KIND);struct.pack_into('<I',raw,36,SIZE)
    return bytes(raw)


def parse_observer(raw,nonce,manifest):
    from .close_state import CloseStateError
    if len(raw)!=44+SIZE:raise CloseStateError('选择状态回复长度不符','reply_length')
    head=struct.unpack_from('<4sI16sIIQI',raw)
    if head[:3]!=(b'A67B',1,bytes.fromhex(nonce)) or head[4:]!=(KIND,0,SIZE):
        raise CloseStateError('选择状态回复不属于本次请求','reply_identity')
    if head[3]:raise CloseStateError('选择状态原生读取未通过','native_rejected',head[3])
    words=struct.unpack_from('<32Q',raw,44);fields=manifest['fields']
    if (words[0]!=1 or not 0<words[1]<1<<31 or not 0<words[2]<1<<31 or
        not 0<words[3]<0x8000000000-0x15000000 or words[3]&4095 or
        words[4:8]!=(2,len(fields),len(manifest['guards']),0) or any(words[8:]) or len(fields)!=53):
        raise DeviceError('选择状态双读或代码身份未确认')
    rows={}
    for index,field in enumerate(fields):
        identifier,width,current,shadow=struct.unpack_from('<4I',raw,300+index*16)
        if identifier!=field['id'] or width!=4 or identifier in rows:
            raise DeviceError('选择状态字段不符')
        # The adjacent model slot is not the saved Backup value. Native menu
        # getters read the first word; model setters can change it without
        # updating the adjacent word (e.g. appFw 235fbdc..235fc08). Both words
        # remain covered by native double-read stability. Persistence below
        # is established from the independently bound Backup descriptor.
        rows[identifier]=current
    if any(raw[300+len(fields)*16:]):raise DeviceError('选择状态包含额外数据')
    if set(rows)!=set(r['id'] for r in fields) or any(rows[i]>=16 for i in (0x17,0x18)) or rows[0x5ea]>=34:
        raise DeviceError('选择状态枚举无效')
    return dict(camera_idle=rows[0x17]==rows[0x18]==0,values=rows)


def observe(backend,invoke,run,features,nonce,assets,*,trace=None):
    """Caller holds the existing device lock and service-file transaction."""
    from .fl23_package import save_bytes
    from .close_state import CloseStateError
    from .operations import save_json
    binary,manifest=assets
    config=observer_request(nonce);save_bytes(run/'choice-request.bin',config)
    def attempt(operation, **fields):
        return trace.attempt(operation, **fields) if trace is not None else nullcontext({})

    def read_choices(operation, filename):
        with attempt(operation) as step:
            raw=invoke(binary,config)
            step['reply'] = 'received'
            save_bytes(run/filename,raw)
            try:
                state = parse_observer(raw,nonce,manifest)
            except DeviceError as exc:
                step['reply'] = ('rejected' if getattr(exc, 'close_observation', {}).get('reason') == 'native_rejected'
                                 else 'invalid')
                raise
            step['reply'] = 'accepted'
            return state

    state=read_choices('observe_choices', 'choice-reply.bin');values=state.pop('values')
    fields=[r for r in manifest['fields'] if
            ('native_english' in features and r['id']==0x5ea) or
            ('ftp' in features and r['id']>0x5ea) or
            (('exposure' in features or 'cine_ei' in features) and r['id'] in EXPOSURE_KEY_IDS)]
    saved={};observations=[];mismatched=None
    enum_values=manifest['enum_conversion']['backup_by_model']
    model_by_backup={value:index for index,value in enumerate(enum_values)}
    for field in fields:
        parameter_index = manifest['fields'].index(field)
        reads=[]
        for _ in range(2):
            with attempt('read_saved_choice', parameter_index=parameter_index) as step:
                try:code,raw=backend.channel.send(0x40,struct.pack('<HHI',0x603,1,field['backup_key']))
                except BaseException:
                    backend._fl23_transport_uncertain=True
                    raise
                step.update(reply='rejected' if code else 'accepted', native_status=code)
                if code or len(raw)!=field['backup_width']:
                    if not code:
                        step['reply'] = 'invalid'
                    raise CloseStateError('选择设置保存值读取未确认','saved_read_invalid',code,
                                          parameter_index=parameter_index)
            reads.append(int.from_bytes(raw,'little'))
        normalized=([model_by_backup.get(value) for value in reads] if field['id']>0x5ea else reads)
        observations.append(dict(parameter_id=field['id'],current=values[field['id']],saved_reads=reads,
                                 normalized_saved_reads=normalized))
        save_json(run/('choice-saved-%04x.json'%field['id']),observations[-1])
        if reads[0]!=reads[1]:
            raise CloseStateError('选择设置保存值在读取期间发生变化','saved_read_changed',parameter_index=parameter_index)
        if any(value is None for value in normalized):
            raise CloseStateError('选择设置保存值不在原厂枚举转换表中','saved_read_invalid',parameter_index=parameter_index)
        if mismatched is None and normalized[0]!=values[field['id']]:
            mismatched = parameter_index
        saved[field['id']]=normalized[0]
    save_json(run/'choice-saved-observation.json',dict(fields=observations,complete=True))
    confirmed=read_choices('confirm_choices', 'choice-confirmation.bin')
    if confirmed['values']!=values or confirmed['camera_idle']!=state['camera_idle']:
        raise CloseStateError('读取保存值期间机身选择已变化，请重新检查','choice_changed')
    if mismatched is not None:
        raise CloseStateError('选择设置的运行值和保存值不一致，请等待保存后重新检查','model_saved_mismatch',
                              parameter_index=mismatched)
    state['features']={}
    if 'native_english' in features:
        value=saved[0x5ea]
        label='chinese' if value==25 else 'english' if value==0 else 'other'
        state['features']['native_english']=dict(current=label,saved=label,verified=True)
    if 'ftp' in features:
        state['features']['ftp']=dict(custom_keys_released=all(
            v not in FTP_CHOICES for i,v in saved.items() if i>0x5ea))
    if 'exposure' in features:
        state['features']['exposure']=dict(custom_keys_released=all(
            saved[identifier] not in EXPOSURE_CHOICES for identifier in EXPOSURE_KEY_IDS))
    if 'cine_ei' in features:
        state['features']['cine_ei']=dict(custom_keys_released=all(
            saved[identifier] not in CINE_EI_CHOICES for identifier in EXPOSURE_KEY_IDS))
    return state
