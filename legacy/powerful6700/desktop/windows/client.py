"""Process transport only: no USB, firmware rules, or automatic operation replay."""
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Lock, Thread
from PySide6.QtCore import QObject, Signal


class ServiceClient(QObject):
    event = Signal(int, object)
    exited = Signal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = None
        self.generation = 0
        self._input_lock = Lock()
        self._accepting_requests = False

    def alive(self):
        return self.process is not None and self.process.poll() is None

    def start(self, physical):
        if self.alive():
            raise RuntimeError('请先正常结束原服务。')
        if getattr(sys, 'frozen', False):
            args = [str(Path(sys.executable).parent/'service/Powerful6700.Service.exe')]
        else:
            args = [sys.executable, '-B', '-u', str(Path(__file__).with_name('service.py'))]
        if physical:
            args.append('--physical')
        self.generation += 1
        generation = self.generation
        environment = os.environ.copy()
        environment.setdefault("A6700_AUDIO_IMPORT_PREVIEW", "1")
        self.process = process = subprocess.Popen(args, stdin=subprocess.PIPE, env=environment,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding='utf-8', errors='strict', bufsize=1,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self._accepting_requests = True

        def close_input():
            # EOF asks the original worker to drain its current transaction.
            # Do not clear UI busy state until that process actually exits.
            with self._input_lock:
                if self.process is process:
                    self._accepting_requests = False
                try:
                    process.stdin.close()
                except (OSError, ValueError):
                    pass

        def receive():
            output = process.stdout.buffer
            try:
                while line := output.readline(2_000_001):
                    if len(line) > 2_000_000:
                        raise ValueError('服务响应过长。')
                    row = json.loads(line.decode('utf-8'))
                    if not isinstance(row, dict):
                        raise ValueError('服务响应格式无效。')
                    self.event.emit(generation, row)
            except (ValueError, UnicodeError, OSError):
                close_input()
                self.event.emit(generation, dict(type='error', message='服务响应损坏，正在等待原操作安全结束；请勿重复操作。'))
                # Ignore further protocol messages, but keep draining bounded
                # byte chunks so progress output cannot block the old worker.
                try:
                    while output.read(65536):
                        pass
                except (OSError, ValueError):
                    pass
            finally:
                close_input()
                process.stdout.close()
                code = process.wait()
                self.exited.emit(generation, code)

        # Drain stderr without displaying raw diagnostics/identifiers in the UI.
        def drain():
            try:
                while process.stderr.buffer.read(65536):
                    pass
            except (OSError, ValueError):
                pass
            finally:
                process.stderr.close()
        Thread(target=receive, daemon=True).start()
        Thread(target=drain, daemon=True).start()

    def send(self, command, **values):
        from a6700_unlock.desktop.protocol import MAX_REQUEST_BYTES
        encoded = json.dumps(dict(command=command, **values), ensure_ascii=False)+'\n'
        if len(encoded.encode('utf-8')) > MAX_REQUEST_BYTES:
            # A local, correlated rejection must not break a healthy worker or
            # leave the UI waiting for an uncorrelated decoder error.
            self.event.emit(self.generation, dict(type='error', request_id=values.get('request_id'),
                message='请求内容过长，请缩短问题描述或减少附件后重试。'))
            return False
        with self._input_lock:
            if not self.alive() or not self._accepting_requests:
                raise RuntimeError('本机服务已停止接收请求，请等待原服务退出后重新启动。')
            try:
                self.process.stdin.write(encoded)
                self.process.stdin.flush()
            except (OSError, ValueError) as exc:
                self._accepting_requests = False
                try:
                    self.process.stdin.close()
                except (OSError, ValueError):
                    pass
                raise RuntimeError('本机服务输入已中断，请等待原服务退出后重新启动。') from exc
