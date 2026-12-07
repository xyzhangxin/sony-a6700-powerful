"""Post-operation camera checks. No firmware values or device access here.

Paths follow the project's A6700 2.00 validation records; these unlocked
entries are not all described in Sony's unmodified A6700 help guide.
"""
from __future__ import annotations

from ..operation_workflow import build_evidence, build_workflow


FL23_STARTUP_NOTICE = '开机约 15 秒后查看创意外观。出现 FL2 和 FL3 即可试拍。'
NAMES_STARTUP_NOTICE = '开机后查看创意外观。出现中文名称即可继续。'
CINE_EI_STARTUP_NOTICE = '开机约 15–30 秒后查看「拍摄 → 影像质量/记录 → Log拍摄设置」。出现 Cine EI／Cine EI快速 即可试拍。'
CUSTOM_SOUND_STARTUP_CHECK = '开机后保持 USB 断开，到「设置 → 声音选项 → 电子快门声」查看。出现「默认」和槽位 1–10 后即可试听或连接快门声市场。'
FL23_CUSTOM_SOUND_STARTUP_NOTICE = '同时启用 FL2／FL3 时，可在开机约 15 秒时首次检查。' + CUSTOM_SOUND_STARTUP_CHECK
CUSTOM_SOUND_STARTUP_NOTICE = CUSTOM_SOUND_STARTUP_CHECK
AUDIO_IMPORT_RESTART_NOTICE = (
    '全部声音写入完成后，关闭此窗口，在快门声市场点击「断开相机」。'
    '确认断开后正常关机，等存储指示灯熄灭，再拔 USB、取出电池并断开外接供电。'
    '断电至少 10 秒后装回电池并开机。' + CUSTOM_SOUND_STARTUP_CHECK
)
CUSTOM_SOUND_RECOVERY_NOTICE = (
    '请先断开相机 USB 与外接供电、取出电池至少 10 秒后装回再开机；' + CUSTOM_SOUND_STARTUP_CHECK
    + '若完整等待后菜单仍不可用且确需重建加载环境，可在「功能管理」切换到「关闭」，仅勾选「自定义快门声」。'
    '关闭会清除 `/setting/csnd` 下全部 10 槽音频与自定义快门声设置，完成后可重新解锁。'
)


