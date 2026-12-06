"""Line-delimited JSON worker for the real USB desktop mode.

This bridge intentionally exposes only the fixed preparation and device
commands.  It does not accept a backend, profile, arbitrary path, shell
command or simulation scenario.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from threading import Event, Lock, Thread
import time
import uuid

from .app_updates import check_app_update, download_app_update, download_install_signature
from .controller import DesktopController, connection_recovery_hint
from .update_service import DesktopUpdateService
from .protocol import decode_request, event
from ..custom_sound_slots import valid_slot
from ..device_protocol import DeviceBusyError
from ..host_diagnostics import host_diagnostics, observe_exception
from ..operations import default_state_dir
from ..usage import UsageReporter
from ..failure_feedback import FailureTrace, build_failure_archive, failure_details
from .. import feedback as failure_feedback
from ..feedback import build_feedback
from ..feedback_delivery import FailureDelivery
from ..reinstallation import ReinstallationStateError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state-dir', type=Path, default=None,
                        help='本机操作记录目录；默认使用系统状态目录')
    parser.add_argument('--backup-dir', type=Path, default=None,
                        help='功能状态备份目录；默认 ~/Documents/A6700 Backups')
    args = parser.parse_args()

    controller = DesktopController(None, mode='physical', physical_state_dir=args.state_dir,
                                   physical_backup_dir=args.backup_dir)
    feedback_state = args.state_dir or getattr(controller.service, 'state_dir', None) or default_state_dir()
    usage = UsageReporter(feedback_state)
    failure_report = None
    failure_archive = None
    failure_export = None
    failure_upload_lock = Lock()
    automatic_thread = None
    failure_preview_id = None
    support_thread = None
    failure_trace = FailureTrace()
    output_lock = Lock()
    # Authentication suppresses raw legacy ProductInfo through a stdout
    # redirect. Keep protocol progress on the original JSON output stream.
    protocol_output = sys.stdout
    protocol_output_closed = Event()
    def send_failure(report, archive, description='', email='', *, automatic=False):
        with failure_upload_lock:
            if automatic and not failure_feedback.auto_failure_enabled(feedback_state):
                return None
            return failure_feedback.upload_feedback(
                report, description, state_dir=feedback_state,
                include_artifact=False, email=email, failure_archive=archive)

    def send_saved_failure(job, archive):
        if job.get('legacy_record'):
            with failure_upload_lock:
                if not failure_feedback.auto_failure_enabled(feedback_state): return None
                return failure_feedback.retry_saved_feedback(job['legacy_record'], delivery.legacy_state(job))
        return send_failure(job['report'], archive, job['description'], job['email'], automatic=job['automatic'])

    delivery = FailureDelivery(feedback_state, send_saved_failure,
        changed=lambda: emit('state', state=controller.snapshot()))

    def emit(kind, request_id=None, *, failure_outcome=None, host_evidence=None, **values):
        nonlocal failure_report, failure_archive, failure_export, failure_preview_id
        scheduled = None
        if kind == 'state':
            state = values['state']
            try:
                usage.observe(state)
            except (OSError, ValueError, DeviceBusyError):
                pass
            state['usage'] = usage.snapshot()
            state['automatic_failure_feedback'] = failure_feedback.auto_failure_enabled(feedback_state)
            state['feedback_delivery'] = delivery.snapshot()
            if state.get('busy') and failure_trace.identity != state.get('operation_id'):
                failure_trace.begin(state['operation_id'], state)
            outcome = failure_outcome if failure_outcome is not None else controller.last_report
            # Only the operation thread has the final outcome and host evidence.
            candidate = None
            if host_evidence is not None or failure_trace.identity != state.get('operation_id'):
                candidate = failure_trace.report(state, outcome, host_evidence)
            if candidate is not None:
                if failure_report is None or candidate['operation_id'] != failure_report['operation_id']:
                    failure_report = candidate
                    failure_preview_id = None
                    archive_event = dict(step_id='diagnostic_archive_expected', phase=candidate['stage_id'],
                        status='observed', source='core', elapsed_ms=candidate['events'][-1]['elapsed_ms'] if candidate['events'] else 0)
                    candidate['events'].insert(-1, archive_event)
                    try:
                        known_edits = {edit.id for edit in controller.service.profile.catalog.edits}
                        failure_export = failure_details(candidate, outcome, state, known_edits)
                        failure_archive = build_failure_archive(candidate, failure_export)
                    except (ValueError, TypeError, KeyError):
                        archive_event.update(step_id='diagnostic_archive_build_failed', status='failed')
                        failure_archive = None
                        failure_export = None
                    if state['automatic_failure_feedback']:
                        scheduled = candidate, failure_archive
            elif state.get('busy'):
                failure_report = None
                failure_archive = None
                failure_export = None
                failure_preview_id = None
        with output_lock:
            if not protocol_output_closed.is_set():
                try:
                    print(json.dumps(event(kind, request_id=request_id, **values), ensure_ascii=False), flush=True,
                          file=protocol_output)
                except (BrokenPipeError, OSError):
                    # The GUI disappearing is not a transaction failure. Keep
                    # draining the existing operation and its durable receipt.
                    protocol_output_closed.set()
        if scheduled is not None:
            try:
                delivery.submit(*scheduled, automatic=True)
            except (OSError, ValueError, TypeError, KeyError):
                delivery.last = dict(status='error', message='自动日志未能保存，请点击上传本次异常日志，或导出报告交给维护者。')
            # Show queue persistence/failure immediately, even if networking is
            # disabled or the previous upload is still in progress.
            emit('state', state=controller.snapshot())

    thread = None
    update_thread = None
    audio_thread = None
    app_update_thread = None
    app_update_offer = None
    update_service = DesktopUpdateService(
        args.state_dir, adapter_set=controller.service.adapter_set,
        audio_import_ready=os.environ.get('A6700_AUDIO_IMPORT_PREVIEW') == '1')
    guided_thread = None
    guided_cancel = None
    guided_session = None
    last_diagnostic = None

    def device_job_alive():
        # An audio reader/writer reuses the same captured USB session without
        # reserving controller.busy. Serialize both directions in the worker,
        # regardless of which desktop sent the command. Network-only update
        # checks do not own that session and must not reserve this gate.
        return controller.busy or any(
            worker is not None and worker.is_alive()
            for worker in (thread, guided_thread, audio_thread))

    def update_or_audio_job_alive():
        return any(worker is not None and worker.is_alive()
                   for worker in (update_thread, audio_thread))

    def require_device_idle():
        if device_job_alive():
            raise ValueError('请等待当前相机操作结束。')

    from .. import diagnostics as diagnostics_module
    recovered_state_dir = args.state_dir if args.state_dir is not None else controller.service.state_dir
    recovered_recorder = diagnostics_module.load_unfinished_recorder(recovered_state_dir)
    if recovered_recorder is not None:
        guided_session = dict(recovered_recorder, started=time.monotonic(), collecting=False,
                              recorder=dict(recovered_recorder))
    else:
        from .. import feedback as feedback_module
        if os.environ.get('POWERFUL6700_POST_UPDATE_START') != '1':
            last_diagnostic = feedback_module.recover_diagnostic(recovered_state_dir)
        if last_diagnostic is not None:
            emit('diagnostic-result', result=last_diagnostic)

    def run(request_id):
        with host_diagnostics() as evidence:
            run_operation(request_id, evidence)

    def run_operation(request_id, evidence):
        # Keep fallback exception reports from attaching a previous run.
        controller.last_report = None

        def progress(message):
            failure_trace.progress(message)
            emit('progress', message=message, request_id=request_id)
        try:
            takeover = controller.action == 'takeover'
            state = controller.run_takeover(progress) if takeover else controller.run_reserved(progress)
            emit('state', state=state, request_id=request_id,
                 failure_outcome=None if takeover else controller.last_report, host_evidence=evidence)
        except (Exception, KeyboardInterrupt) as exc:
            observe_exception(exc)
            with controller.lock:
                controller.busy = False
                controller.compatible = False
                controller.confirmed.clear()
                controller.features = []
                controller.phase = 'result'
                controller.revision += 1
                detail = str(exc).strip() or '重新检查环境、准备状态和 USB 连接后再试。'
                cancelled = isinstance(exc, KeyboardInterrupt)
                controller.result = dict(status='cancelled' if cancelled else 'error',
                    title='连接检查已取消' if cancelled else '真实设备服务发生错误',
                    detail=detail, success=False,
                    error=detail, simulation=False, device_access=True, write_attempted=False)
                if isinstance(exc, DeviceBusyError):
                    try:
                        takeover = controller.takeover_manager.prepare(exc.lock_path)
                    except (OSError, ValueError):
                        takeover = dict(available=False, confirmation='', owner='', pid=0,
                                        detail='无法确认占用者，请先退出其他相机软件再连接。')
                    controller.device_access = False
                    controller.result.update(status='connection-busy', title='相机连接正被其他工具使用',
                        detail=takeover['detail'], device_access=False, takeover=takeover)
                elif controller.action == 'inspect' and not cancelled:
                    hint = connection_recovery_hint(detail)
                    if hint:
                        controller.result.update(title='相机连接未完成', detail=hint)
                elif controller.action == 'takeover':
                    controller.device_access = False
                    controller.result.update(title='未完成连接接管', device_access=False)
            state = controller.snapshot()
            outcome = controller.last_report
            if (outcome is None and not isinstance(exc, DeviceBusyError)
                    and state['action'] in ('unlock', 'close', 'restore', 'update_ftp', 'update_exposure', 'update_fl23', 'recover_custom_sound')):
                # No transaction receipt survived. Keep the wire's historical
                # boolean, but explicitly override its meaning in the result.
                with controller.lock:
                    controller.result.update(write_status_unknown=True, title='操作结果待核实',
                        detail='未取得本次操作的完整结果，无法确认是否已写入。请保留本机记录，先重新检查，不要重复写入。')
                state = controller.snapshot()
                outcome = {'write_attempted': None}
            emit('state', state=state, request_id=request_id, failure_outcome=outcome, host_evidence=evidence)

    def run_update(request_id):
        try:
            result = update_service.check()
        except Exception:
            result = dict(status="error", cache_status="unavailable")
        emit("update-result", result=result, request_id=request_id,
             operation_id=controller.operation_id)

    def _app_updates_root():
        if args.state_dir is not None:
            return Path(args.state_dir) / 'app-updates'
        primary = default_state_dir() / 'app-updates'
        from ..host_io import default_user_cache_root, is_directory_writable
        if sys.platform == 'win32' and not is_directory_writable(primary):
            return default_user_cache_root() / 'app-updates'
        return primary

    def run_app_update(request_id):
        nonlocal app_update_offer
        try:
            result = check_app_update(cache_path=_app_updates_root() / 'index-cache.json')
        except Exception:
            result = dict(status='unavailable')
        app_update_offer = result if result['status'] == 'available' else None
        emit('app-update-result',
             result={key: result[key] for key in ('status', 'version', 'installable') if key in result},
             request_id=request_id)

    def run_app_download(offer, request_id):
        def progress(percent):
            emit('app-update-download-progress', percent=percent, request_id=request_id)
        try:
            folder = _app_updates_root() / offer['version']
            path = download_app_update(offer, folder, progress)
            if offer.get('installable'):
                download_install_signature(offer, path)
        except ValueError:
            result = dict(status='verification-failed')
        except Exception:
            result = dict(status='download-failed')
        else:
            result = dict(status='downloaded', path=str(path.resolve()))
        emit('app-update-download-result', result=result, request_id=request_id)

    def run_audio_catalog(request_id):
        try:
            result = update_service.audio_catalog()
        except Exception:
            result = dict(status="error", packages=[])
        try:
            result["slots"] = update_service.audio_slots()
        except Exception:
            from ..custom_sound_slots import slot_inventory
            result["slots"] = slot_inventory()
        emit("audio-result", result=result, request_id=request_id,
             operation_id=controller.operation_id)

    def run_audio_slots(request_id):
        was_connected = controller.service.connected
        try:
            result = controller.service.read_audio_slots()
        except Exception as exc:
            from ..custom_sound_slots import slot_inventory
            result = dict(status='error', slots=slot_inventory(),
                          error=str(exc).strip() or '相机槽位读取失败。')
        if was_connected and not controller.service.connected and not controller.busy:
            emit('state', state=controller.end_session(), request_id=request_id)
        emit('audio-slots-result', result=result, request_id=request_id,
             operation_id=controller.operation_id)

    def run_audio_preview(request_id, package_id, sound_id):
        try:
            result = update_service.audio_preview(package_id, sound_id)
        except Exception as exc:
            result = dict(status="error", error=str(exc).strip() or "音频试听准备失败。")
        emit("audio-preview-result", result=result, request_id=request_id,
             operation_id=controller.operation_id)

    def run_audio_export(request_id, request):
        try:
            result = update_service.export_audio_package(
                request.get('path'), package_id=request.get('package_id'),
                version=request.get('version'), title=request.get('title'),
                description=request.get('description'), author=request.get('author'),
                license=request.get('license'), sound_title=request.get('sound_title'))
        except Exception as exc:
            result = dict(status="error", error=str(exc).strip() or "音频包导出失败。")
        emit("audio-export-result", result=result, request_id=request_id,
             operation_id=controller.operation_id)

    def run_audio_import_plan(request_id, request):
        try:
            result = update_service.plan_audio_import(
                request.get('source'), path=request.get('path'),
                target_slot=request.get('slot'),
                package_id=request.get('package_id'),
                sound_id=request.get('sound_id'),
                filename=request.get('filename'))
        except Exception as exc:
            result = dict(status="error", error=str(exc).strip() or "音频导入计划生成失败。")
        emit("audio-import-plan-result", result=result, request_id=request_id,
             operation_id=controller.operation_id)

    def run_audio_import_batch(request_id, package_id):
        try:
            result = update_service.plan_audio_import_batch(package_id)
        except Exception as exc:
            result = dict(status="error", error=str(exc).strip() or "音频批量导入计划生成失败。")
        emit("audio-import-batch-result", result=result, request_id=request_id,
             operation_id=controller.operation_id)

    def run_audio_import_confirmation(request_id, request):
        try:
            result = update_service.confirm_audio_import(
                request.get('plan_digest'), request.get('confirmed'))
        except Exception as exc:
            result = dict(status="error", error=str(exc).strip() or "音频导入确认失败。")
        emit("audio-import-confirmation-result", result=result, request_id=request_id,
             operation_id=controller.operation_id)

    def run_audio_import_gate(request_id, plan_digest):
        try:
            result = update_service.gate_audio_import(plan_digest)
        except Exception as exc:
            result = dict(status="error", error=str(exc).strip() or "音频导入执行门禁检查失败。")
        emit("audio-import-gate-result", result=result, request_id=request_id,
             operation_id=controller.operation_id)

    def run_audio_import_batch_confirmation(request_id, request):
        try:
            result = update_service.confirm_audio_import_batch(
                request.get('batch_digest'), request.get('confirmed'))
        except Exception as exc:
            result = dict(status="error", error=str(exc).strip() or "音频批量导入确认失败。")
        emit("audio-import-batch-confirmation-result", result=result,
             request_id=request_id, operation_id=controller.operation_id)

    def run_audio_import_batch_gate(request_id, batch_digest):
        try:
            result = update_service.gate_audio_import_batch(batch_digest)
        except Exception as exc:
            result = dict(status="error", error=str(exc).strip() or "音频批量导入执行门禁检查失败。")
        emit("audio-import-batch-gate-result", result=result,
             request_id=request_id, operation_id=controller.operation_id)

    def run_audio_import_execution(request_id, plan_digest):
        try:
            plan, candidate = update_service.prepare_audio_import_execution(plan_digest)
        except Exception as exc:
            emit("audio-import-execute-result",
                 result=dict(status="error",
                             error=str(exc).strip() or "音频导入执行准备失败。"),
                 request_id=request_id, operation_id=controller.operation_id)
            return

        def execute():
            was_connected = controller.service.connected
            try:
                result = controller.service.execute_audio_import(
                    plan, candidate,
                    progress=lambda message: emit(
                        "audio-import-execute-progress", message=message,
                        request_id=request_id, operation_id=controller.operation_id))
            except Exception as exc:
                result = dict(status="error",
                              error=str(exc).strip() or "音频导入执行失败。")
            if was_connected and not controller.service.connected and not controller.busy:
                emit("state", state=controller.end_session(), request_id=request_id)
            emit("audio-import-execute-result", result=result,
                 request_id=request_id, operation_id=controller.operation_id)

        nonlocal audio_thread
        audio_thread = Thread(target=execute, daemon=True)
        audio_thread.start()

    def run_diagnostic(camera, request_id):
        nonlocal last_diagnostic
        if camera:
            require_device_idle()
        if controller.busy or (thread is not None and thread.is_alive()) or (guided_thread is not None and guided_thread.is_alive()):
            raise ValueError('请先等待当前相机操作结束。')
        if camera:
            # The diagnostic collector owns a fresh backend and device lock.
            # Close the app's authenticated session before it starts.
            emit('state', state=controller.end_session())
        from .. import diagnostics
        result = diagnostics.export(
            camera=camera,
            progress=lambda message: emit('diagnostic-progress', message=message, request_id=request_id),
        )
        last_diagnostic = result
        emit('diagnostic-result', result=result, request_id=request_id)

    def emit_guided(status, **values):
        payload = dict(status=status, request_id=guided_session.get('request_id') if guided_session else None)
        if guided_session is not None:
            payload['operation_id'] = guided_session['operation_id']
        payload.update(values)
        emit('guided-state', request_id=payload.pop('request_id', None), **payload)

    def guided_event(name, elapsed):
        definitions = {
            'waiting_msc': ('waiting_msc', 'wait_msc', 'wait', 'waiting', 'timer'),
            'unplug_required': ('unplug_required', 'usb_unplug', 'wait', 'waiting', 'user'),
            'user_action_required': ('waiting_user', 'user_switch', 'acceptance', 'waiting', 'user'),
            'disconnect_observed': ('disconnected', 'usb_disconnected', 'restart', 'observed', 'device'),
            'reconnect_observed': ('reconnected', 'msc_returned', 'restart', 'observed', 'device'),
        }
        status, step, phase, event_status, source = definitions[name]
        guided_session['events'].append(dict(step_id=step, phase=phase, status=event_status,
                                             source=source, elapsed_ms=elapsed))
        emit_guided(status)

    def guided_job_alive():
        return guided_thread is not None and guided_thread.is_alive()

    def _collect_guided():
        nonlocal last_diagnostic
        if guided_session.get('recorder') is None:
            # Never turn a recovered session with missing identity into a
            # successful camera-only report with no operation history.
            result = dict(status='error', camera=True, mode='guided',
                          operation_id=guided_session.get('operation_id'),
                          error='录制身份缺失，未读取或清理机内历史。')
            guided_session['collecting'] = False
            last_diagnostic = result
            emit('diagnostic-result', result=result, request_id=guided_session.get('request_id'))
            emit_guided('awaiting_retrieval', error='录制身份恢复不完整，未读取或清理机内历史。请重启应用恢复后再取回。')
            return
        reusable = (guided_session.get('recorder') is not None
                    and getattr(controller.service, 'connected', False)
                    and controller.service._session_backend is not None)
        if reusable:
            emit('diagnostic-progress', message='正在复用当前相机服务连接，直接停止记录并取回日志…')
            try:
                result = controller.service.collect_operation_log(
                    operation_id=guided_session['operation_id'], recorder=guided_session['recorder'],
                    progress=lambda message: emit('diagnostic-progress', message=message,
                                                  request_id=guided_session.get('request_id')),
                    guided_events=guided_session['events'])
            except (Exception, KeyboardInterrupt) as exc:
                if guided_session.get('recorder', {}).get('stop_attempted'):
                    guided_session['collecting'] = False
                    result = dict(status='error', camera=True, mode='guided',
                        operation_id=guided_session['operation_id'],
                        recorder_stop_attempted=True,
                        error=str(exc).strip() or '停止请求结果未确认。')
                    last_diagnostic = result
                    emit('diagnostic-result', result=result, request_id=guided_session.get('request_id'))
                    emit_guided('awaiting_retrieval', error='停止请求已发起，但结果未确认。为防止重复停止，未自动重连或重试；请保留现场并联系维护者。')
                    return
                # Only a pre-STOP transport failure is safe to retry through a
                # fresh MSC session. The durable recorder marker above prevents
                # a lost STOP response from being sent again automatically.
                emit('diagnostic-progress', message='当前服务连接不可用，改为等待 MSC 后取回已保存日志…')
            else:
                last_diagnostic = result
                if result.get('status') == 'collected':
                    guided_session['recorder'] = None
                    emit('state', state=controller.end_session())
                    emit('diagnostic-result', result=result, request_id=guided_session.get('request_id'))
                    emit_guided('collected')
                elif result.get('recorder_stop_attempted'):
                    guided_session['collecting'] = False
                    emit('diagnostic-result', result=result, request_id=guided_session.get('request_id'))
                    emit_guided('awaiting_retrieval', error='停止请求已发起，但结果未确认。为防止重复停止，未自动重连或重试；请保留现场并联系维护者。')
                else:
                    # export() returns pre-STOP USB failures as incomplete
                    # instead of raising. Do not keep reusing that dead session.
                    emit('diagnostic-progress', message='本次尚未发起停止请求；关闭失效连接，改为等待稳定 MSC 后取回…')
                if result.get('status') == 'collected' or result.get('recorder_stop_attempted'):
                    return
        from ..guided_diagnostics import stable_msc_observed
        from .. import diagnostics
        for attempt in range(1, 4):
            emit('state', state=controller.end_session())
            if not stable_msc_observed(timeout_seconds=120):
                guided_session['collecting'] = False
                emit_guided('awaiting_retrieval', error='记录已保存在相机。请重新连接 USB；如已关机请先开机。等待 MSC 后再次取回，不需要重新复现。')
                return
            emit('diagnostic-progress', message='相机 MSC 已连续稳定出现，等待 USB 服务完成枚举…')
            time.sleep(2.0)
            emit('diagnostic-progress', message='正在重新建立采集服务并停止机内记录（第 %d/3 次连接）…' % attempt)
            try:
                result = diagnostics.export(
                    camera=True, operation_id=guided_session['operation_id'], mode='guided',
                    guided_events=guided_session['events'],
                    recorder=guided_session.get('recorder'),
                    progress=lambda message: emit('diagnostic-progress', message=message, request_id=guided_session.get('request_id')),
                )
            except (Exception, KeyboardInterrupt) as exc:
                if guided_session.get('recorder', {}).get('stop_attempted') or attempt == 3:
                    result = dict(status='error', camera=True, mode='guided',
                        operation_id=guided_session['operation_id'],
                        recorder_stop_attempted=bool(guided_session.get('recorder', {}).get('stop_attempted')),
                        error=str(exc).strip() or '诊断导出未完成。')
                    last_diagnostic = result
                    guided_session['collecting'] = False
                    emit('diagnostic-result', result=result, request_id=guided_session.get('request_id'))
                    detail = ('停止请求结果未确认。未自动重试；请保留现场并联系维护者。'
                              if result.get('recorder_stop_attempted') else
                              '取回中断：%s 机内记录仍保留，可在 MSC 稳定后重试，不需要重新录制。' % (
                                  str(exc).strip() or '相机连接不可用。'))
                    emit_guided('awaiting_retrieval', error=detail)
                    return
                emit('diagnostic-progress', message='第 %d 次连接未完成且停止请求尚未发起；释放会话，继续等待设备重枚举…' % attempt)
                continue
            last_diagnostic = result
            if result.get('status') == 'collected':
                guided_session['recorder'] = None
                emit('diagnostic-result', result=result, request_id=guided_session.get('request_id'))
                emit_guided('collected')
                return
            if result.get('recorder_stop_attempted') or attempt == 3:
                guided_session['collecting'] = False
                emit('diagnostic-result', result=result, request_id=guided_session.get('request_id'))
                detail = ('停止请求已发起，但结果未确认。未自动重试；请保留现场并联系维护者。'
                          if result.get('recorder_stop_attempted') else
                          '机内记录尚未完整取回。请确认相机仍连接且 MSC 稳定后重试；不需要重新复现。')
                emit_guided('awaiting_retrieval', error=detail)
                return
            emit('diagnostic-progress', message='第 %d 次连接未完成且停止请求尚未发起；继续等待设备重枚举后重试…' % attempt)

    def run_collect_guided():
        try:
            _collect_guided()
        except (Exception, KeyboardInterrupt) as exc:
            if guided_session is None:
                emit_guided('error', error=str(exc).strip() or '日志取回未完成。')
                return
            guided_session['collecting'] = False
            emit_guided('awaiting_retrieval', error='日志尚未完整取回：%s 原记录仍保留，可直接重试。' % (
                str(exc).strip() or '相机连接中断。'))

    def collect_guided():
        nonlocal guided_thread
        if guided_session is None:
            raise ValueError('请先开始引导复现。')
        if guided_job_alive():
            raise ValueError('当前采集步骤尚未结束，请稍候或先取消重新采集。')
        guided_session['collecting'] = True
        if guided_cancel is not None:
            guided_cancel.set()
        emit_guided('collecting')
        emit('diagnostic-progress', message='正在结束录制；记录已保存在相机。如刚重新接线或开机，请稍等。')
        guided_thread = Thread(target=run_collect_guided, daemon=True)
        guided_thread.start()

    def watch_guided():
        from ..guided_diagnostics import watch
        try:
            outcome = watch(guided_cancel, guided_event)
            if outcome == 'reconnected':
                emit_guided('awaiting_retrieval', error='USB 已稳定恢复。请在相机旁确认连接无误后，点击“结束录制”取回日志。')
            elif outcome == 'timeout':
                emit_guided('timeout')
            elif outcome == 'cancelled' and not guided_session.get('collecting'):
                emit_guided('cancelled')
        except (Exception, KeyboardInterrupt) as exc:
            emit_guided('error', error=str(exc).strip() or '复现监测未完成。')

    def emit_recording_ready(session):
        recorder = session.get('recorder') or {}
        if recorder.get('sampling_pending'):
            emit_guided('waiting_user', error='日志服务已启动；创意外观探针正在初始化，可继续操作。')
        elif recorder.get('sampling_degraded'):
            emit_guided('waiting_user', error='日志服务已启动；创意外观采样失败（ERR=%s），仍可继续操作，错误已保存。' %
                        recorder.get('sampling_error'))
        else:
            emit_guided('waiting_user')

    def start_guided(request_id):
        nonlocal guided_thread, guided_cancel, guided_session, last_diagnostic
        if controller.busy or (thread is not None and thread.is_alive()) or (guided_thread is not None and guided_thread.is_alive()):
            raise ValueError('请先等待当前相机操作或复现监测结束。')
        if guided_session is not None:
            raise ValueError('检测到上次未取回的机内记录；请先结束录制取回，不要开始新的录制。')
        if not controller.compatible or not getattr(controller.service, 'connected', False):
            raise ValueError('请先连接并检查相机，确认采集服务正常后再开始录制。')
        guided_cancel = Event()
        guided_session = dict(operation_id=str(uuid.uuid4()), request_id=request_id, started=time.monotonic(), events=[], collecting=False)
        last_diagnostic = None
        emit_guided('starting')
        guided_session['recorder'] = controller.service.start_operation_log(
            operation_id=guided_session['operation_id'],
            progress=lambda message: emit('diagnostic-progress', message=message))
        guided_session['events'].append(dict(step_id='operation_recorder', phase='connect',
                                             status='passed', source='device', elapsed_ms=0))
        # Keep the authenticated service session open. The camera remains usable
        # for on-screen operation in this state; collection reuses this backend.
        # If the user unplugs/reboots, collection falls back to persisted MSC.
        emit_recording_ready(guided_session)

    def run_restart_guided(session, cancel, request_id):
        nonlocal guided_session, last_diagnostic
        old_result = None
        old_log_cleared = False
        try:
            if not getattr(controller.service, 'connected', False):
                emit('diagnostic-progress', message='正在连接相机并恢复采集服务；此步骤不会开始新录制…',
                     request_id=request_id)
                controller.service.perform('inspect', progress=lambda message: emit(
                    'diagnostic-progress', message=message, request_id=request_id))
                with controller.lock:
                    controller.compatible = True
                    controller.phase = 'home'
                    controller.revision += 1
                emit('state', state=controller.snapshot(), request_id=request_id)
                emit('diagnostic-progress', message='相机服务已恢复，准备处理旧日志…', request_id=request_id)
            if cancel.is_set():
                emit_guided('awaiting_retrieval', error='已取消重新录制；原日志未清理，可取回上传或再次重新录制。')
                return
            recorder = session.get('recorder')
            if recorder is not None:
                emit('diagnostic-progress', message='正在停止旧记录并取回相机内日志；完成后才会清理…',
                     request_id=request_id)
                old_result = controller.service.collect_operation_log(
                    operation_id=session['operation_id'], recorder=recorder,
                    progress=lambda message: emit('diagnostic-progress', message=message,
                                                  request_id=request_id),
                    guided_events=session['events'])
                if old_result.get('status') != 'collected':
                    session['collecting'] = False
                    emit('diagnostic-result', result=old_result, request_id=request_id)
                    emit_guided('awaiting_retrieval', error='旧日志尚未完整取回，未开始新录制。请先重试取回。')
                    return
                session['recorder'] = None
                old_log_cleared = True
                last_diagnostic = old_result
                emit('diagnostic-progress', message='旧日志已取回并清理，准备启动新录制…', request_id=request_id)
            if cancel.is_set():
                if old_result is not None:
                    emit('diagnostic-result', result=old_result, request_id=request_id)
                emit_guided('cancelled', error='已取消重新录制；旧日志已保留在本机，可直接上传。')
                if guided_session is session:
                    guided_session = None
                return

            session.update(operation_id=str(uuid.uuid4()), request_id=request_id,
                           started=time.monotonic(), events=[], collecting=False, recorder=None)
            last_diagnostic = None
            emit_guided('starting')
            emit('diagnostic-progress', message='正在启动新的机内记录，请稍候…', request_id=request_id)
            session['recorder'] = controller.service.start_operation_log(
                operation_id=session['operation_id'],
                progress=lambda message: emit('diagnostic-progress', message=message,
                                              request_id=request_id))
            session['events'].append(dict(step_id='operation_recorder', phase='connect',
                                          status='passed', source='device', elapsed_ms=0))
            if cancel.is_set():
                session['collecting'] = True
                emit_guided('collecting')
                emit('diagnostic-progress', message='已收到取消请求，正在正常停止新记录并取回日志…',
                     request_id=request_id)
                _collect_guided()
            else:
                emit_recording_ready(session)
        except (Exception, KeyboardInterrupt) as exc:
            session['collecting'] = False
            detail = str(exc).strip() or '重新采集未完成。'
            if session.get('recorder') is not None and not old_log_cleared:
                emit_guided('awaiting_retrieval', error='重新录制已停止，原日志未清理：%s' % detail)
            elif session.get('recorder') is not None:
                emit_guided('awaiting_retrieval', error='新记录已保留，可直接取回：%s' % detail)
            else:
                if old_result is not None:
                    emit('diagnostic-result', result=old_result, request_id=request_id)
                emit_guided('error', error='未开始新录制：%s' % detail)
                if guided_session is session:
                    guided_session = None
        finally:
            session['restarting'] = False

    def restart_guided(request_id):
        nonlocal guided_thread, guided_cancel, last_diagnostic
        if controller.busy or (thread is not None and thread.is_alive()) or (guided_thread is not None and guided_thread.is_alive()):
            raise ValueError('请先等待当前相机操作结束。')
        if guided_session is None:
            start_guided(request_id)
            return
        guided_cancel = Event()
        guided_session['restarting'] = True
        guided_session['collecting'] = False
        guided_session['request_id'] = request_id
        last_diagnostic = None
        emit_guided('restarting')
        emit('diagnostic-progress', message='正在准备重新录制；会先取回并清理旧日志，再启动新记录。',
             request_id=request_id)
        guided_thread = Thread(target=run_restart_guided,
                               args=(guided_session, guided_cancel, request_id), daemon=True)
        guided_thread.start()

    def cancel_guided():
        if guided_cancel is None or guided_session is None:
            raise ValueError('当前没有正在进行的复现监测。')
        if guided_job_alive():
            guided_cancel.set()
            guided_session['cancel_requested'] = True
            if guided_session.get('restarting'):
                emit_guided('cancelling')
                emit('diagnostic-progress', message='已请求取消；等待当前 USB 请求返回，不会强制断开相机或重发操作。')
            else:
                emit('diagnostic-progress', message='正在安全完成当前停止和取回步骤，请稍候；不会强制中断 USB。')
            return
        # Idle recording has no worker. Cancelling uses the normal joined stop,
        # retrieval and cleanup path instead of leaving the camera logger alive.
        collect_guided()

    def upload_feedback(description, images=None, request_id=None):
        nonlocal last_diagnostic
        # A unified collect-then-upload caller may already have queued its
        # upload command. Let the background collector publish the report first.
        if guided_job_alive() and guided_session is not None and (
                guided_session.get('collecting') or guided_session.get('restarting')):
            guided_thread.join()
        if images is None:
            images = []
        if not isinstance(images, list) or len(images) > 12:
            raise ValueError('一次最多上传 12 张图片。')
        for item in images:
            if not isinstance(item, str):
                raise ValueError('图片路径无效。')
            path = Path(item)
            if path.is_symlink() or not path.is_file():
                raise ValueError('图片必须是普通文件。')
        from .. import feedback
        if last_diagnostic is None:
            # Text/image-only feedback is a supported first-class flow. Keep a
            # synthetic local operation identity so network retries are idempotent.
            last_diagnostic = dict(status='not_requested', path=None,
                                   operation_id=str(uuid.uuid4()), mode='not_requested', events=[])
        include_artifact = bool(last_diagnostic.get('status') == 'collected' and last_diagnostic.get('path'))
        result = feedback.upload_feedback(last_diagnostic, description, state_dir=feedback_state,
                                          include_artifact=include_artifact, images=images)
        emit('feedback-result', result=result, request_id=request_id)

    if guided_session is not None:
                emit_guided('awaiting_retrieval', error='检测到上次断电前已保存的机内记录。请连接并检查相机后，点击“结束录制”或“上传意见反馈”取回；不需要重新复现。')

    emit('state', state=controller.snapshot())
    for raw in sys.stdin:
        request_id = None
        try:
            request = decode_request(raw)
            request_id = request.get('request_id')
            command = request['command']
            if command in ('prepare_and_inspect', 'takeover', 'inspect', 'unlock', 'close',
                           'backup', 'restore', 'update_fl23', 'update_ftp', 'update_exposure',
                           'recover_custom_sound', 'environment', 'restart_preparation'):
                require_device_idle()
            if command in ('start_usage', 'set_usage'):
                try:
                    if command == 'start_usage':
                        if automatic_thread is None:
                            automatic_thread = Thread(target=delivery.run, daemon=True)
                            automatic_thread.start()
                        usage.start_session()
                    else:
                        usage.set_enabled(request.get('enabled'))
                except (OSError, DeviceBusyError):
                    if command == 'set_usage':
                        raise ValueError('统计设置未能保存，请稍后重试。') from None
                emit('state', state=controller.snapshot(), request_id=request_id)
                continue
            if command == 'set_automatic_failure_feedback':
                enabled = request.get('enabled')
                try:
                    failure_feedback.set_auto_failure_enabled(feedback_state, enabled)
                except OSError:
                    raise ValueError('自动上传设置未能保存，请稍后重试。') from None
                delivery.wake.set()
                emit('state', state=controller.snapshot(), request_id=request_id)
                continue
            if command == 'preview_failure_feedback':
                if controller.busy or failure_report is None:
                    raise ValueError('请先完成当前操作。')
                failure_preview_id = failure_report['operation_id']
                preview = build_feedback(failure_report)
                preview.pop('feedback_id')  # Assigned when confirming the final description.
                emit('failure-feedback-preview', result=dict(
                    operation_id=failure_report['operation_id'],
                    payload=preview,
                    details=failure_export,
                    archive_bytes=len(failure_archive) if failure_archive else 0,
                    destination='https://powerful6700-api.susukele.com', retention_days=30),
                    request_id=request_id)
                continue
            if command == 'upload_failure_feedback':
                if (controller.busy or failure_report is None or request.get('confirmed') is not True
                        or request.get('operation_id') != failure_report['operation_id']
                        or failure_preview_id != failure_report['operation_id']
                        or (support_thread is not None and support_thread.is_alive())):
                    raise ValueError('请先打开并确认本次失败报告。')
                report = dict(failure_report)
                archive = failure_archive
                description = request.get('description', '')
                email = request.get('email', '')
                if not isinstance(description, str) or len(description) > 2000:
                    raise ValueError('问题描述无效。')
                try:
                    build_feedback(report, description, email=email)
                except ValueError as exc:
                    emit('failure-feedback-result', result=dict(status='invalid', error=str(exc)), request_id=request_id)
                    continue
                def upload_failure(report=report, archive=archive, description=description, email=email, identity=request_id):
                    try:
                        key = delivery.submit(report, archive, automatic=False, description=description, email=email)
                        value = delivery.deliver(key)
                    except Exception:
                        value = dict(status='error', error='日志上传未完成，请稍后重试。')
                    emit('failure-feedback-result', result=value, request_id=identity)
                    emit('state', state=controller.snapshot())
                support_thread = Thread(target=upload_failure, daemon=True)
                support_thread.start()
                continue
            if command == 'download_app_update':
                if app_update_offer is None or (app_update_thread is not None and app_update_thread.is_alive()):
                    emit('app-update-download-result', result=dict(status='unavailable'), request_id=request_id)
                    continue
                app_update_thread = Thread(target=run_app_download, args=(app_update_offer, request_id), daemon=True)
                app_update_thread.start()
                continue
            if command == 'check_app_update':
                if app_update_thread is not None and app_update_thread.is_alive():
                    emit('app-update-result', result=dict(status='checking'), request_id=request_id)
                    continue
                app_update_thread = Thread(target=run_app_update, args=(request_id,), daemon=True)
                app_update_thread.start()
                continue
            if command == 'prepare_and_inspect':
                controller.prepare_and_reserve(request.get('acknowledged'), request.get('prepared'))
                emit('state', state=controller.snapshot(), request_id=request_id)
                thread = Thread(target=run, args=(request_id,), daemon=True)
                thread.start()
                continue
            if command == 'check_updates':
                if controller.busy or (thread is not None and thread.is_alive()) or (guided_thread is not None and guided_thread.is_alive()) or update_or_audio_job_alive():
                    raise ValueError('请等待当前相机操作或更新检查结束。')
                update_thread = Thread(target=run_update, args=(request_id,), daemon=True)
                update_thread.start()
                continue
            if command == 'refresh_audio_slots':
                if controller.camera_disconnect is not None:
                    emit('audio-slots-result', result=dict(status='error', error='请先重新连接并检查相机。'),
                         request_id=request_id, operation_id=controller.operation_id)
                    continue
                if (controller.busy or (thread is not None and thread.is_alive())
                        or (guided_thread is not None and guided_thread.is_alive())
                        or update_or_audio_job_alive()):
                    raise ValueError('请等待当前相机操作或更新检查结束。')
                audio_thread = Thread(target=run_audio_slots, args=(request_id,), daemon=True)
                audio_thread.start()
                continue
            if command == 'list_audio':
                if (controller.busy or (thread is not None and thread.is_alive())
                        or (guided_thread is not None and guided_thread.is_alive())
                        or update_or_audio_job_alive()):
                    raise ValueError('请等待当前相机操作或更新检查结束。')
                run_audio_catalog(request_id)
                continue
            if command == 'preview_audio':
                if (controller.busy or (thread is not None and thread.is_alive())
                        or (guided_thread is not None and guided_thread.is_alive())
                        or update_or_audio_job_alive()):
                    raise ValueError('请等待当前相机操作或更新检查结束。')
                package_id = request.get('package_id')
                sound_id = request.get('sound_id')
                if not isinstance(package_id, str) or not package_id:
                    raise ValueError('音频包 ID 无效。')
                if not isinstance(sound_id, str) or not sound_id:
                    raise ValueError('音频 ID 无效。')
                run_audio_preview(request_id, package_id, sound_id)
                continue
            if command == 'export_audio_package':
                if (controller.busy or (thread is not None and thread.is_alive())
                        or (guided_thread is not None and guided_thread.is_alive())
                        or update_or_audio_job_alive()):
                    raise ValueError('请等待当前相机操作或更新检查结束。')
                required = ('path', 'package_id', 'version', 'title',
                            'description', 'author', 'license')
                if any(not isinstance(request.get(key), str) or not request[key] for key in required):
                    raise ValueError('音频包导出请求无效。')
                run_audio_export(request_id, request)
                continue
            if command == 'plan_audio_import':
                if (controller.busy or (thread is not None and thread.is_alive())
                        or (guided_thread is not None and guided_thread.is_alive())
                        or update_or_audio_job_alive()):
                    raise ValueError('请等待当前相机操作或更新检查结束。')
                source = request.get('source')
                if source not in ('local', 'market'):
                    raise ValueError('音频来源无效。')
                if not valid_slot(request.get('slot')):
                    raise ValueError('音频导入槽位无效。')
                if source == 'local' and (not isinstance(request.get('path'), str)
                                          or not request['path']):
                    raise ValueError('本地音频路径无效。')
                if source == 'market':
                    if (not isinstance(request.get('package_id'), str)
                            or not request['package_id']
                            or not isinstance(request.get('sound_id'), str)
                            or not request['sound_id']):
                        raise ValueError('市场音频选择无效。')
                run_audio_import_plan(request_id, request)
                continue
            if command == 'plan_audio_import_batch':
                if (controller.busy or (thread is not None and thread.is_alive())
                        or (guided_thread is not None and guided_thread.is_alive())
                        or update_or_audio_job_alive()):
                    raise ValueError('请等待当前相机操作或更新检查结束。')
                package_id = request.get('package_id')
                if not isinstance(package_id, str) or not package_id:
                    raise ValueError('音频包 ID 无效。')
                run_audio_import_batch(request_id, package_id)
                continue
            if command == 'confirm_audio_import':
                if (controller.busy or (thread is not None and thread.is_alive())
                        or (guided_thread is not None and guided_thread.is_alive())
                        or update_or_audio_job_alive()):
                    raise ValueError('请等待当前相机操作或更新检查结束。')
                if (not isinstance(request.get('plan_digest'), str)
                        or not request['plan_digest']
                        or type(request.get('confirmed')) is not bool):
                    raise ValueError('音频导入确认请求无效。')
                run_audio_import_confirmation(request_id, request)
                continue
            if command == 'gate_audio_import':
                if (controller.busy or (thread is not None and thread.is_alive())
                        or (guided_thread is not None and guided_thread.is_alive())
                        or update_or_audio_job_alive()):
                    raise ValueError('请等待当前相机操作或更新检查结束。')
                plan_digest = request.get('plan_digest')
                if not isinstance(plan_digest, str) or not plan_digest:
                    raise ValueError('音频导入计划摘要无效。')
                run_audio_import_gate(request_id, plan_digest)
                continue
            if command == 'confirm_audio_import_batch':
                if (controller.busy or (thread is not None and thread.is_alive())
                        or (guided_thread is not None and guided_thread.is_alive())
                        or update_or_audio_job_alive()):
                    raise ValueError('请等待当前相机操作或更新检查结束。')
                if (not isinstance(request.get('batch_digest'), str)
                        or not request['batch_digest']
                        or type(request.get('confirmed')) is not bool):
                    raise ValueError('音频批量导入确认请求无效。')
                run_audio_import_batch_confirmation(request_id, request)
                continue
            if command == 'gate_audio_import_batch':
                if (controller.busy or (thread is not None and thread.is_alive())
                        or (guided_thread is not None and guided_thread.is_alive())
                        or update_or_audio_job_alive()):
                    raise ValueError('请等待当前相机操作或更新检查结束。')
                batch_digest = request.get('batch_digest')
                if not isinstance(batch_digest, str) or not batch_digest:
                    raise ValueError('音频批量导入计划摘要无效。')
                run_audio_import_batch_gate(request_id, batch_digest)
                continue
            if command == 'execute_audio_import':
                if controller.camera_disconnect is not None:
                    emit('audio-import-execute-result', result=dict(status='error', error='请先重新连接并检查相机。'),
                         request_id=request_id, operation_id=controller.operation_id)
                    continue
                if (controller.busy or (thread is not None and thread.is_alive())
                        or (guided_thread is not None and guided_thread.is_alive())
                        or update_or_audio_job_alive()):
                    raise ValueError('请等待当前相机操作或更新检查结束。')
                plan_digest = request.get('plan_digest')
                if not isinstance(plan_digest, str) or not plan_digest:
                    raise ValueError('音频导入计划摘要无效。')
                run_audio_import_execution(request_id, plan_digest)
                continue
            if command == 'guided_diagnostic':
                try:
                    action = request.get('action')
                    if action in ('start', 'restart', 'collect'):
                        require_device_idle()
                    if action == 'start':
                        start_guided(request_id)
                    elif action == 'restart':
                        restart_guided(request_id)
                    elif action == 'collect':
                        collect_guided()
                    elif action == 'cancel':
                        cancel_guided()
                    else:
                        raise ValueError('未知复现操作。')
                except (Exception, KeyboardInterrupt) as exc:
                    emit_guided('error', error=str(exc).strip() or '复现操作未完成。')
                continue
            if command == 'upload_feedback':
                try:
                    upload_feedback(request.get('description', ''), request.get('images', []), request_id=request_id)
                except (Exception, KeyboardInterrupt) as exc:
                    emit('feedback-result', result=dict(status='error',
                        error=str(exc).strip() or '云端上传未完成。'), request_id=request_id)
                continue
            if command == 'diagnostic':
                if type(request.get('camera')) is not bool:
                    raise ValueError('诊断模式无效。')
                try:
                    run_diagnostic(request['camera'], request_id)
                except (Exception, KeyboardInterrupt) as exc:
                    emit('diagnostic-result', result=dict(
                        status='error', camera=request['camera'],
                        error=str(exc).strip() or '诊断导出未完成。'), request_id=request_id)
                continue
            # Auto update checks are advisory only and never block user operations.
            # Manual check_updates is still serialized via the check_updates handler above.
            if command == 'takeover':
                controller.reserve_takeover(request.get('confirmation'), request.get('confirmed'))
                emit('state', state=controller.snapshot(), request_id=request_id)
                thread = Thread(target=run, args=(request_id,), daemon=True)
                thread.start()
                continue
            if command in ('inspect', 'unlock', 'close', 'backup', 'restore', 'update_fl23', 'update_ftp', 'update_exposure', 'recover_custom_sound'):
                if command=='update_fl23':controller.reserve_update(request.get('feature_id', 'fl23'), request.get('reinstall_confirmation'))
                elif command=='update_ftp':controller.reserve_ftp_update()
                elif command=='update_exposure':controller.reserve_exposure_update()
                elif command=='recover_custom_sound':controller.reserve_custom_sound_recovery()
                else:controller.reserve(command, request.get('backup_id') if command == 'restore' else None, reinstall_confirmation=request.get('reinstall_confirmation'))
                emit('state', state=controller.snapshot(), request_id=request_id)
                thread = Thread(target=run, args=(request_id,), daemon=True)
                thread.start()
                continue
            if command == 'environment':
                state = controller.check_environment()
            elif command == 'acknowledge':
                state = controller.acknowledge_notice(request.get('value'))
            elif command == 'prepare':
                state = controller.begin_preparation()
            elif command == 'confirm':
                state = controller.confirm(request.get('id'), request.get('value'))
            elif command == 'confirm_preparation':
                state = controller.confirm_preparation(request.get('value'))
            elif command == 'restart_preparation':
                state = controller.restart_preparation()
            elif command == 'select_feature':
                state = controller.set_feature_selection(request.get('id'), request.get('value'), action=request.get('selection_action'))
            elif command == 'select':
                state = controller.select_features(request.get('mode'), action=request.get('selection_action'))
            elif command == 'acknowledge_check':
                state = controller.acknowledge_check()
            elif command == 'disconnect_camera':
                if ((thread is not None and thread.is_alive()) or guided_job_alive()
                        or update_or_audio_job_alive()):
                    raise ValueError('请等待当前相机操作结束。')
                state = controller.disconnect_camera()
            elif command == 'shutdown':
                if controller.busy:
                    raise ValueError('请等待当前相机操作结束。')
                # Slot reads/audio writes also own the session although they do
                # not reserve controller.busy. Never close it beneath them.
                for worker in (thread, guided_thread, audio_thread, update_thread):
                    if worker is not None:
                        worker.join()
                state = controller.end_session()
                emit('state', state=state, request_id=request_id)
                break
            elif command == 'cancel':
                state = controller.cancel_operation()
            elif command == 'home':
                state = controller.home()
            else:
                raise ValueError('未知真实设备命令。')
            emit('state', state=state, request_id=request_id)
        except ReinstallationStateError as exc:
            emit('error', message=str(exc), code='package-state-recovery-required', request_id=request_id)
        except (ValueError, TypeError, KeyError):
            emit('error', message='当前操作不可用，请先完成前置步骤或等待当前操作结束。', request_id=request_id)
    delivery.close()
    if support_thread is not None:
        support_thread.join(timeout=6)
    controller.cancel.set()
    if guided_cancel is not None:
        guided_cancel.set()
    if thread is not None:
        thread.join()
    if guided_thread is not None:
        guided_thread.join()
    if update_thread is not None:
        update_thread.join()
    if audio_thread is not None:
        audio_thread.join()
    # EOF may mean the GUI crashed while a writer was running. A grace
    # timeout must never release capture or end a daemon transaction early.
    # Cancellation above is observed only at the operation's own safe points.
    try:
        from ..usb.backend import close_capture_session
    except ImportError:
        close_capture_session = lambda: None
    try:
        controller.service.close_session()
    finally:
        close_capture_session()


if __name__ == '__main__':
    main()
