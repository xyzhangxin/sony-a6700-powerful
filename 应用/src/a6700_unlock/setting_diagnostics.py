"""Bounded, allowlisted evidence for the exact setting transaction in progress.

Never uploads service files, binary replies, hashes, private paths or exception
text. Collection cannot acknowledge a transaction or change the write guard.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct

FILES = ('intent', 'result', 'request', 'reply', 'verification', 'restart', 'resolution')
PHASES = {'reset', 'pending_guard', 'reobserve', 'verified', 'restart_required', 'not_applied'}
STATUSES = {'NOT_SENT', 'SETTING_RESET_UNCONFIRMED', 'SETTING_RESET_VERIFIED',
            'SETTING_RESET_RESTART_REQUIRED'}
RECORD_STATES = {'present', 'missing', 'unreadable', 'invalid'}
VALUES = {'ftp': {'on', 'off'}, 'sound': {'on', 'off', 'electronic-only', 'except-shutter'},
          'shutter': {'on', 'off'}, 'exposure': {'pasm', 'flexible'}}
STAGES = {'mount_service', 'save_service_files', 'configuration', 'execute', 'fetch_reply',
          'restore_alias', 'restore_files', 'restore_readback'}
REPLY_REASONS = {'accepted', 'request_invalid', 'reply_length', 'reply_identity',
                 'native_rejected', 'call_not_returned'}


def safe_setting_transaction(value):
    if not isinstance(value, dict) or not isinstance(value.get('phase'), str) or value['phase'] not in PHASES:
        return None
    result = {'phase': value['phase']}
    ref = value.get('record_ref')
    if isinstance(ref, str) and re.fullmatch('[0-9a-f]{24}', ref):
        result['record_ref'] = ref
    feature = value.get('feature')
    if isinstance(feature, str) and feature in VALUES:
        result['feature'] = feature
        for key in ('target', 'current', 'saved'):
            if isinstance(value.get(key), str) and value[key] in VALUES[feature]:
                result[key] = value[key]
    if isinstance(value.get('status'), str) and value['status'] in STATUSES:
        result['status'] = value['status']
    if isinstance(value.get('native_reply_reason'), str) and value['native_reply_reason'] in REPLY_REASONS:
        result['native_reply_reason'] = value['native_reply_reason']
    if value.get('receipt_outcome') in ('not_applied', 'returned', 'unknown'):
        result['receipt_outcome'] = value['receipt_outcome']
    records = value.get('records')
    if isinstance(records, dict):
        result['records'] = {k: records[k] for k in FILES if isinstance(records.get(k), str) and records[k] in RECORD_STATES}
    for key in ('settings_write_attempted', 'verified', 'service_restore_verified',
                'request_bound', 'native_reply_valid', 'proof_bound', 'camera_idle',
                'setting_verified', 'transfer_idle', 'connection_idle', 'media_released',
                'io_idle', 'recall_inactive', 'setter_entered', 'setter_returned'):
        if type(value.get(key)) is bool:
            result[key] = value[key]
    code = value.get('native_status')
    if type(code) is int and 0 <= code <= 0xffffffff:
        result['native_status'] = code
    steps = value.get('transport_steps')
    if isinstance(steps, list):
        result['transport_steps'] = []
        for step in steps[-8:]:
            if not isinstance(step, dict):
                continue
            clean = {k: step[k] for k, allowed in (
                ('operation', {'prepare_service', 'reset_setting', 'restore_service'}),
                ('request', {'attempted'}), ('reply', {'not_observed', 'received', 'accepted', 'invalid'}),
                ('transport_stage', STAGES)) if isinstance(step.get(k), str) and step[k] in allowed}
            if clean:
                result['transport_steps'].append(clean)
    return result


def _read(path, limit, parse=False):
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            return 'invalid', None
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
                return 'invalid', None
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            return 'invalid', None
        if parse:
            obj = json.loads(raw)
            if not isinstance(obj, dict):
                return 'invalid', None
            return 'present', (obj, raw)
        return 'present', raw
    except FileNotFoundError:
        return 'missing', None
    except OSError:
        return 'unreadable', None
    except (ValueError, UnicodeError, RecursionError):
        return 'invalid', None


def setting_transaction_summary(run, phase):
    from .close_setting import parse_setting_reply
    run = Path(run)
    summary = {'phase': phase, 'records': {}}
    match = re.fullmatch(r'close-setting-([0-9a-f]{24})', run.name)
    if match:
        summary['record_ref'] = match[1]
    data, raw = {}, {}
    for name in FILES:
        binary = name in ('request', 'reply')
        state, value = _read(run/(name + ('.bin' if binary else '.json')),
                             1068 if binary else 128 * 1024, parse=not binary)
        summary['records'][name] = state
        if state == 'present':
            if binary:
                raw[name] = value
            else:
                data[name], raw[name] = value
    intent, result = data.get('intent', {}), data.get('result', {})
    summary.update({k: result[k] for k in ('status', 'settings_write_attempted', 'verified',
                                         'service_restore_verified', 'transport_steps') if k in result})
    feature = result.get('feature', intent.get('feature'))
    if isinstance(feature, str) and feature in VALUES:
        summary['feature'] = feature
    summary['target'] = result.get('target', intent.get('target'))
    if 'request' in raw and 'intent' in data:
        summary['request_bound'] = hashlib.sha256(raw['request']).hexdigest() == intent.get('request_sha256')
    if 'request' in raw and 'reply' in raw:
        try:
            parse_setting_reply(raw['reply'], raw['request'])
            summary['native_reply_valid'] = True
        except Exception:
            summary['native_reply_valid'] = False
        reply, cfg = raw['reply'], raw['request']
        if len(cfg) != 40 or cfg[:8] != b'A67P\x01\0\0\0' or struct.unpack_from('<I', cfg, 24)[0] != 76:
            summary['native_reply_reason'] = 'request_invalid'
        elif len(reply) != 1068:
            summary['native_reply_reason'] = 'reply_length'
        else:
            h = struct.unpack_from('<4sI16sIIQI', reply)
            if h[:3] != (b'A67B', 1, cfg[8:24]) or h[4:] != (76, int.from_bytes(cfg[28:36], 'little'), 1024):
                summary['native_reply_reason'] = 'reply_identity'
            elif h[3]:
                summary['native_reply_reason'] = 'native_rejected'
            else:
                summary['native_reply_reason'] = 'accepted' if summary['native_reply_valid'] else 'call_not_returned'
        if (len(reply) == 1068 and len(cfg) == 40 and reply[:8] == b'A67B\x01\0\0\0'
                and reply[8:24] == cfg[8:24] and struct.unpack_from('<I', reply, 28)[0] == 76):
            summary['native_status'] = struct.unpack_from('<I', reply, 24)[0]
            entered, returned = struct.unpack_from('<2Q', reply, 44+20*8)
            if entered in (0, 1): summary['setter_entered'] = entered == 1
            if returned in (0, 1): summary['setter_returned'] = returned == 1
        from .close_setting import _not_applied_setting
        summary['receipt_outcome'] = ('returned' if summary.get('native_reply_valid') else
            'not_applied' if _not_applied_setting(run, require_restore=False) else 'unknown')
    state = result.get('last_observed')
    proof = data.get('verification')
    if isinstance(proof, dict):
        if all(k in raw for k in ('intent', 'result')):
            summary['proof_bound'] = (proof.get('intent_sha256') == hashlib.sha256(raw['intent']).hexdigest()
                                      and proof.get('result_sha256') == hashlib.sha256(raw['result']).hexdigest())
        state = proof.get('state')
    if isinstance(state, dict):
        summary['camera_idle'] = state.get('camera_idle')
        features = state.get('features')
        row = features.get(feature) if isinstance(features, dict) and isinstance(feature, str) else None
        if isinstance(row, dict):
            summary.update({k: row[k] for k in ('current', 'saved', 'transfer_idle', 'connection_idle',
                                              'media_released', 'io_idle', 'recall_inactive') if k in row})
            summary['setting_verified'] = row.get('verified')
    return safe_setting_transaction(summary)


def observe_setting_transaction(run, phase):
    # Diagnostics must never prevent result persistence or weaken recovery gates.
    try:
        from .host_diagnostics import record_setting_transaction
        record_setting_transaction(setting_transaction_summary(run, phase))
    except Exception:
        pass