MENU_CHECKS = {
    'fl23': dict(
        path='MENU → 曝光/颜色 → 色调 → 创意外观',
        unlock='主列表出现独立 FL2、FL3；图标、预览、说明、拍摄保存和回放正常。',
        close='断电重启后不再出现 FL2、FL3，原有外观仍可使用；未关闭的中文名称保持。',
        close_note='完整卸载后立即按步骤断电重启，先不要继续选择RAM中尚未退出的新增外观。其他未选功能保持原状；本操作不是整机恢复出厂。',
        note='名称由“创意外观中文名称”选项独立控制。已启用原生加速，开机后等待约 15 秒加载，再检查图标、说明和拍摄。',
        unlock_notice=FL23_STARTUP_NOTICE),
    'creative_look_names': dict(
        path='MENU → 曝光/颜色 → 色调 → 创意外观（含编号 1～6）',
        unlock='中文界面显示 ST(标准)、FL(胶片) 等完整名称，编号 1～6 的列表与调节页一致。',
        close='恢复原有简称；现有创意外观、图标、调整值和说明保持可用。',
        note='名称使用相机当前语言的原生文字；此选项不强制更改相机语言或成像。'),
    'ftp': dict(
        path='MENU → 网络 → 传输/远程 → FTP传输功能',
        unlock='能打开 FTP传输功能，并看到 FTP功能、服务器设置等项目；自定义键中可选择FTP传输，回放键还可选择FTP传输（这个影像）。',
        close='新增的 FTP传输功能入口不再显示。',
        note='解锁不会自动配置服务器或开启传输；菜单检查不等于已完成网络传输测试。',
        close_note='关闭前需将绑定FTP的自定义键改为其他功能。关闭后确认新增入口已隐藏，无需清空服务器设置。'),
    'native_english': dict(
        path='MENU → 设置 → 区域/日期 → 语言／Language',
        unlock='可选择English；切换后菜单显示英文，重启后保持选择，简体中文仍可选择。',
        close='已切回简体中文，重启后新增的English选项不再可选，原有中文菜单正常。',
        note='仅开放原生English选项，不修改地区身份，也不替换中文资源。',
        close_note='关闭前请先在机身Language／语言菜单选择简体中文；应用独立核对运行值和保存值后才撤回。'),
    'shutter': dict(
        path='MENU → 设置 → 设置选项 → 防尘功能 → 关机时快门',
        unlock='出现“关机时快门”选项。设为“开”后正常关机，快门帘关闭；再次开机时打开。',
        close='新增的“关机时快门”选项不再显示。',
        note='请遵守机身静音等相关设置的限制，不要触摸快门帘。无需拆下镜头检查。'),
    'exposure': dict(
        path='MENU → 拍摄 → 照相模式 → 曝光控制类型',
        unlock='出现并可选择“灵活曝光模式”；在 曝光/颜色 → 曝光 → 自动/手动切设 中可分别切换 Av、Tv、ISO。',
        close='“曝光控制类型 / 灵活曝光模式”新增入口不再显示。',
        note='请切到视频模式、停止录像，模式转盘使用 P/A/S/M；调用存储的 1/2/3 模式可能使选项变灰。',
        close_note='关闭前请把绑定光圈、快门速度或 ISO 自动／手动切换的视频自定义键改为其他功能。'),
    'sound': dict(
        path='MENU → 设置 → 声音选项 → 音频信号',
        unlock='出现“开：仅电子快门”和“开：除快门以外”。选“开：仅电子快门”后，用电子快门拍照可听到提示音。',
        close='音频信号仅保留原有“开 / 关”，两个新增选项不再显示。',
        note='试听：照片模式，MENU → 拍摄 → 快门/静音，将静音模式设为关、快门类型设为电子快门。',
        close_note='若菜单停在已移除的选项、无法上下切换或高亮异常，用触摸选回“开”或“关”。'),
    'custom_shutter_sound': dict(
        path='MENU → 设置 → 声音选项 → 音频信号 ／ 电子快门声（含“默认”及槽位 1–10）',
        unlock=CUSTOM_SOUND_STARTUP_CHECK,
        close='自定义快门声菜单 UI 已恢复并清除 `/setting/csnd` 下全部音频和设置文件；基础“电子快门声音”按你的选择保留或关闭。',
        note='将静音模式设为关，选择电子快门和已有声音的槽位，拍一张核对实际声音。',
        unlock_notice=CUSTOM_SOUND_STARTUP_NOTICE,
        close_note='若同时关闭所有常驻功能（FL2／FL3、中文名称、自定义快门声、Cine EI／Cine EI快速），请断电重启使 RAM 中旧状态完全退出。'),
    'cine_ei': dict(
        path='MENU → 拍摄 → 影像质量/记录 → Log拍摄设置 ／ 自定义键（视频）',
        unlock='Log拍摄出现 Cine EI 与 Cine EI快速，支持 Base ISO 800/2500 双档切换；视频自定义键（如 C1）可绑定「Base ISO切换」。',
        close='断电重启后不再显示 Cine EI／Cine EI快速 及 Base ISO切换，保留原厂「关」与「灵活ISO」。',
        note='视频模式下使用；自定义键绑定路径：设置 → 操作自定义 → [视频]自定义键/转盘设置 → 曝光 → Base ISO切换。',
        unlock_notice=CINE_EI_STARTUP_NOTICE,
        close_note='关闭前请先在 Log拍摄设置 中将 Log拍摄 切回「关」或「灵活ISO」，并取消所有绑定「Base ISO切换」的视频自定义键。'),
}

RESTART_STEPS = [
    dict(id='off', title='关机', detail='正常关闭相机，等待存储指示灯熄灭。'),
    dict(id='usb-out', title='断开 USB', detail='拔掉 USB 数据线，并断开其他外接供电。'),
    dict(id='battery-out', title='拔出电池', detail='取出相机电池，确保机身完全断电。'),
    dict(id='wait', title='等待 10 秒', detail='从断开所有供电后开始，至少等待 10 秒。'),
    dict(id='battery-in', title='插入电池', detail='重新装入电池。'),
    dict(id='on', title='开机检查', detail='按下方路径检查本次功能。'),
]


