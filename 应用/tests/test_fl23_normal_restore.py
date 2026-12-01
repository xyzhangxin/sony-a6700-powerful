"""Execute the shipped normal-restore policy; no camera or firmware required."""
from unittest.mock import patch
import unittest

import test_fl23_state as state


class NormalRestoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = state.ROOT / 'src/a6700_unlock/data/fl23/variants/7/runtime/main'
        sources = tuple(source / name for name in (
            'main-slot-storage.c', 'main-slot-ram-save.c', 'main-slot-file-state.c'))
        with patch.object(state, 'SOURCES', sources):
            cls.binary = state.compile_state()

    def machine(self, fs=None):
        m = state.StateMachine(self.binary, fs or {})
        m.uc.mem_map(state.EXTENSION, 4096)
        for entry in ('fl23_main_initialize', 'fl23_main_bind', 'fl23_state_bind_extension'):
            self.assertEqual(m.call(entry, [state.EXTENSION]), 0)
        return m

    def check(self, m, before, after, mr, expected):
        calls = list(m.calls)
        files = {k: bytes(v) for k, v in m.fs.items()}
        self.assertEqual(m.call('fl23_state_keep_normal', [before, after, mr]), expected)
        self.assertEqual(m.calls, calls)
        self.assertEqual({k: bytes(v) for k, v in m.fs.items()}, files)

    def test_only_committed_normal_fl23_is_preserved(self):
        m = self.machine()
        self.check(m, 18, 0, 0, 0)
        for selected in (17, 18):
            self.assertEqual(m.call('fl23_state_save_selected', [selected]), 0)
            for before, after, mr in (
                (selected, 0, 0), (0, 0, 0), (4, 0, 0), (16, 0, 0),
                (35-selected, 0, 0), (selected, 4, 0), (selected, 17, 0),
                (selected, 0, 1), (selected, 0, 2)):
                with self.subTest(selected=selected, before=before, after=after, mr=mr):
                    expected = selected if (before, after, mr) == (selected, 0, 0) else after
                    self.check(m, before, after, mr, expected)

    def test_cold_load_manual_st_and_rebind(self):
        for selected in (17, 18):
            m = self.machine()
            self.assertEqual(m.call('fl23_state_save_selected', [selected]), 0)
            cold = self.machine(m.fs)
            self.assertEqual(cold.call('fl23_state_load', [state.EXTENSION, state.EXTENSION+2048]), 0)
            cold.call('fl23_state_set_selector', [selected])
            self.check(cold, selected, 0, 0, selected)
            cold.call('fl23_state_set_selector', [0])
            self.check(cold, selected, 0, 0, 0)
            self.assertEqual(cold.call('fl23_state_save_selected', [0]), 0)
            self.check(cold, selected, 0, 0, 0)
            cold.call('fl23_state_bind_extension', [state.EXTENSION])
            self.check(cold, selected, 0, 0, 0)

    def test_failed_save_and_load_invalidate_snapshot(self):
        m = self.machine()
        self.assertEqual(m.call('fl23_state_save_selected', [18]), 0)
        m.fail = 'fsync'
        self.assertLess(m.call('fl23_state_save_selected', [17]), 0)
        self.check(m, 17, 0, 0, 0)
        m = self.machine()
        self.assertEqual(m.call('fl23_state_save_selected', [18]), 0)
        m.fs.clear()
        self.assertEqual(m.call('fl23_state_load', [state.EXTENSION, state.EXTENSION+2048]), -2)
        self.check(m, 18, 0, 0, 0)
