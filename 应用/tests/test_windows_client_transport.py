"""Actual local pipes and a synthetic worker; never starts camera service code."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class SignalListeners:
    def __init__(self): self.listeners = []
    def connect(self, callback): self.listeners.append(callback)
    def emit(self, *args):
        for callback in self.listeners: callback(*args)


class Signal:
    def __init__(self, *args): pass
    def __set_name__(self, owner, name): self.name = name
    def __get__(self, instance, owner):
        if instance is None: return self
        return instance.__dict__.setdefault(self.name, SignalListeners())


class QObject:
    def __init__(self, parent=None): pass


CLIENT = Path(__file__).resolve().parents[1]/'desktop/windows/client.py'
spec = importlib.util.spec_from_file_location('windows_client_transport', CLIENT)
client_module = importlib.util.module_from_spec(spec)
# Transport regressions run in core-only environments too; actual Qt signal
# delivery is covered separately by the Windows desktop smoke suite.
with patch.dict(sys.modules, {'PySide6.QtCore': SimpleNamespace(QObject=QObject, Signal=Signal)}):
    spec.loader.exec_module(client_module)


class WindowsClientTransportTests(unittest.TestCase):
    def test_bad_response_closes_input_drains_output_and_waits_for_actual_exit(self):
        worker = '''
import json, pathlib, sys, time
root = pathlib.Path(sys.argv[1]); kind = sys.argv[2]
out = sys.stdout.buffer
out.write(b'{"type":"ready"}\\n'); out.flush()
bad = {'json':b'not JSON\\n', 'utf8':b'\\xff\\n',
       'oversize':b'x'*2000001+b'\\n', 'shape':b'[]\\n'}[kind]
out.write(bad); out.flush()
sys.stdin.read()
(root/'eof').touch()
# The receiver must drain bytes after corruption, including invalid UTF-8,
# while the already-started operation completes its own durable receipt.
out.write(b'\\xff'*3000000); out.flush()
(root/'drained').touch()
while not (root/'release').exists(): time.sleep(.01)
(root/'receipt').write_text('completed', encoding='utf-8')
sys.exit(7)
'''
        for kind in ('json', 'utf8', 'oversize', 'shape'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as folder:
                root = Path(folder); rows = []; ended = Event(); exit_codes = []
                actual_popen = subprocess.Popen
                def launch(_args, **kwargs):
                    return actual_popen([sys.executable, '-u', '-c', worker, folder, kind], **kwargs)
                client = client_module.ServiceClient()
                client.event.connect(lambda generation, row: rows.append((generation, row)))
                client.exited.connect(lambda generation, code: (exit_codes.append((generation, code)), ended.set()))
                try:
                    with patch.object(client_module.subprocess, 'Popen', side_effect=launch) as start:
                        client.start(False)
                    until = time.monotonic()+3
                    while not (root/'drained').exists() and time.monotonic()<until:
                        time.sleep(.01)
                    self.assertTrue((root/'eof').exists(), 'corrupt stream left stdin open and worker waiting')
                    self.assertTrue((root/'drained').exists(), 'worker output blocked instead of being drained')
                    self.assertTrue(client.alive())
                    self.assertFalse(ended.is_set(), 'UI was released before the original worker finished')
                    with self.assertRaises(RuntimeError): client.send('inspect')
                    self.assertEqual(start.call_count, 1)
                    self.assertEqual(rows[0][1], dict(type='ready'))
                    self.assertEqual([r['type'] for _, r in rows], ['ready', 'error'])
                    (root/'release').touch()
                    self.assertTrue(ended.wait(3), 'worker did not finish after its receipt')
                    self.assertEqual((root/'receipt').read_text(), 'completed')
                    self.assertEqual(exit_codes, [(client.generation, 7)])
                finally:
                    (root/'release').touch()
                    process = client.process
                    if process is not None and process.poll() is None:
                        # Only this disposable synthetic process, never a real service.
                        process.kill()
                        process.wait(timeout=3)
                    ended.wait(1)

    def test_normal_messages_and_exit_keep_generation(self):
        worker = 'import json,sys; request=json.loads(input()); print(json.dumps({"type":"state","request_id":request["request_id"]}),flush=True)'
        actual_popen = subprocess.Popen; rows = []; ended = Event(); exits = []
        client = client_module.ServiceClient()
        client.event.connect(lambda generation, row: rows.append((generation,row)))
        client.exited.connect(lambda generation, code: (exits.append((generation,code)),ended.set()))
        with patch.object(client_module.subprocess, 'Popen', side_effect=lambda _args, **kwargs:
                          actual_popen([sys.executable,'-u','-c',worker], **kwargs)):
            client.start(False)
        try:
            client.send('inspect',request_id='synthetic-request')
            self.assertTrue(ended.wait(3))
            self.assertEqual(rows,[(client.generation,dict(type='state',request_id='synthetic-request'))])
            self.assertEqual(exits,[(client.generation,0)])
        finally:
            if client.alive(): client.process.kill(); client.process.wait(timeout=3)


if __name__ == '__main__': unittest.main()