def build_aftercare(action, report, selected, simulation):
    """Only verified feature results receive a camera check guide."""
    if (action not in ('unlock', 'update_exposure', 'close', 'recover_custom_sound') or not report.get('verified')
            or report.get('status') not in ('completed', 'no-op', 'settings-prepared')):
        return None
    if action == 'recover_custom_sound':
        menu = MENU_CHECKS['custom_shutter_sound']
        fl23_active = any(
            isinstance(row, dict) and row.get('id') == 'fl23' and row.get('state') == 'enabled'
            for row in (report.get('final_features') or (report.get('plan') or {}).get('features') or ())
        )
        wait_s = 15 if fl23_active else 0
        notice = FL23_CUSTOM_SOUND_STARTUP_NOTICE if fl23_active else CUSTOM_SOUND_STARTUP_NOTICE
        outcome = '已升级常驻并无损清锁 · 回读通过' if report.get('package_updated') else '已无损清锁（10 槽音频完整保留） · 回读通过'
        checks = [dict(
            id='custom_shutter_sound',
            name='自定义快门声（保留原 10 槽音频）',
            path=menu['path'],
            expected='检查原有槽位名称，选择一个已导入的声音试拍。',
            note=menu['note'],
            outcome=outcome,
        )]
        steps = [dict(step) for step in RESTART_STEPS]
        return dict(
            simulation=simulation,
            restart_required=True,
            steps=steps,
            features=checks,
            startup_notice=notice,
            workflow=build_workflow(action, steps, checks, {'custom_shutter_sound'}, True, wait_seconds=wait_s),
            evidence=build_evidence(action, report, checks, True),
        )
    reinstalled = set((report.get('reinstallation') or {}).get('install_features', []))
    if reinstalled:
        selected = sorted(set(selected or []) | reinstalled)
    menu_action = 'unlock' if action == 'update_exposure' else action
    target = 'enabled' if menu_action == 'unlock' else 'disabled'
    before = {row['id']: row for row in report.get('plan', {}).get('features', [])}
    final = {row['id']: row for row in report.get('final_features', [])}
    checks = []
    changed_ids = set()
    # Follow the catalog/preflight display order, not request sorting.
    ordered = [identifier for identifier in before if identifier in (selected or [])]
    ordered.extend(identifier for identifier in selected or [] if identifier not in ordered)
    for identifier in ordered:
        menu = MENU_CHECKS.get(identifier)
        if menu is None:
            continue
        updating = action == 'update_exposure' or (action == 'unlock'
                                                  and before.get(identifier, {}).get('update_available', False))
        unchanged = report['status'] == 'no-op' or (identifier not in reinstalled and before.get(identifier, {}).get('state') == target and not updating)
        verb = '重装' if identifier in reinstalled else '更新' if updating else '解锁' if action == 'unlock' else '关闭'
        row = final.get(identifier, before.get(identifier, {}))
        path, expected = menu['path'], menu[menu_action]
        if identifier == 'exposure' and menu_action == 'unlock' and row.get('installed_revision') == 2:
            path = 'MENU → 设置 → 操作自定义 → 自定义键／转盘设置（视频）'
            expected = '先在「曝光控制类型」选择灵活曝光模式，再为支持的视频键选择光圈、快门速度或 ISO 自动／手动切换并试按。'
        elif identifier == 'custom_shutter_sound' and updating and before.get(identifier, {}).get('in_place_update'):
            expected = '原有 1～10 号音频槽完整保留；断电重启生效后即可在「快门声市场」导入并播放最长 2 秒的自定义快门声。'
        if not unchanged:
            changed_ids.add(identifier)
        checks.append(dict(id=identifier, name=row.get('name', identifier), path=path,
                           expected=expected, note=(menu.get('close_note', menu['note'])
                                                       if action == 'close' else menu['note']),
                           outcome=('原已%s，未重复写入' % verb if unchanged
                                    else '已%s · 回读通过' % verb)))
    enabled_after = {
        row.get('id')
        for row in (report.get('final_features') or (report.get('plan') or {}).get('features') or ())
        if isinstance(row, dict) and row.get('state') == 'enabled'
    }
    resident_changed = changed_ids & {'fl23', 'creative_look_names', 'custom_shutter_sound', 'cine_ei'}
    has_fl23_after = 'fl23' in enabled_after
    has_cine_ei_after = 'cine_ei' in enabled_after
    needs_custom_sound_wait = (
        action == 'unlock'
        and ('custom_shutter_sound' in changed_ids or (bool(resident_changed) and 'custom_shutter_sound' in enabled_after))
    )
    steps = [dict(step) for step in RESTART_STEPS]
    if needs_custom_sound_wait:
        startup_notice = FL23_CUSTOM_SOUND_STARTUP_NOTICE if (has_fl23_after or has_cine_ei_after) else CUSTOM_SOUND_STARTUP_NOTICE
    elif action == 'unlock' and resident_changed:
        if has_fl23_after:
            startup_notice = FL23_STARTUP_NOTICE
        elif has_cine_ei_after:
            startup_notice = CINE_EI_STARTUP_NOTICE
        else:
            startup_notice = NAMES_STARTUP_NOTICE
    else:
        startup_notice = None
    wait_seconds = 15 if (has_fl23_after or has_cine_ei_after) else 0
    restart_required = report['status'] != 'no-op'
    return dict(simulation=simulation, restart_required=restart_required,
                steps=steps, features=checks, startup_notice=startup_notice,
                workflow=build_workflow(action, steps, checks, changed_ids, restart_required,
                                        wait_seconds=wait_seconds),
                evidence=build_evidence(action, report, checks, restart_required))
