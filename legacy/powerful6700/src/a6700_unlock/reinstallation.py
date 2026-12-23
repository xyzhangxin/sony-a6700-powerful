"""Plan a confirmed close/install sequence from inspected feature rows."""
from __future__ import annotations

import hashlib
import json

RESIDENT = frozenset(('fl23', 'creative_look_names', 'custom_shutter_sound', 'cine_ei'))
RELATED = RESIDENT | {'sound'}


class ReinstallationStateError(ValueError):
    """A user-actionable refusal, safe to display without raw exception text."""
    pass


def plan_reinstallation(rows, selected):
    selected = set(selected)
    observed = {row['id']: row for row in rows}
    requested = selected & RELATED
    # Adding a previously disabled resident option still replaces the shared
    # carrier, so any installed old resident option must enter the same
    # confirmed migration instead of being silently upgraded in place.
    affected = requested | (RESIDENT if requested & RESIDENT else set())
    required = any(
        (observed.get(identifier, {}).get('reinstall_required')
         or (identifier == 'sound' and observed.get(identifier, {}).get('state') == 'partial'))
        for identifier in affected
    )
    if not required:
        return None
    # All installed resident options share a carrier. Recreate the same options
    # together so removing one old host cannot strand another installed option.
    resident_update = bool(requested & RESIDENT)
    closing = {
        identifier for identifier, row in observed.items()
        if identifier in (RELATED if resident_update else {'sound'})
        and row.get('state') != 'disabled'
    }
    if 'sound' in closing and observed.get('custom_shutter_sound', {}).get('state') != 'disabled':
        closing |= {i for i in RESIDENT if i in observed and observed[i].get('state') != 'disabled'}
    for identifier in closing:
        row = observed[identifier]
        if row['state'] != 'enabled' and not row.get('reinstallable') and identifier != 'sound':
            raise ReinstallationStateError(
                '共享功能包处于部分安装，不能直接重装。请先同时选中“FL2／FL3、创意外观中文名称、'
                '自定义快门声、Cine EI／Cine EI快速”中显示已安装或部分安装的项完整关闭，未启用项不用选。'
                '关闭自定义快门声会清空声音槽，完成后重新检查，再安装所需功能。'
                '若完整关闭仍被拦截，请上传异常报告。本次未写入。')
    installing = closing | selected
    if 'custom_shutter_sound' in installing:
        installing.add('sound')
    observations = [
        {key: row.get(key) for key in
         ('id', 'state', 'observed_carrier_revision', 'installed_revision',
          'target_revision', 'reinstallable', 'reinstall_required')}
        for identifier, row in sorted(observed.items()) if identifier in RELATED
    ]
    plan = dict(close_features=sorted(closing), install_features=sorted(installing),
                clears_audio='custom_shutter_sound' in closing,
                observations=observations)
    plan['confirmation'] = hashlib.sha256(
        json.dumps(plan, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    names = {row['id']: row['name'] for row in rows}
    plan['message'] = '将先关闭' + '、'.join(names[i] for i in sorted(closing)) + '，再安装本版功能。'
    if plan['clears_audio']:
        plan['message'] += '全部 10 个自定义声音槽及设置将清空，完成后需重新导入音频。'
    return plan
