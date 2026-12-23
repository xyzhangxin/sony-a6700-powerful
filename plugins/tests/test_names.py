#!/usr/bin/env python3
"""ARM64 Unicorn tests for standalone + FL23-coexisting com.powerbox.look_names_zh v2.1.0."""
from __future__ import annotations

from copy import deepcopy
import json
import struct
import unittest

from unicorn import UC_HOOK_CODE, arm64_const as arm

import os
from pathlib import Path
from pb_unicorn_base import BIAS, CTX_BASE, PBLinuxSim, REQ_BASE, STACK_HI, STACK_LO, STOP_ADDR

SHORT10 = (0x21c658e, 0x21c6654, 0x21c6434, 0x21c687b, 0x21c689a,
           0x21c6cc9, 0x21c6857, 0x21c6961, 0x21c65f8, 0x21c658a)
FULL10 = (0x21c71eb, 0x21c718e, 0x21c7172, 0x21c71bc, 0x21c70dd,
          0x21c725d, 0x21c7129, 0x21c70fb, 0x21c71a2, 0x21c7273)

ROW_RVA = 0x04bac588
TABLE_RVA = 0x04b697a8
STRIDE = 160
STATE = CTX_BASE + 4096
SERVICE, NAME, OUTPUT, HOOKS = (REQ_BASE + off for off in (0x200, 0x240, 0x300, 0x800))
OWNER = 0x80000000
PROBE, START, STOP, STATUS, RESOURCE = range(1, 6)
READ, CLEANUP = 3, 6


