"""Durable delivery of consented, redacted failure reports; never uses USB.

JSON and ZIP are retained together until both are acknowledged. Network
retries reuse feedback.py's saved ID, token and exact JSON body. This queue
does not scan or upload arbitrary files, old raw runs or unconsented reports.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from threading import Event, RLock
import time

from . import feedback
from .host_io import mkdir_private, sync_directory

MAX_REPORTS = 100
MAX_BYTES = 100 * 1024 * 1024
MAX_JSON = 2 * 1024 * 1024
MAX_ZIP = 5 * 1024 * 1024
RETENTION = 30 * 86400


def _atomic(path, raw):
    if path.is_symlink(): raise ValueError('反馈缓存不是普通文件。')
    fd, name = tempfile.mkstemp(prefix='.delivery-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        os.replace(name, path)
        sync_directory(path.parent)
    finally:
        Path(name).unlink(missing_ok=True)


class FailureDelivery:
    def __init__(self, state_dir, send, *, changed=None, clock=time.time):
        self.state = Path(state_dir)
        self.root = self.state/'feedback-outbox'
        self.send, self.changed, self.clock = send, changed, clock
        self.lock = RLock()
        self.wake, self.stop = Event(), Event()
        self.active = set()
        self.last = None

    def _directory(self):
        if self.root.is_symlink(): raise ValueError('反馈缓存目录无效。')
        mkdir_private(self.root, parents=True, exist_ok=True)

    def _load(self, path):
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_JSON:
            raise ValueError('反馈缓存无效。')
        value = json.loads(path.read_text(encoding='utf-8'))
        if (not isinstance(value, dict) or value.get('schema') != 1 or not isinstance(value.get('report'), dict) or
                type(value.get('automatic')) is not bool or
                not isinstance(value.get('created_at'), (int, float)) or
                not isinstance(value.get('attempts'), int) or
                not isinstance(value.get('description'), str) or not isinstance(value.get('email'), str)):
            raise ValueError('反馈缓存格式无效。')
        return value

    def _paths(self):
        if self.root.is_symlink(): raise ValueError('反馈缓存目录无效。')
        return sorted(p for p in self.root.glob('*.json') if re.fullmatch('[a-f0-9]{64}', p.stem))

    def _save(self, path, job):
        raw = json.dumps(job, ensure_ascii=False, separators=(',', ':')).encode()
        if len(raw) > MAX_JSON: raise ValueError('脱敏报告过大，请导出后联系维护者。')
        _atomic(path, raw)

    def submit(self, report, archive, *, automatic, description='', email=''):
        payload = feedback.build_feedback(report, description, email=email)
        key = hashlib.sha256((report['operation_id']+'\n'+payload['description']).encode()).hexdigest()
        with self.lock:
            self._directory()
            path = self.root/(key+'.json')
            if path.exists():
                job = self._load(path)
                # Explicit manual retry can override the scheduled delay.
                if not automatic and key not in self.active:
                    job.update(next_at=self.clock(), automatic=False)
                    self._save(path, job)
            else:
                paths = self._paths()
                size = sum(p.stat().st_size for p in self.root.iterdir() if p.is_file())
                if len(paths) >= MAX_REPORTS or size + len(archive or b'') + MAX_JSON > MAX_BYTES:
                    raise ValueError('待发送日志空间已满，请先导出报告交给维护者。')
                if archive is not None:
                    if not isinstance(archive, bytes) or len(archive) > MAX_ZIP:
                        raise ValueError('脱敏 ZIP 附件过大，请导出报告。')
                    _atomic(path.with_suffix('.zip'), archive)
                job = dict(schema=1, report=report, description=description, email=email,
                           automatic=automatic, created_at=self.clock(), next_at=self.clock(), attempts=0,
                           archive_sha256=hashlib.sha256(archive).hexdigest() if archive is not None else None)
                self._save(path, job)
            self.last = dict(status='pending', message='日志已保存在本机，等待上传。')
        self.wake.set()
        return key

    def snapshot(self):
        with self.lock:
            try:
                count = len(self._paths())
            except OSError:
                count = 0
            except ValueError:
                return dict(status='error', pending_count=0, message='反馈缓存不可用，请手动导出报告。')
            value = dict(self.last or (dict(status='pending', message='检测到本机待发送日志，将按原上传授权补传。')
                                      if count else dict(status='idle', message='暂无待发送日志。')))
            if count and not feedback.auto_failure_enabled(self.state):
                value = dict(status='paused', message='自动上传已关闭，自动报告保留在本机；手动确认的反馈仍会补传。')
            value['pending_count'] = count
            if count: value['message'] += f' 本机待处理：{count}份。'
            return value

    def legacy_state(self, job):
        if job.get('legacy_location') == 'previous_windows_default' and sys.platform == 'win32':
            return Path.home()/'Library/Application Support/a6700-unlock'
        if job.get('legacy_location', 'current') == 'current': return self.state
        raise ValueError('旧版反馈位置无效。')

    def adopt_legacy_pending(self):
        """Only previous upload attempts, with the automatic opt-out respected.
        No camera runs or arbitrary diagnostic archives are searched.
        """
        if not feedback.auto_failure_enabled(self.state): return
        locations = [('current', self.state)]
        if sys.platform == 'win32':
            previous = self.legacy_state(dict(legacy_location='previous_windows_default'))
            if previous != self.state: locations.append(('previous_windows_default', previous))
        for location, state in locations:
            self._adopt_pending(location, state)

    def _adopt_pending(self, location, state):
        for path in sorted((state/'feedback-pending').glob('*.json'))[:MAX_REPORTS]:
            if not re.fullmatch(r'[a-f0-9-]{36}(?:-[a-f0-9]{16})?', path.stem): continue
            try:
                if path.is_symlink() or path.stat().st_size > MAX_JSON: continue
                saved = json.loads(path.read_text(encoding='utf-8'))
                payload = saved['payload']; diagnostic = payload['diagnostic']
                if payload.get('consent_version') != 'feedback-v1': continue
                created = saved.get('created_at')
                from datetime import datetime
                at = datetime.fromisoformat(created).timestamp()
                if not 0 <= self.clock()-at < RETENTION: continue
                with self.lock:
                    self._directory()
                    key = hashlib.sha256(('legacy:'+location+':'+path.stem).encode()).hexdigest()
                    dest = self.root/(key+'.json')
                    # A new durable job already owns this same record.
                    if any(self._load(p).get('report', {}).get('operation_id') == diagnostic['operation_id']
                           for p in self._paths()): continue
                    if not dest.exists() and len(self._paths()) < MAX_REPORTS:
                        self._save(dest, dict(schema=1, report={'operation_id':diagnostic['operation_id']},
                            description='', email='', automatic=True, created_at=at, next_at=self.clock(),
                            attempts=0, archive_sha256=None, legacy_record=path.stem, legacy_location=location))
            except (OSError, ValueError, TypeError, KeyError):
                continue

    def deliver(self, key):
        with self.lock:
            path = self.root/(key+'.json')
            if key in self.active: return dict(status='pending', error='这份日志正在上传，请等待回执。')
            job = self._load(path)
            if job['automatic'] and not feedback.auto_failure_enabled(self.state):
                return dict(status='paused', error='自动上传已关闭，日志保留在本机。')
            self.active.add(key)
        try:
            archive = None
            if job.get('archive_sha256'):
                p = path.with_suffix('.zip')
                if p.is_symlink() or p.stat().st_size > MAX_ZIP: raise ValueError('ZIP 缓存无效。')
                archive = p.read_bytes()
                if hashlib.sha256(archive).hexdigest() != job['archive_sha256']: raise ValueError('ZIP 缓存校验失败。')
            if self.clock()-job['created_at'] >= RETENTION:
                result = dict(status='expired', error='本机待发送日志已超过30天，请重新生成或导出报告。')
            else:
                try:
                    result = self.send(job, archive) or dict(status='paused', error='自动上传已关闭。')
                    if not isinstance(result, dict): raise ValueError('Invalid delivery result')
                except Exception:
                    result = dict(status='unknown', error='日志上传未获确认，报告及附件保留在本机。')
        except (OSError, ValueError, TypeError, KeyError):
            result = dict(status='local_error', error='日志缓存或上传未完成，请导出报告交给维护者。')
        with self.lock:
            self.active.discard(key)
            if result.get('status') == 'received':
                path.unlink()
                path.with_suffix('.zip').unlink(missing_ok=True)
                message = '日志及诊断附件已上传。反馈编号：'+str(result.get('feedback_id') or '')
                if result.get('legacy_summary_only'):
                    message = '旧版反馈摘要已补传。旧版未保存的诊断附件需重新导出补充。反馈编号：'+str(result.get('feedback_id') or '')
                elif not job.get('archive_sha256'):
                    message = '反馈摘要已上传。此次未生成诊断附件，可导出报告补充。反馈编号：'+str(result.get('feedback_id') or '')
            else:
                job['attempts'] += 1
                failure = result.get('artifact') if result.get('status') == 'partial' else result
                if not isinstance(failure, dict): failure = result
                code = failure.get('error_code')
                jitter = int(key[:4], 16) % 60 + 1
                if code == 'daily_budget_exceeded':
                    job['next_at'] = (int(self.clock())//86400+1)*86400+jitter
                elif (result.get('status') in ('expired', 'local_error', 'invalid', 'conflict') or
                      failure.get('http_status') in (400, 401, 403, 404, 409, 410, 413, 415, 422)):
                    job['next_at'] = None
                else:
                    delay = min(21600, 60*2**min(job['attempts']-1, 9))
                    job['next_at'] = self.clock()+max(delay, failure.get('retry_after', 0))+jitter
                job['last_status'] = result.get('status', 'error')
                if code in ('daily_budget_exceeded', 'rate_limited') or result.get('status') == 'rate_limited':
                    job['pause_all_until'] = job['next_at']
                self._save(path, job)
                message = result.get('error') or '上传未完成，日志保留在本机。'
                if job['next_at'] is not None:
                    message += ' 应用运行时会自动补传，关闭应用后下次启动继续。'
            self.last = dict(status=result.get('status', 'error'), message=message,
                             feedback_id=result.get('feedback_id'))
        return result

    def process_one(self):
        with self.lock:
            jobs = []
            for path in self._paths():
                try:
                    job = self._load(path)
                    jobs.append((path, job))
                except (OSError, ValueError, TypeError, KeyError):
                    self.last = dict(status='error', message='部分待发送日志无法读取，请导出报告交给维护者。')
            # A server-wide daily quota or per-client ingress limit applies to
            # the backlog too. Do not hammer it once for every saved report.
            if any((job.get('pause_all_until') or 0) > self.clock() for _, job in jobs): return False
            for path, job in jobs:
                if (path.stem in self.active or job.get('next_at') is None or
                        job['next_at'] > self.clock() or
                        (job['automatic'] and not feedback.auto_failure_enabled(self.state))): continue
                key = path.stem
                break
            else: return False
        self.deliver(key)
        return True

    def run(self):
        try:
            self.adopt_legacy_pending()
        except (OSError, ValueError, TypeError, KeyError):
            self.last = dict(status='error', message='旧版待发送日志读取未完成，请导出报告。')
        while not self.stop.is_set():
            self.wake.clear()
            try:
                processed = self.process_one()
                if processed and self.changed and not self.stop.is_set(): self.changed()
            except (OSError, ValueError, TypeError, KeyError):
                with self.lock:
                    self.last = dict(status='error', message='日志上传未完成，请手动导出报告。')
                if self.changed and not self.stop.is_set(): self.changed()
                processed = False
            if not processed: self.wake.wait(30)

    def close(self):
        self.stop.set(); self.wake.set()
