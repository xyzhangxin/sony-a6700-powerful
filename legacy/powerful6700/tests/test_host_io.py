import os
import errno
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest
from unittest.mock import patch

from a6700_unlock import host_io
from a6700_unlock.device_protocol import DeviceBusyError, DeviceError


class HostIoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_platform_paths_keep_existing_macos_locations(self):
        with patch.object(host_io.sys, 'platform', 'darwin'), \
             patch('pathlib.Path.home', return_value=self.root):
            self.assertEqual(host_io.default_state_dir(),
                             self.root / 'Library/Application Support/a6700-unlock')
            self.assertEqual(host_io.host_lock_path(),
                             self.root / 'Library/Application Support/sony-a6700-ftp/.assistant.lock')

    def test_windows_paths_use_local_app_data(self):
        with patch.object(host_io.sys, 'platform', 'win32'), \
             patch.dict(os.environ, {'LOCALAPPDATA': str(self.root)}):
            self.assertEqual(host_io.default_state_dir(), self.root / 'a6700-unlock')
            self.assertEqual(host_io.host_lock_path(), self.root / 'sony-a6700-ftp/.assistant.lock')

    def test_exclusive_create_never_overwrites_an_existing_record(self):
        target = self.root / 'record.json'
        fd = host_io.open_exclusive(target)
        with os.fdopen(fd, 'w') as output:
            output.write('first')
        with self.assertRaises(FileExistsError):
            host_io.open_exclusive(target)
        self.assertEqual(target.read_text(encoding='utf-8'), 'first')

    def test_lock_is_exclusive_and_released_without_unlinking_inode(self):
        path = self.root / 'device.lock'
        first = path.open('a+b')
        self.addCleanup(first.close)
        with host_io.exclusive_lock(first):
            with path.open('a+b') as second:
                with self.assertRaises(DeviceBusyError):
                    with host_io.exclusive_lock(second):
                        pass
        with path.open('a+b') as second:
            with host_io.exclusive_lock(second):
                self.assertTrue(path.exists())

    def test_lock_access_failure_is_actionable_and_keeps_original_error(self):
        from a6700_unlock.host_diagnostics import host_diagnostics, observe_exception
        error = PermissionError(errno.EACCES, 'Permission denied', str(self.root / 'private.lock'))
        with patch.object(Path, 'open', side_effect=error), host_diagnostics() as evidence:
            try:
                host_io.open_lock(self.root / 'private.lock')
            except DeviceError as caught:
                self.assertIn('不要删除锁文件', str(caught))
                self.assertIs(caught.__cause__, error)
                observe_exception(caught)
            else:
                self.fail('Permission failure was ignored')
        self.assertEqual(evidence['exception_chain'][-1]['errno'], errno.EACCES)
        self.assertNotIn(str(self.root), str(evidence))
        self.assertEqual(evidence['exception_chain'][0]['site'], 'host_io.open_lock')

    def test_windows_readonly_lock_retains_cross_process_exclusion_and_old_client_compatibility(self):
        import ctypes
        path = self.root / '.assistant.lock'
        path.write_bytes(b'preserve')
        inode = path.stat().st_ino
        self.assertTrue(ctypes.windll.kernel32.SetFileAttributesW(str(path), 1))
        try:
            # Reproduce the reported filename-bearing errno 13 in the old code.
            with self.assertRaises(PermissionError):
                path.open('a+b')
            child = '''import sys
from a6700_unlock import host_io
from a6700_unlock.device_protocol import DeviceBusyError
try:
 with host_io.open_lock(sys.argv[1]) as h, host_io.exclusive_lock(h): pass
except DeviceBusyError: sys.exit(23)
'''
            env = dict(os.environ, PYTHONPATH=str(Path(host_io.__file__).resolve().parent.parent))
            def attempt():
                return subprocess.run([sys.executable, '-B', '-c', child, str(path)], env=env,
                                      capture_output=True, timeout=10)
            with host_io.open_lock(path) as first, host_io.exclusive_lock(first):
                result = attempt()
                self.assertEqual(result.returncode, 23, result.stderr)
            self.assertEqual(attempt().returncode, 0)
            # An old client's read/write handle and a new read handle share byte 0.
            self.assertTrue(ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x80))
            with path.open('a+b') as old, host_io.exclusive_lock(old):
                self.assertEqual(attempt().returncode, 23)
            self.assertEqual(path.read_bytes(), b'preserve')
            self.assertEqual(path.stat().st_ino, inode)
        finally:
            ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x80)

    def test_open_lock_creates_and_reuses_same_inode(self):
        path = self.root / 'device.lock'
        with host_io.open_lock(path) as handle, host_io.exclusive_lock(handle):
            inode = path.stat().st_ino
        with host_io.open_lock(path) as handle, host_io.exclusive_lock(handle):
            self.assertEqual(path.stat().st_ino, inode)


def load_tests(loader, tests, pattern):
    # Like the takeover suite, select native platform cases at discovery time.
    names = loader.getTestCaseNames(HostIoTests)
    if os.name != 'nt':
        names.remove('test_windows_readonly_lock_retains_cross_process_exclusion_and_old_client_compatibility')
    return unittest.TestSuite(HostIoTests(name) for name in names)


if __name__ == '__main__':
    unittest.main()