class LookNames210VM:
    ON, OFF = 0x4e5a4801, 0x4e5a4802

    def __init__(self, elf: bytes, *, with_fl23: bool = False, with_stock: bool = True):
        self.sim = PBLinuxSim(elf)
        self.uc = self.sim.uc
        self.token = 0
        self.service = SERVICE if with_fl23 else 0
        self.fl_full = 0
        self.fl_changes = 0
        self.fail_patch = False
        self.fail_sync = False
        self.patch_calls = []

        # Map stock ROW_RVA and TABLE_RVA if requested
        if with_stock:
            self.sim._map(BIAS + ROW_RVA, 0x100)
            self.sim._map(BIAS + TABLE_RVA, 17 * STRIDE)
            row_hdr = bytearray(0x60)
            struct.pack_into('<I', row_hdr, 0x40, 17)
            struct.pack_into('<Q', row_hdr, 0x48, BIAS + TABLE_RVA)
            self.uc.mem_write(BIAS + ROW_RVA, bytes(row_hdr))
            table = bytearray(17 * STRIDE)
            for i in range(10):
                off = i * STRIDE
                struct.pack_into('<II', table, off, 0x06ab + i, SHORT10[i])
                struct.pack_into('<I', table, off + 0x48, i)
            self.uc.mem_write(BIAS + TABLE_RVA, bytes(table))

        # Populate pb_host_api:
        # mem_read_safe=HOOKS+0, patch_apply=HOOKS+4, patch_revert=HOOKS+8,
        # service_register=HOOKS+12, service_query=HOOKS+16
        self.uc.mem_write(
            CTX_BASE,
            struct.pack(
                '<II16Q',
                1, 4, BIAS, 1, 534, 0, STATE, 0, 0,
                HOOKS, HOOKS + 4, HOOKS + 8, 0, 0, HOOKS + 12, HOOKS + 16, 0, 0,
            ),
        )
        self.uc.mem_write(HOOKS, bytes.fromhex('c0035fd6') * 7)
        self.uc.mem_write(SERVICE, struct.pack('<4Q', 1, OWNER, HOOKS + 20, HOOKS + 24))
        self.uc.hook_add(UC_HOOK_CODE, self._host, begin=HOOKS, end=HOOKS + 24)

    def stock_captions(self) -> list[int]:
        return [
            struct.unpack_from('<I', self.uc.mem_read(BIAS + TABLE_RVA + i * STRIDE + 4, 4))[0]
            for i in range(10)
        ]

    def _host(self, uc, pc, size, _):
        x, y, z = (uc.reg_read(arm.UC_ARM64_REG_X0 + i) for i in range(3))
        rc = 0
        if pc == HOOKS:  # mem_read_safe(va, out, bytes)
            try:
                uc.mem_write(y, bytes(uc.mem_read(x, z)))
            except Exception:
                rc = -14
        elif pc in (HOOKS + 4, HOOKS + 8):  # patch_apply / patch_revert
            is_apply = (pc == HOOKS + 4)
            self.patch_calls.append(('apply' if is_apply else 'revert', y))
            if self.fail_patch:
                self.fail_patch = False
                rc = -1
            else:
                recs = []
                for i in range(y):
                    raw = bytes(uc.mem_read(x + i * 48, 48))
                    rva, rlen, rflags = struct.unpack_from('<QII', raw, 0)
                    assert rflags == 2 and rlen == 4, (rflags, rlen)
                    before, after = raw[16:20], raw[32:36]
                    recs.append((rva, before, after))
                already = 0
                for rva, before, after in recs:
                    cur = bytes(uc.mem_read(BIAS + rva, 4))
                    if is_apply:
                        if cur == after:
                            already += 1
                        elif cur != before:
                            rc = -1
                            break
                    else:
                        if cur not in (after, before):
                            rc = -1
                            break
                if rc == 0:
                    if is_apply and already == y:
                        rc = 1  # PB_OK_ALREADY
                    else:
                        for rva, before, after in recs:
                            uc.mem_write(BIAS + rva, after if is_apply else before)
                        if z:
                            uc.mem_write(z, struct.pack('<Q', y))
        elif pc == HOOKS + 12:  # service_register
            key = self.sim.read_cstr(x)
            assert key == 'pb.look_names.zh.v1' and y == 1 and z in (self.ON, self.OFF)
            self.token = z
        elif pc == HOOKS + 16:  # service_query
            key = self.sim.read_cstr(x)
            assert key in ('pb.look_names.zh.v1', 'pb.fl23.names.v1') and y == 1
            rc = self.token if key == 'pb.look_names.zh.v1' else self.service
        elif pc == HOOKS + 20:  # fl23 sync
            assert x == OWNER
            if self.fail_sync:
                self.fail_sync = False
                rc = -1
            else:
                nxt = 12 if self.token == self.ON else 0
                self.fl_changes += abs(nxt - self.fl_full)
                self.fl_full = nxt
        elif pc == HOOKS + 24:  # fl23 read
            assert x == OWNER and STACK_LO <= y < STACK_HI - 24
            uc.mem_write(y, struct.pack('<6I', 19, self.fl_full, 12 - self.fl_full, 1, self.fl_changes, 0))
        uc.reg_write(arm.UC_ARM64_REG_X0, rc & 0xffffffffffffffff)

    def run(self, op: int) -> int:
        if op != RESOURCE:
            self.uc.mem_write(REQ_BASE, bytes(112))
        for i, v in enumerate((CTX_BASE, op, 0, REQ_BASE)):
            self.uc.reg_write(arm.UC_ARM64_REG_X0 + i, v)
        self.uc.reg_write(arm.UC_ARM64_REG_SP, STACK_HI - 32)
        self.uc.reg_write(arm.UC_ARM64_REG_LR, STOP_ADDR)
        self.uc.emu_start(self.sim.core_entry, STOP_ADDR, count=1_000_000)
        assert self.uc.reg_read(arm.UC_ARM64_REG_PC) == STOP_ADDR
        return struct.unpack('<q', struct.pack('<Q', self.uc.reg_read(arm.UC_ARM64_REG_X0)))[0]

    def resource(self, action: int, name: bytes = b'status', cap: int = 512) -> tuple[int, dict | None]:
        self.uc.mem_write(NAME, name + b'\0')
        self.uc.mem_write(OUTPUT, b'\0' * 512)
        self.uc.mem_write(
            REQ_BASE,
            struct.pack('<IIII6Q48x', 1, action, 0, 0, NAME if name else 0, 0, 0, OUTPUT if cap else 0, cap, 0),
        )
        rc = self.run(RESOURCE)
        if rc == 0 and action == READ:
            out_len = struct.unpack_from('<Q', self.uc.mem_read(REQ_BASE, 64), 56)[0]
            return rc, json.loads(bytes(self.uc.mem_read(OUTPUT, out_len)))
        return rc, None


