"""Camera-free Qt + actual worker integration. Works from source and frozen app."""
import json
import sys
import time
from unittest.mock import PropertyMock, patch, ANY, Mock
from PySide6.QtCore import QTimer, Qt, QEvent
from PySide6.QtGui import QKeyEvent
from dialogs import OperationConfirmation
from design import ActivityIndicator, CheckBox
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QDialog, QWidget, QVBoxLayout


def run(window, report):
    app = QApplication.instance()
    checks = []
    def until(predicate, timeout=40):
        end = time.monotonic()+timeout
        while time.monotonic() < end:
            app.processEvents()
            if predicate():
                return
            time.sleep(.02)
        raise AssertionError('Timed out waiting for desktop state')
    def capture(name):
        for _ in range(6):app.processEvents()
        if report is not None:
            window.grab().save(str(report.with_name('Windows-'+name+'.png')))
    def choose_confirmation(action,accept,escape=False,enter=False):
        errors=[]
        def choose():
            dialog=app.activeModalWidget()
            try:
                assert isinstance(dialog,OperationConfirmation)
                assert dialog.cancel_button.isDefault()
                assert dialog.execute_button.isEnabled()
                from PySide6.QtWidgets import QScrollArea
                dialog.resize(580,600)
                for _ in range(5):app.processEvents()
                details=dialog.findChild(QScrollArea,'confirmationDetails')
                assert details is not None
                position=dialog.execute_button.mapTo(dialog,dialog.execute_button.rect().bottomRight())
                assert position.y()<dialog.height(), 'Confirmation button outside dialog'
                details.verticalScrollBar().setValue(details.verticalScrollBar().maximum())
                app.processEvents()
                assert dialog.execute_button.mapTo(dialog,dialog.execute_button.rect().bottomRight())==position
                from PySide6.QtWidgets import QLabel
                warning=dialog.findChild(QLabel,'confirmationDataLoss')
                if warning is not None:
                    assert warning.isVisible() and warning.mapTo(dialog,warning.rect().bottomRight()).y()<position.y()
                details.verticalScrollBar().setValue(0)
                if report is not None:
                    dialog.grab().save(str(report.with_name('Windows-confirm-'+action+'.png')))
                if enter:
                    target=dialog.execute_button if accept else dialog.cancel_button
                    target.setFocus();app.processEvents()
                    app.sendEvent(dialog,QKeyEvent(QEvent.Type.KeyPress,Qt.Key.Key_Return,Qt.KeyboardModifier.NoModifier))
                elif escape:
                    app.sendEvent(dialog,QKeyEvent(QEvent.Type.KeyPress,Qt.Key.Key_Escape,Qt.KeyboardModifier.NoModifier))
                else:
                    (dialog.execute_button if accept else dialog.cancel_button).click()
            except Exception as exc:
                errors.append(str(exc))
                if dialog:dialog.reject()
        QTimer.singleShot(120,choose)
        with patch.object(window.client,'send',wraps=window.client.send) as send:
            window.confirm_write(action)
            if not accept:send.assert_not_called()
            else:assert send.call_args.args[0]==action
        assert not errors,errors
    try:
        until(lambda: window.state.get('checked'))
        assert window.state['simulation'] and not window.state['device_access']
        assert window.state['environment']['ready']
        checks.append('simulation-startup')
        capture('notice')
        window.show_feedback()
        assert window.feedback_dialog is not None
        assert window.feedback_dialog.windowTitle() == '意见反馈'
        assert window.feedback_dialog.width() == 640
        assert window.feedback_dialog.height() == 680
        assert window.feedback_dialog.description.toPlainText() == ''
        assert not window.feedback_dialog.upload_button.isEnabled()
        window.feedback_dialog.description.setPlainText('测试反馈')
        window.feedback_dialog.refresh()
        assert window.feedback_dialog.upload_button.isEnabled()
        with patch.object(window, 'command', return_value=True) as send_feedback:
            feedback = window.feedback_dialog
            feedback.submit_feedback(); request = feedback.upload_request
            feedback.submit_feedback()
            assert send_feedback.call_count == 1 and not feedback.upload_button.isEnabled()
            feedback.handle_event(dict(type='feedback-result', request_id='stale', result={'status':'received'}))
            assert feedback.upload_pending
            feedback.handle_event(dict(type='error', request_id=request, message='synthetic rejection'))
            assert not feedback.upload_pending and feedback.upload_result['status'] == 'error'
            feedback.submit_feedback(); feedback.service_exited()
            assert not feedback.upload_pending and '未确认' in feedback.upload_result['error']
        window.feedback_dialog.hide()
        checks.append('feedback-entry-and-disabled-state')
        with patch.object(QDialog,'exec',return_value=0):
            window.show_license()
        window.command('reset', scenario='original')
        until(lambda: window.state.get('scenario')=='original' and window.state.get('checked'))
        def prepare(expected_phase='home'):
            ack = window.footer_host.findChild(CheckBox, 'preparationAcknowledgement')
            connect = window.footer_host.findChild(QPushButton, 'preparationConnect')
            assert ack is not None and connect is not None
            assert not connect.isEnabled()
            ack.setChecked(True)
            assert connect.isEnabled()
            with patch.object(window.client, 'send', wraps=window.client.send) as sent:
                connect.click()
                sent.assert_called_once_with('prepare_and_inspect', acknowledged=True, prepared=True, request_id=ANY)
            if 'animated-spinner-elapsed-and-live-details' not in checks:
                until(lambda: window.state.get('busy'))
                assert isinstance(window.spinner,ActivityIndicator)
                frame=window.spinner.frame
                until(lambda: window.spinner.frame!=frame,timeout=3)
                started=window.operation_started_at
                window.toggle_details('progress')
                assert window.operation_started_at==started
                until(lambda: bool(window.progress))
                assert window.progress_log_label.text()== '\n'.join(window.progress)
                assert '已用' in window.elapsed_label.text()
                capture('progress')
                checks.append('animated-spinner-elapsed-and-live-details')
            until(lambda: window.state.get('phase')==expected_phase and not window.inflight)
        capture('preparation')
        from PySide6.QtWidgets import QLabel
        assert any('A6700' in item.text() and '2.00' in item.text() for item in window.scroll.widget().findChildren(QLabel))
        assert not any('免责声明与开源许可' in item.text() for item in window.scroll.widget().findChildren(QLabel))
        checks.append('merged-preparation-first-screen')
        prepare()
        assert sum(row.get('available',True) for row in window.state['features'])==9
        assert {row['id'] for row in window.state['features'] if row.get('available',True)}=={'ftp','shutter','exposure','sound','native_english','fl23','creative_look_names','custom_shutter_sound','cine_ei'}
        checks.append('preparation-and-inspect-eight-available')
        capture('features')
        left=window.scroll.widget().findChild(QWidget,'featureList')
        right=window.scroll.widget().findChild(QWidget,'actionPanel')
        assert left is not None and right is not None
        assert right.x()>left.x()+left.width()
        assert right.width()==286
        assert window.footer_host.isVisible()
        assert window.footer_host.geometry().bottom()<=window.centralWidget().height()
        from PySide6.QtWidgets import QLabel as _QLabel
        status_labels = left.findChildren(_QLabel, 'featureStatusLabel')
        assert len(status_labels) >= 8, len(status_labels)
        right_edges = [lbl.mapTo(left, lbl.rect().topRight()).x() for lbl in status_labels]
        assert max(right_edges) - min(right_edges) <= 2, right_edges
        market_btn = left.findChild(QPushButton, 'openAudioMarketButton')
        assert market_btn is not None and market_btn.isEnabled()
        custom_status_lbl = market_btn.parentWidget().findChild(_QLabel, 'featureStatusLabel')
        assert custom_status_lbl is not None
        assert market_btn.mapTo(left, market_btn.rect().topRight()).x() < custom_status_lbl.mapTo(left, custom_status_lbl.rect().topLeft()).x()
        assert window.camera_tab.height() == window.market_tab.height(), (window.camera_tab.height(), window.market_tab.height())
        assert window.camera_tab.font().pixelSize() == window.market_tab.font().pixelSize()
        checks.append('feature-status-right-aligned-and-market-button-left')
        checks.append('mac-layout-two-column-workspace-and-fixed-footer')
        from PySide6.QtWidgets import QScrollArea
        window.resize(980, 720)
        for _ in range(8): app.processEvents()
        feature_scroll = left.findChild(QScrollArea, 'featureListScroll')
        capture('minimum-size')
        assert feature_scroll is not None and feature_scroll.verticalScrollBar().maximum() > 0, 'Feature list has no independent scroll range'
        assert window.scroll.verticalScrollBar().maximum() == 0, f'Outer range {window.scroll.verticalScrollBar().maximum()}, page {window.scroll.widget().height()}, viewport {window.scroll.viewport().height()}'
        before = right.mapTo(window, right.rect().topLeft())
        feature_scroll.verticalScrollBar().setValue(feature_scroll.verticalScrollBar().maximum())
        app.processEvents()
        assert right.mapTo(window, right.rect().topLeft()) == before
        assert right.mapTo(window, right.rect().bottomRight()).y() < window.footer_host.y(), 'Action panel extends behind footer'
        assert any(b.text() == '关闭功能' and b.isVisible() for b in right.findChildren(QPushButton))
        capture('independent-feature-scroll')
        feature_scroll.verticalScrollBar().setValue(0)
        window.resize(1060, 770)
        checks.append('independent-feature-scroll-keeps-action-panel-visible-at-minimum-size')

        # The native row action must expose the 0.4.1 repair update without
        # requiring a simulated legacy package or touching a real device.
        saved=window.state
        rows=[dict(row) for row in saved['features']]
        legacy=next(row for row in rows if row['id']=='fl23')
        legacy.update(state='enabled',selected=True,update_available=True,installed_revision=7,target_revision=8)
        for row in rows:
            if row['id'] in ('fl23', 'creative_look_names', 'custom_shutter_sound', 'sound'):
                row.update(state='enabled')
                if row['id'] != 'sound':
                    row.update(observed_carrier_revision=7, reinstall_required=True)
        from a6700_unlock.reinstallation import plan_reinstallation
        migration = plan_reinstallation(rows, ['fl23'])
        legacy_state=dict(saved,features=rows,reinstallation_updates={'fl23': migration})
        window.state=legacy_state;window.set_action('unlock');app.processEvents()
        update=window.scroll.widget().findChild(QPushButton,'fl23UpdateButton')
        assert update is not None and update.isEnabled()
        from PySide6.QtWidgets import QLabel
        assert any('已解锁 · 可更新' in item.text() for item in window.scroll.widget().findChildren(QLabel))
        capture('fl23-update')
        with patch.object(window.client,'send') as send:
            descriptions=[]
            def cancel_migration():
                dialog=app.activeModalWidget()
                descriptions.append(' '.join(item.text() for item in dialog.findChildren(QLabel)))
                dialog.reject()
            QTimer.singleShot(100, cancel_migration)
            update.click()
            send.assert_not_called()
            assert '将重装 4 项' in descriptions[0] and '10 个自定义声音槽' in descriptions[0]
            def invalidate_migration():
                window.state=dict(legacy_state,revision=legacy_state['revision']+1)
                app.activeModalWidget().accept()
            QTimer.singleShot(100, invalidate_migration)
            update.click()
            send.assert_not_called()
            window.state=legacy_state
            QTimer.singleShot(100, lambda: app.activeModalWidget().accept())
            update.click()
            send.assert_called_once_with('update_fl23',reinstall_confirmation=migration['confirmation'],request_id=ANY)
        assert window.inflight=='update_fl23'
        window.inflight=None;window.operation_started=False;window.state=saved;window.scroll.setEnabled(True);window.render()
        ftp_row = next(row for row in rows if row['id'] == 'ftp')
        ftp_row.update(state='enabled', selected=True, update_available=True, installed_revision=1, target_revision=2)
        window.state = dict(saved, features=rows)
        window.set_action('unlock'); app.processEvents()
        ftp_update = window.scroll.widget().findChild(QPushButton, 'ftpUpdateButton')
        assert ftp_update is not None and ftp_update.isEnabled()
        with patch.object(window.client, 'send') as send:
            ftp_update.click(); send.assert_called_once_with('update_ftp',request_id=ANY)
        assert window.inflight == 'update_ftp'
        window.inflight = None; window.operation_started = False
        window.state = saved; window.scroll.setEnabled(True); window.render()
        checks.append('ftp-status-and-exclusive-update-command')
        checks.append('legacy-fl23-status-and-exclusive-update-command')
        for action in ('unlock','close'):
            window.set_action(action)
            until(lambda: not window.inflight)
            window.command('select', mode='all')
            until(lambda: all(row.get('selected') for row in window.state['features'] if row.get('available',True)))
            from PySide6.QtWidgets import QLabel
            notices=window.scroll.widget().findChildren(QLabel,'fl23StartupNotice')
            assert bool(notices)==(action=='unlock')
            if action=='unlock':assert '槽位' in notices[0].text()
            if action=='unlock':
                choose_confirmation(action,False)
                choose_confirmation(action,False,escape=True)
                choose_confirmation(action,False,enter=True)
                assert window.state['phase']=='home' and not window.inflight
                checks.append('branded-confirm-cancel-sends-nothing')
            choose_confirmation(action,True,enter=action=='close')
            checks.append('branded-'+action+'-confirm-executes-once')
            until(lambda: window.state.get('phase')=='result' and not window.inflight)
            result = window.state['result']
            assert result['status']=='completed' and result['success'],result
            assert not result['device_access'] and not result['write_attempted']
            assert not window.state['compatible'] and not window.state['ready']
            assert [s['id'] for s in result['aftercare']['steps']]==['off','usb-out','battery-out','wait','battery-in','on']
            assert len(result['aftercare']['features'])==9
            notices=window.scroll.widget().findChildren(QLabel,'fl23StartupNotice')
            assert bool(notices)==(action=='unlock')
            if action=='unlock':
                assert '15 秒' in notices[0].text()
                assert '10 秒' in result['aftercare']['steps'][3]['title']
                assert '15 秒' in result['aftercare']['startup_notice']
            checks.append(action+'-result-six-steps-and-menu-checks')
            capture(action+'-result')
            window.command('restart_preparation')
            until(lambda: window.state.get('phase')=='preparation')
            assert not window.state['ready'] and not window.state['compatible']
            prepare()
        checks.append('fl23-startup-notice-before-and-after-unlock-only')
        # Native UI and worker must retain the other look option when one is closed.
        for feature,action,expected in (
                ('creative_look_names','unlock',{'creative_look_names'}),
                ('fl23','unlock',{'fl23','creative_look_names'}),
                ('fl23','close',{'creative_look_names'}),
                ('creative_look_names','close',set())):
            window.set_action(action);until(lambda: not window.inflight);window.command('select',mode='none')
            until(lambda:not any(f.get('selected') for f in window.state['features']))
            window.command('select_feature',id=feature,value=True)
            until(lambda:{f['id'] for f in window.state['features'] if f.get('selected')}=={feature})
            assert bool(window.scroll.widget().findChildren(QLabel,'fl23StartupNotice'))==(feature=='fl23' and action=='unlock')
            choose_confirmation(action,True)
            until(lambda:window.state.get('phase')=='result' and not window.inflight)
            assert window.state['result']['success'],window.state['result']
            window.command('restart_preparation');until(lambda:window.state.get('phase')=='preparation');prepare()
            assert {f['id'] for f in window.state['features'] if f['state']=='enabled' and f['id'] in ('fl23','creative_look_names')}==expected
        checks.append('independent-name-fl23-combinations-preserve-unselected-option')
        # Custom shutter sound market & 7 default sounds + dedup + WAV trim + demo install
        visible_default = window.audio_market.visible_sounds()
        assert [s.title for s in visible_default] == ['起跳吃金币', '扇巴掌', '鸭叫', '嘟嘟', '清脆单音', '柔和双音', '轻触快门'], [s.title for s in visible_default]
        market_btn = window.scroll.widget().findChild(QPushButton, 'openAudioMarketButton')
        assert market_btn is not None
        market_btn.click(); app.processEvents()
        assert window.viewing_market and window.market_widget.isVisible()
        capture('market')
        import math as _math, struct as _struct, tempfile as _tf, wave as _wave
        from pathlib import Path as _Path
        from audio_market import AudioTrimRequest as _TrimReq, AudioMarketSession as _AMSession
        with _tf.TemporaryDirectory() as td:
            wav_p = _Path(td) / 'long_beep.wav'
            with _wave.open(str(wav_p), 'wb') as wf:
                wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(24000)
                wf.writeframes(b''.join(_struct.pack('<h', int(12000 * _math.sin(2 * _math.pi * 660 * i / 24000))) for i in range(60000)))
            req = window.audio_market.import_local(wav_p)
            assert isinstance(req, _TrimReq)
            trimmed = window.audio_market.save_trim(req, 0.10, 2.00)
            assert trimmed.duration_ms == 1900 and trimmed.personal
            retrim_req = window.audio_market.create_trim_request_for_sound(trimmed)
            assert retrim_req.is_editing_existing and retrim_req.replace_sound_id == trimmed.id
            retrimmed = window.audio_market.save_trim(retrim_req, 0.20, 1.40)
            assert retrimmed.id == trimmed.id and retrimmed.duration_ms == 1200
            renamed = window.audio_market.rename_personal_sound(retrimmed, '烟测自定义快门声')
            assert renamed.title == '烟测自定义快门声'
            assert window.audio_market.install_demo(renamed, slot=1, replacing=None)
            assert window.audio_market.slots[0].sound.title == '烟测自定义快门声'
            # Official default UUIDs in legacy local audio-library must stay official (not uploadable personal duplicates)
            dedup_dir = _Path(td) / 'dup' / '336BFC4B-BBDB-4285-ADDF-353B4D2223F9'
            dedup_dir.mkdir(parents=True)
            (dedup_dir / 'audio.wav').write_bytes(wav_p.read_bytes()[:44 + 8400 * 2])
            (dedup_dir / 'audio.json').write_text(json.dumps({'title': '已存在金币音', 'subtitle': '24000 Hz · 16 位单声道', 'durationMS': 350, 'wavFilename': 'audio.wav'}, ensure_ascii=False), encoding='utf-8')
            dup_sess = _AMSession(library=_Path(td) / 'dup', favorites_store={'audioMarketFavorites': ['336bfc4b-bbdb-4285-addf-353b4d2223f9']})
            dup_vis = dup_sess.visible_sounds()
            assert len(dup_vis) == 7 and sum(1 for x in dup_vis if x.id.lower() == '336bfc4b-bbdb-4285-addf-353b4d2223f9') == 1
            assert dup_vis[0].title == '起跳吃金币' and dup_vis[0].is_official and not dup_vis[0].personal
            dup_sess.cleanup()
        # Slot inventory cache preservation, None-backfill and cold-reboot notice
        from market_views import ShutterSoundInstallDialog as _InstallDialog
        from a6700_unlock.desktop.aftercare import AUDIO_IMPORT_RESTART_NOTICE, CUSTOM_SOUND_RECOVERY_NOTICE
        window.audio_slots = [dict(slot=i, name='金币' if i == 1 else '[空]',
                                   label=f'{i} 金币' if i == 1 else f'{i} [空]',
                                   status='imported' if i == 1 else 'empty',
                                   generation=0x10000001 if i == 1 else None,
                                   playable=(i == 1)) for i in range(1, 11)]
        unknown_slots = [dict(slot=i, name='[未读取]', label=f'{i} [未读取]',
                              status='unknown', generation=None, playable=False)
                         for i in range(1, 11)]
        gen = window.client.generation
        window.on_event(gen, dict(type='audio-result', result=dict(status='active', packages=[], slots=unknown_slots)))
        assert window.audio_slots[0]['status'] == 'imported' and window.audio_slots[2]['status'] == 'empty'
        window.audio_slots = None
        window.audio_plan = dict(target=dict(slot=3), candidate=dict(filename='嘟嘟'))
        window.audio_import_flow_slot = 3
        window.on_event(gen, dict(type='audio-import-execute-result', result=dict(
            status='completed', independent_readback=True, restart_required=True,
            restart_notice=AUDIO_IMPORT_RESTART_NOTICE, target_slot=3, generation=0x30000001)))
        assert window.audio_slots is not None and window.audio_slots[2]['status'] == 'imported'
        assert window.audio_slots[2]['label'] == '3 嘟嘟' and window.audio_slots[2]['playable'] is True
        beep_sound = next(s for s in visible_default if s.title == '嘟嘟')
        assert beep_sound.duration_ms == 350
        with patch.object(window, '_is_camera_connected', return_value=True), \
             patch.object(window, '_custom_sound_state', return_value='enabled'), \
             patch.object(window, '_feature_state', return_value='enabled'), \
             patch.object(window, 'ensure_audio_slots_loaded', return_value=None):
            ctrl = dict(window._market_controller(), is_physical=lambda: True)
            dlg = _InstallDialog(window.audio_market, beep_sound, ctrl, window)
            assert AUDIO_IMPORT_RESTART_NOTICE in dlg.status_label.text()
            dlg.close()
        window.reset_audio_import_flow()
        window.audio_slots = None
        window.open_camera_workspace(); app.processEvents()
        assert not window.viewing_market
        checks.append('custom-shutter-sound-market-seven-defaults-trim-dedup-and-demo-install')
        # Community shutter sounds: counts display, upload dialog validation/publish, favorite sync and withdraw
        from market_views import CommunityUploadDialog as _UploadDialog
        window.open_market(); app.processEvents()
        sample_community = {
            'status': 'ready',
            'items': [{
                'sound_id': '11111111-1111-4111-8111-111111111111',
                'title': '烟测社区机械声',
                'description': '短促清脆的社区测试声音',
                'author': '烟测作者',
                'tags': ['机械'],
                'license': 'CC0-1.0',
                'wav_sha256': 'a' * 64,
                'duration_ms': 350,
                'install_count': 12,
                'favorite_count': 5,
                'owned': True,
            }],
            'builtin_stats': {
                '336BFC4B-BBDB-4285-ADDF-353B4D2223F9': {'install_count': 88, 'favorite_count': 24},
            },
        }
        window.audio_market.apply_community_catalog(sample_community); app.processEvents()
        assert len(window.audio_market.community_sounds) == 1
        assert window.audio_market.counts_for(window.audio_market.community_sounds[0]) == (12, 5)
        coin_sound = next(s for s in window.audio_market.demo_sounds if s.id.lower() == '336bfc4b-bbdb-4285-addf-353b4d2223f9')
        assert window.audio_market.counts_for(coin_sound) == (88, 24)
        card_texts = [lbl.text() for lbl in window.market_widget.grid_container.findChildren(QLabel)]
        assert any('安装 12' in text and '收藏 5' in text for text in card_texts)
        assert any('安装 88' in text and '收藏 24' in text for text in card_texts)
        synced = []
        window.audio_market.toggle_favorite(window.audio_market.community_sounds[0], sync_cb=lambda sid, fav: synced.append((sid, fav)))
        assert synced == [('11111111-1111-4111-8111-111111111111', True)]
        assert window.audio_market.counts_for(window.audio_market.community_sounds[0]) == (12, 6)
        uploaded_args = []
        def _fake_upload(**kwargs):
            uploaded_args.append(kwargs)
            window.audio_market.apply_uploaded_sound({
                'sound_id': '22222222-2222-4222-8222-222222222222',
                'title': kwargs['title'],
                'description': kwargs['description'],
                'author': kwargs['author'] or '匿名',
                'tags': kwargs['tags'],
                'license': kwargs['license'],
                'wav_sha256': 'b' * 64,
                'duration_ms': 350,
                'install_count': 0,
                'favorite_count': 0,
                'owned': True,
            })
            kwargs['callback'](True, '')
        up_ctrl = dict(window._market_controller(), upload_community=_fake_upload)
        up_dlg = _UploadDialog(window.audio_market, up_ctrl, parent=window)
        assert not up_dlg.submit_btn.isEnabled()
        up_dlg.desc_input.setText('上传烟测')
        up_dlg.author_input.setText('摄影师')
        up_dlg.tags_input.setText('机械, 复古')
        up_dlg.agree_check.setChecked(True)
        assert up_dlg.submit_btn.isEnabled()
        up_dlg._submit()
        assert len(uploaded_args) == 1 and any(s.id == '22222222-2222-4222-8222-222222222222' for s in window.audio_market.community_sounds)
        up_dlg.close()
        window.audio_market.apply_deleted_community_sound('22222222-2222-4222-8222-222222222222', '烟测自定义快门声')
        assert all(s.id != '22222222-2222-4222-8222-222222222222' for s in window.audio_market.community_sounds)
        window.audio_market.category = '全部声音'
        window.audio_market.community_sounds = []
        window.open_camera_workspace(); app.processEvents()
        checks.append('community-shutter-sound-upload-counts-and-withdraw')
        previous_custom_sound = window.state.get('custom_sound')
        orig_feature_state = window._feature_state
        try:
            window.state['custom_sound'] = dict(
                state='error', installable=True, recoverable=True,
                recovery_mode='lossless-recover', reason=CUSTOM_SOUND_RECOVERY_NOTICE,
            )
            with patch.object(type(window), 'physical', new_callable=PropertyMock, return_value=True), \
                 patch.object(window, '_is_camera_connected', return_value=True), \
                 patch.object(window, '_feature_state', side_effect=lambda fid: 'enabled' if fid == 'sound' else orig_feature_state(fid)):
                window.render()
                workspace = window.scroll.widget()
                assert '校验失败' in [item.text() for item in workspace.findChildren(QLabel, 'featureStatusLabel')]
                assert workspace.findChild(QLabel, 'customSoundFailureDetail').text() == CUSTOM_SOUND_RECOVERY_NOTICE
                recover_btn = workspace.findChild(QPushButton, 'recoverCustomSoundButton')
                assert recover_btn is not None and recover_btn.isEnabled()
                with patch.object(window, 'command') as send:
                    recover_btn.click()
                    send.assert_called_once_with('recover_custom_sound')
                window.market_widget._refresh_status_panel()
                market_recover = window.market_widget.findChild(QPushButton, 'marketRecoverCustomSoundButton')
                assert market_recover is not None and market_recover.isEnabled()
                with patch.object(window, 'command') as send:
                    market_recover.click()
                    send.assert_called_once_with('recover_custom_sound')
                assert window._custom_sound_state() == 'error' and not window._can_install_audio()
        finally:
            window.state['custom_sound'] = previous_custom_sound
            window.render()
        checks.append('custom-shutter-sound-workspace-runtime-failure-and-recovery')
        market = window.market_widget
        with patch.dict(market.ctrl, {
            'is_physical': lambda: True,
            'is_camera_connected': lambda: False,
            'camera_disconnect_result': lambda: dict(cleanup_status='msc-observed'),
        }):
            market._refresh_status_panel()
            assert market.status_reason.text() == '已断开相机 · MSC 已恢复'
            with patch.dict(market.ctrl, {
                'camera_disconnect_result': lambda: dict(cleanup_status='unconfirmed', cleanup_warning='退出未确认'),
            }):
                market._refresh_status_panel()
                assert market.status_reason.text() == '退出未确认'
        checks.append('audio-market-reports-confirmed-and-unconfirmed-disconnect')
        # Active native settings are restored first, then firmware is closed.
        window.command('reset', scenario='close-active')
        until(lambda:window.state.get('scenario')=='close-active' and window.state.get('phase')=='notice')
        window.command('acknowledge', value=True);until(lambda:window.state.get('notice_acknowledged'))
        window.command('prepare');until(lambda:window.state.get('phase')=='preparation');prepare()
        window.set_action('close');until(lambda: not window.inflight);window.command('select',mode='enabled')
        until(lambda:all(row.get('selected') for row in window.state['features'] if row.get('available',True) and row.get('state')!='disabled'))
        choose_confirmation('close',True)
        until(lambda:window.state.get('phase')=='result' and not window.inflight)
        result=window.state['result'];assert result['success'],result
        preparation=result['close_preparation']
        assert set(preparation['completed'])=={'ftp','sound','shutter','exposure','cine_ei'},preparation
        assert preparation['settings_write_attempted']
        assert not result['write_attempted'] and not result['device_access']
        from PySide6.QtWidgets import QLabel
        assert window.scroll.widget().findChild(QVBoxLayout,'closePreparationPanel') is not None
        assert window.scroll.widget().findChild(QVBoxLayout,'closeResultPanel') is not None
        labels=[item.text() for item in window.scroll.widget().findChildren(QLabel)]
        assert any('机身设置：已恢复目标状态并独立回读' in text for text in labels)
        assert any('固件功能：本次已关闭并独立回读' in text for text in labels)
        capture('close-active-result')
        checks.append('active-settings-restored-before-firmware-close-with-two-stage-result')
        # Busy is a host-tool conflict, not a request to unplug the camera.
        saved=window.state
        window.state=dict(saved,phase='result',result=dict(status='connection-busy',title='相机连接被占用',detail='无法连接',takeover=dict(available=False,detail='请先在原工具结束任务，再重新连接。')))
        window.render();app.processEvents()
        from PySide6.QtWidgets import QLabel
        assert any('原工具结束任务' in item.text() for item in window.scroll.widget().findChildren(QLabel))
        capture('busy');window.state=saved;window.render()
        checks.append('busy-shows-manual-release-without-force')
        # Reservation is local and immediate; an old queued state must not
        # allow a second operation or close the window before busy arrives.
        window.command('reset', scenario='original')
        until(lambda: window.state.get('scenario')=='original' and window.state.get('phase')=='notice')
        prepare()
        window.command('unlock')
        with patch.object(window.client, 'send') as send:
            window.command('close')
            send.assert_not_called()
        with patch.object(QMessageBox, 'information') as blocked:
            assert not window.close()
            blocked.assert_called_once()
        until(lambda: window.state.get('busy'))
        assert not window.mode.isEnabled()
        window.command('cancel')
        until(lambda: window.state.get('phase')=='result' and not window.inflight)
        assert window.state['result']['status']=='cancelled',window.state['result']
        assert not window.state['result']['write_attempted']
        assert window.mode.isEnabled()
        checks.append('reservation-double-click-close-guard-and-cancel')
        # The old exposure revision uses its own additive update command.
        # It must not open the FL23 close/reinstall confirmation or broaden the
        # selection when other features are currently installed.
        window.command('reset', scenario='exposure-legacy')
        until(lambda: window.state.get('scenario')=='exposure-legacy' and window.state.get('phase')=='notice')
        prepare()
        exposure = next(row for row in window.state['features'] if row['id']=='exposure')
        assert exposure['installed_revision']==1 and exposure['update_available']
        update = window.scroll.widget().findChild(QPushButton, 'exposureUpdateButton')
        assert update is not None and update.isEnabled()
        with patch.object(window, 'confirm_write') as confirmation, patch.object(window.client, 'send', wraps=window.client.send) as send:
            update.click(); update.click()
            send.assert_called_once_with('update_exposure', request_id=ANY)
            confirmation.assert_not_called()
        until(lambda: window.state.get('phase')=='result' and not window.inflight)
        assert window.state['action']=='update_exposure'
        assert window.state['result']['status']=='completed'
        assert not window.state['compatible'] and not window.state['ready']
        assert {row['id'] for row in window.state['features'] if row.get('selected')}=={'exposure'}
        checks.append('exposure-independent-update-no-reinstall-and-fresh-inspection-required')
        # Unknown firmware blocks both write buttons and offers reconnection.
        window.command('reset', scenario='incompatible')
        until(lambda: window.state.get('scenario')=='incompatible' and window.state.get('phase')=='notice')
        prepare('result')
        assert window.state['result']['status']=='blocked'
        assert not window.state['compatible'] and not window.state['ready']
        buttons={b.text(): b for b in window.scroll.widget().findChildren(QPushButton)}
        assert '解锁所选功能' not in buttons
        assert '关闭所选功能' not in buttons
        assert buttons['重新准备并检查'].isEnabled()
        checks.append('incompatible-inspect-blocks-both-writers')
        # Terminate only this synthetic child, while no operation is in flight.
        window.audio_import_flow_active = True  # Synthetic pending import, no camera write.
        window.audio_import_request = 'synthetic-lost-import'
        window.client.process.kill()
        until(lambda: not window.state and not window.client.alive())
        assert not window.camera_operation_active() and window.audio_import_request is None
        checks.append('simulation-service-interruption')
        window.start(); until(lambda: window.state.get('checked'))
        assert window.state['phase']=='notice' and not window.state['device_access']
        checks.append('restart-local-service-without-replay')
        # A separate physical worker receives environment only: no USB access.
        window.mode.setCurrentIndex(0)
        until(lambda: window.state.get('checked') and not window.state.get('simulation',True), timeout=90)
        assert not window.state['device_access'] and not window.state['write_attempted']
        if sys.platform=='win32':
            assert window.state['environment']['ready'],window.state['environment']
        checks.append('physical-environment-only-no-usb')
        with patch.object(window.client, 'send') as send, patch.object(QMessageBox, 'information') as information:
            offer = dict(status='available', version='0.4.10')
            active_page = window.scroll.widget()
            window.check_app_update(automatic=True)
            request = window.app_update_request
            assert request
            send.assert_called_once_with('check_app_update', api_version=1, request_id=request)
            window.on_event(window.client.generation, dict(type='app-update-result', request_id='stale', result=offer))
            assert not window.app_update_button.isVisible()
            window.on_event(window.client.generation, dict(type='app-update-result', request_id=request, result=offer))
            assert window.app_update_button.isVisible() and '0.4.10' in window.app_update_button.text()
            assert window.scroll.widget() is active_page and not window.inflight
            information.assert_not_called()
            window.app_update_button.click()
            download = window.app_update_request
            send.assert_called_with('download_app_update', api_version=1, request_id=download)
            window.on_event(window.client.generation, dict(type='app-update-download-progress', request_id=download, percent=43))
            assert '43%' in window.app_update_button.text() and not window.app_update_button.isEnabled()
            window.on_event(window.client.generation, dict(type='app-update-download-result', request_id=download,
                result=dict(status='downloaded', path='synthetic-update.zip')))
            assert window.app_update_button.text() == '查看已下载的新版'
            window.dismiss_app_update_button.click()
            assert not window.app_update_button.isVisible()
            window.check_app_update()
            request = window.app_update_request
            window.on_event(window.client.generation, dict(type='app-update-result', request_id=request,
                                                           result={'status':'up-to-date'}))
            information.assert_called_once_with(window, '应用更新', '当前已是最新应用版本。')
        checks.append('independent-application-update-offer-dismiss-and-manual-status')
        with patch('feedback.QSettings') as settings, patch.object(window.client, 'send') as send:
            settings.return_value.value.return_value = ''
            window.show_failure_feedback()
            send.assert_called_once_with('preview_failure_feedback', request_id=ANY)
            dialog = window.failure_dialog
            assert dialog is not None and dialog.isVisible()
            assert not dialog.upload_button.isEnabled()
            assert dialog.email.text() == ''
            generation = window.client.generation
            assert not dialog.handle_event(dict(type='error', request_id='unrelated', message='stale'))
            window.on_event(generation, dict(type='failure-feedback-preview', request_id=dialog.preview_request, result={
                'operation_id': 'synthetic-op', 'payload': {'description': 'sanitized fixture'}}))
            assert dialog.upload_button.isEnabled()
            dialog.email.setText('synthetic@example.com')
            dialog.upload_button.click()
            send.assert_called_with('upload_failure_feedback', operation_id='synthetic-op',
                                    description='', email='synthetic@example.com', confirmed=True, request_id=ANY)
            window.on_event(generation, dict(type='failure-feedback-result', request_id=dialog.upload_request,
                                             result={'status':'error','error':'synthetic network error'}))
            assert dialog.isVisible() and dialog.upload_button.isEnabled()
            assert dialog.status.text() == 'synthetic network error'
            page = window.scroll.widget()
            dialog.upload_button.click()
            window.on_event(generation, dict(type='failure-feedback-result', request_id=dialog.upload_request,
                                             result={'status':'received','feedback_id':'synthetic-receipt'}))
            assert not dialog.isVisible() and window.failure_dialog is None
            assert window.scroll.widget() is page
            assert window.feedback_toast.isVisible()
            assert any('synthetic-receipt' in label.text() for label in window.feedback_toast.findChildren(QLabel))
            until(lambda: window.feedback_toast is None, timeout=7)
        checks.append('failure-feedback-retry-then-dismiss-and-toast-no-network')
        # Slot reads are real device operations; only their correlated result
        # or rejection may release the local close guard.
        generation = window.client.generation
        with patch.object(window.client, 'send') as send, patch.object(QMessageBox, 'information'):
            window.refresh_audio_slots()
            request = window.audio_slots_request
            assert request and window.camera_operation_active()
            assert not window.mode.isEnabled() and not window.mode_segments.isEnabled()
            send.reset_mock()
            window.viewing_market = True
            window.open_camera_workspace()
            assert window.viewing_market
            window.confirm_write('unlock')
            for command in ('inspect', 'unlock', 'close', 'update_fl23', 'disconnect_camera'):
                window.command(command)
            send.assert_not_called()
            window.viewing_market = False
            closing = Mock(); window.closeEvent(closing)
            closing.ignore.assert_called_once()
            window.on_event(generation, dict(type='audio-slots-result', request_id='stale', result={'status':'observed','slots':[]}))
            assert window.audio_slots_busy
            window.on_event(generation, dict(type='error', request_id='stale', message='synthetic'))
            assert window.audio_slots_busy
            window.on_event(generation, dict(type='error', request_id=request, message='slot read rejected'))
            assert not window.audio_slots_busy and window.audio_slots_request is None
            assert not window.camera_operation_active()
            window.refresh_audio_slots(); request = window.audio_slots_request
            window.on_event(generation, dict(type='audio-slots-result', request_id=request, result={'status':'observed','slots':[]}))
            assert not window.audio_slots_busy and window.audio_slots_request is None
        checks.append('slot-read-operation-close-guards-and-correlated-completion')
        # Disconnect has no intermediate busy=True event. Only its own reply
        # releases the local reservation; an old idle state/update cannot do so.
        saved = window.state
        generation = window.client.generation
        with patch.object(window.client, 'send') as send, patch.object(QMessageBox, 'information') as notice:
            for cleanup in ('msc-observed', 'unconfirmed'):
                window.command('disconnect_camera')
                request = window.operation_request
                assert request and window.camera_operation_active()
                window.on_event(generation, dict(type='state', state=dict(saved, busy=False), request_id='stale'))
                window.on_event(generation, dict(type='update-result', result={'status':'unchanged'}, request_id='background'))
                assert window.camera_operation_active()
                event = Mock()
                window.closeEvent(event)
                event.ignore.assert_called_once()
                window.on_event(generation, dict(type='state', request_id=request, state=dict(
                    saved, busy=False, connected=False, compatible=False,
                    camera_disconnect={'cleanup_status':cleanup})))
                assert not window.camera_operation_active() and window.operation_request is None
                notice.reset_mock()
                window.closeEvent(Mock())
                notice.assert_not_called()
                assert send.call_args.args[0] == 'shutdown'
                window.closing = False
            window.state = saved
        checks.append('disconnect-terminal-reply-clears-reservation-without-busy-event')
        with patch.object(window.client, 'send'), patch.object(QMessageBox, 'information'):
            window.audio_import_flow_active = True
            window.send_audio_import('plan_audio_import', slot=1)
            request = window.audio_import_request
            window.on_event(generation, dict(type='error', request_id='unrelated', message='synthetic'))
            assert window.audio_import_flow_active
            window.on_event(generation, dict(type='error', request_id=request, message='synthetic import rejected'))
            assert not window.camera_operation_active()
            assert window.audio_error_text == 'synthetic import rejected'
        checks.append('audio-request-rejection-clears-only-matching-flow')
        with patch.object(window.client, 'send', side_effect=BrokenPipeError('synthetic')):
            window.audio_import_flow_active = True
            window.send_audio_import('execute_audio_import', plan_digest='synthetic')
            assert not window.camera_operation_active() and window.audio_import_request is None
        checks.append('audio-transport-failure-clears-local-flow-with-uncertain-result')
        value=dict(ok=True, checks=checks, device_access=False, write_attempted=False)
    except Exception as exc:
        value=dict(ok=False,checks=checks,error=str(exc),device_access=False)
    finally:
        window.close()
        until(lambda: not window.client.alive(), timeout=20)
    if report is not None:
        report.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return 0 if value['ok'] else 1
