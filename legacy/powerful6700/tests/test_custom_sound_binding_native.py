"""Run the shipped observer against fixed synthetic ready-host reads, no USB."""
import io
from pathlib import Path
import re
import struct
import unittest
from types import SimpleNamespace

import test_native as native
import test_custom_sound_binding as binding_tests
from a6700_unlock.custom_sound_binding import assets, parse, AUTOLOAD_MAGIC, _matched_host_profile

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(native.AVAILABLE, 'native emulator unavailable')
class NativeBindingTests(unittest.TestCase):
    def machine(self, manifest, binary, receipt, profile):
        from unicorn.arm64_const import UC_ARM64_REG_X30, UC_ARM64_REG_SP, UC_ARM64_REG_X0
        from elftools.elf.elffile import ELFFile
        fixture_key = {0: '3076', 1: '3077', 2: '4', 3: '5'}[profile]
        _, nonce, raw = binding_tests.BindingTests().fixture(
            fixture_key if profile >= 2 else '4',
            legacy_key=fixture_key if profile < 2 else None,
        )
        raw = bytearray(raw)
        raw[556 + 1120:556 + 1632] = bytes.fromhex(receipt)
        struct.pack_into('<Qq', raw, 556 + 264, 6, 0)
        detail = [0] * 32
        detail[0], detail[19], detail[29] = 6, (1 << 50) - 1, 2
        struct.pack_into('<QQq32Q', raw, 556 + 1664, AUTOLOAD_MAGIC, 1, 0, *detail)
        raw[44 + 4608:44 + 4608 + 32] = bytes(32)
        host = _matched_host_profile(manifest, receipt)
        regions = []
        base, bias, page = 0x52000000, 0x19000000, 0x50000000
        struct.pack_into('<Q', raw, 556 + 360, base + 4096)
        regions.append((page, bytes(raw[556:4652])))
        for i, field in enumerate(host['fields']):
            at = 44 + manifest['scalar_offset'] + i * 8
            regions.append((base + field['a1_offset'], bytes(raw[at:at + field['bytes']])))
        at = 44 + manifest['spans_offset']
        for span in host['spans']:
            n = len(bytes.fromhex(span['after_hex']))
            regions.append((bias + span['rva'], bytes(raw[at:at + n])))
            at += n
        at = 44 + manifest['entries_offset']
        for _, off, encoded in manifest['entries']:
            n = len(bytes.fromhex(encoded))
            regions.append((bias + off, bytes(raw[at:at + n])))
            at += n
        header = (ROOT / 'src/a6700_unlock/native/custom-sound-binding/host-probe-profile.h').read_text()
        line = next(x for x in header.splitlines() if 'code_guards_v' + str(profile) + '[]=' in x)
        guards = re.findall(r'\{(\d+),\{([0-9,]+)\}\}', line)
        self.assertEqual(len(guards), 2)
        for off, values in guards:
            regions.append((base + int(off), bytes(map(int, values.split(',')))))

        class Machine(native.Machine):
            def syscall(self, uc, intno, data):
                from unicorn.arm64_const import UC_ARM64_REG_X8, UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3
                n = uc.reg_read(UC_ARM64_REG_X8)
                a, b, c, d = [uc.reg_read(r) for r in (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3)]
                self.calls.append(n)
                if n == 56:
                    assert self.cstring(b) == '/proc/self/mem'
                    self.ret(7)
                elif n == 57:
                    assert a == 7
                    self.ret(0)
                elif n == 67:
                    assert a == 7
                    matches = [v[d - at:d - at + c] for at, v in regions if at <= d and d + c <= at + len(v)]
                    assert matches and all(v == matches[0] for v in matches), ('unscoped native read', hex(d), c)
                    uc.mem_write(b, matches[0]); self.ret(c)
                else:
                    raise AssertionError(('unexpected native mutation/syscall', n))
        vm = Machine(SimpleNamespace(entries=[]), binary, b'', [])
        elf = ELFFile(io.BytesIO(binary))
        symbols = {s.name:s['st_value'] for s in elf.get_section_by_name('.symtab').iter_symbols()}
        vm.uc.mem_write(vm.base + symbols['result'], bytes(raw))
        vm.uc.mem_write(vm.base + symbols['words'], bytes(raw[44:300]))
        vm.uc.reg_write(UC_ARM64_REG_X30, vm.stop)
        vm.uc.reg_write(UC_ARM64_REG_SP, 0x30ffff0)
        vm.uc.emu_start(vm.base + symbols['host_probe'], vm.stop, count=3000000)
        status = vm.uc.reg_read(UC_ARM64_REG_X0)
        result = bytearray(vm.uc.mem_read(vm.base + symbols['result'], len(raw)))
        struct.pack_into('<I', result, 24, status)
        return status, bytes(result), nonce, vm.calls

    def test_all_current_and_legacy_receipts_use_the_same_layout_as_host_parser(self):
        manifest, binary = assets()
        header = (ROOT / 'src/a6700_unlock/native/custom-sound-binding/host-probe-profile.h').read_text()
        line = next(x for x in header.splitlines() if 'host_receipts[' in x)
        table = {bytes(map(int, a.split(','))).hex():int(p) for a,p in re.findall(r'\{\{([0-9,]+)\},([0-3])\}', line)}
        legacy_nonpin = (manifest.get('legacy_hosts') or {}).get('nonpin_350ms')
        legacy_pin = (manifest.get('legacy_hosts') or {}).get('pin_350ms')
        for group in ('receipts', 'legacy_receipts'):
            for key, receipt in manifest[group].items():
                with self.subTest(group=group, key=key):
                    host = _matched_host_profile(manifest, receipt)
                    if host is legacy_nonpin:
                        profile = 0
                    elif host is legacy_pin:
                        profile = 1
                    elif host is manifest:
                        profile = 2
                    else:
                        self.assertIs(host, manifest.get('pin_host'))
                        profile = 3
                    self.assertEqual(table[receipt], profile)
                    status, result, nonce, calls = self.machine(manifest, binary, receipt, profile)
                    self.assertEqual(status, 0)
                    binding = parse(result, nonce, manifest, 'c' * 64, 'a' * 64)
                    self.assertEqual(binding.package_sha256, host['host_sha256'])
                    self.assertEqual(calls.count(56), 1)
                    self.assertEqual(calls.count(57), 1)
                    self.assertTrue(set(calls) <= {56,57,67})