class TestLookNames210(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.elf = (Path(os.environ.get('PBP_BUILD', 'build/all')) / 'com.powerbox.look_names_zh.elf').read_bytes()

    def test_standalone_stock_10_toggle_and_hot_stop(self):
        vm = LookNames210VM(self.elf, with_fl23=False, with_stock=True)
        self.assertEqual(vm.run(PROBE), 0)
        self.assertEqual(vm.run(STOP), -3)
        rc, st0 = vm.resource(READ)
        self.assertEqual((rc, st0['running'], st0['layout'], st0['full'], st0['short'], st0['verified']),
                         (0, 0, 17, 0, 10, 1))
        self.assertEqual(tuple(vm.stock_captions()), SHORT10)

        # Start standalone -> patches all 10 stock captions to Chinese full names!
        self.assertEqual(vm.run(START), 0)
        self.assertEqual(vm.token, vm.ON)
        self.assertEqual(tuple(vm.stock_captions()), FULL10)
        rc, st1 = vm.resource(READ)
        self.assertEqual((rc, st1['running'], st1['enabled'], st1['layout'], st1['full'], st1['short'], st1['verified']),
                         (0, 1, 1, 17, 10, 0, 1))
        # Idempotent second START (e.g., WBI2 wake)
        self.assertEqual(vm.run(START), 0)
        self.assertEqual(vm.resource(CLEANUP, b'', 0)[0], -16)

        # Hot-stop -> reverts all 10 stock captions cleanly back to stock short IDs!
        self.assertEqual(vm.run(STOP), 0)
        self.assertEqual(vm.token, vm.OFF)
        self.assertEqual(tuple(vm.stock_captions()), SHORT10)
        rc, st2 = vm.resource(READ)
        self.assertEqual((rc, st2['running'], st2['layout'], st2['full'], st2['short'], st2['verified'], st2['changes']),
                         (0, 0, 17, 0, 10, 1, 20))
        self.assertEqual(vm.resource(CLEANUP, b'', 0)[0], 0)

    def test_standalone_failure_rollback_and_retry(self):
        vm = LookNames210VM(self.elf, with_fl23=False, with_stock=True)
        vm.fail_patch = True
        self.assertLess(vm.run(START), 0)
        self.assertEqual(tuple(vm.stock_captions()), SHORT10)
        self.assertNotEqual(vm.token, vm.ON)
        rc, st = vm.resource(READ)
        self.assertEqual((rc, st['running'], st['short'], st['rollbacks'], st['verified']), (0, 0, 10, 2, 1))
        # Retry succeeds cleanly after rollback!
        self.assertEqual(vm.run(START), 0)
        self.assertEqual(tuple(vm.stock_captions()), FULL10)

    def test_fl23_coexistence_12_items(self):
        vm = LookNames210VM(self.elf, with_fl23=True, with_stock=True)
        self.assertEqual(vm.run(START), 0)
        self.assertEqual(vm.patch_calls, [])  # Did NOT touch stock table while FL23 owns menu!
        self.assertEqual(tuple(vm.stock_captions()), SHORT10)
        rc, st = vm.resource(READ)
        self.assertEqual((rc, st['layout'], st['full'], st['short'], st['verified']), (0, 19, 12, 0, 1))
        self.assertEqual(vm.run(STOP), 0)
        rc, st2 = vm.resource(READ)
        self.assertEqual((rc, st2['layout'], st2['full'], st2['short'], st2['verified']), (0, 19, 0, 12, 1))

if __name__ == '__main__':
    unittest.main()
