#!/usr/bin/env python3
"""Minimal freestanding ARM64 Linux Unicorn VFS/memory base for PowerBox tests."""
from __future__ import annotations

import io
import struct

from elftools.elf.elffile import ELFFile
from unicorn import (
    UC_ARCH_ARM64,
    UC_HOOK_INTR,
    UC_MODE_ARM,
    UC_PROT_ALL,
    UC_PROT_EXEC,
    UC_PROT_NONE,
    UC_PROT_READ,
    UC_PROT_WRITE,
    Uc,
)
from unicorn import arm64_const as arm

BIAS = 0x7F74665000
CORE_BASE = 0x310000000
CTX_BASE = 0x320000000
REQ_BASE = 0x321000000
MREQ_BASE = 0x322000000
STACK_LO = 0x7FC0000000
STACK_HI = 0x7FC0040000
MMAP_START = 0x340000000
STOP_ADDR = 0x30FFF0000


def load_elf(uc: Uc, elf_bytes: bytes, base: int) -> tuple[int, int]:
    elf = ELFFile(io.BytesIO(elf_bytes))
    loads = [s for s in elf.iter_segments() if s['p_type'] == 'PT_LOAD']
    hi = max((s['p_vaddr'] + s['p_memsz'] + 4095) & ~4095 for s in loads)
    uc.mem_map(base, hi, UC_PROT_ALL)
    uc.mem_write(base, bytes(hi))
    for s in loads:
        uc.mem_write(base + s['p_vaddr'], s.data())
    for sec in elf.iter_sections():
        if sec['sh_type'] == 'SHT_RELA':
            for rel in sec.iter_relocations():
                if rel['r_info_type'] == 1027:  # R_AARCH64_RELATIVE
                    uc.mem_write(base + rel['r_offset'], struct.pack('<Q', base + rel['r_addend']))
    return base + elf.header.e_entry, hi


class PBLinuxSim:
    """Virtual AArch64 Linux VFS + memory + pipe + clock simulator for PowerBox Core."""

    def __init__(self, core_elf: bytes, files: dict[str, bytes] | None = None):
        self.uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        self.mapped: set[int] = set()
        self.page_perms: dict[int, int] = {}
        self.mmap_cursor = MMAP_START
        self.files: dict[str, bytearray] = {k: bytearray(v) for k, v in (files or {}).items()}
        self.fds: dict[int, dict] = {}
        self.fd_next = 10
        self.pipes: dict[int, bytearray] = {}
        self.clock_ns = 10_000_000_000  # 10.0s
        self.sleeps_ms: list[int] = []
        self.core_entry, _ = load_elf(self.uc, core_elf, CORE_BASE)
        self._map(STOP_ADDR, 0x1000)
        self._map(STACK_LO, STACK_HI - STACK_LO)
        self._map(CTX_BASE, 0x2000)
        self._map(REQ_BASE, 0x1000)
        self._map(MREQ_BASE, 0x1000)
        # Simulated appFw RAM regions used by declarative RAM patch tests
        self._map(BIAS + 0x3773000, 0x2000)
        self._map(BIAS + 0x3F06000, 0x3000)
        self._map(BIAS + 0x4BAC000, 0x2000)
        self._map(BIAS + 0x148E8000, 0x2000)
        self.uc.hook_add(UC_HOOK_INTR, self._on_svc)

    def _map(self, addr: int, size: int, prot: int = UC_PROT_ALL):
        lo = addr & ~0xFFF
        hi = (addr + size + 0xFFF) & ~0xFFF
        p = lo
        while p < hi:
            if p not in self.mapped:
                self.uc.mem_map(p, 0x1000, prot)
                self.mapped.add(p)
                self.page_perms[p] = prot
            p += 0x1000

    def _protect(self, addr: int, size: int, prot: int):
        lo = addr & ~0xFFF
        hi = (addr + size + 0xFFF) & ~0xFFF
        self.uc.mem_protect(lo, hi - lo, prot)
        p = lo
        while p < hi:
            self.page_perms[p] = prot
            p += 0x1000

    def read_cstr(self, va: int, max_len: int = 256) -> str:
        raw = bytes(self.uc.mem_read(va, max_len))
        return raw.split(b'\x00', 1)[0].decode('utf-8', errors='replace')

    def _build_dirents(self, directory: str) -> bytes:
        pfx = directory.rstrip('/') + '/'
        names = sorted({
            k[len(pfx):].split('/', 1)[0]
            for k in self.files
            if k.startswith(pfx) and k[len(pfx):]
        })
        out = bytearray()
        for idx, name in enumerate(names, start=1):
            nb = name.encode('utf-8') + b'\x00'
            reclen = (19 + len(nb) + 7) & ~7
            ent = struct.pack('<QqHB', idx, idx, reclen, 8) + nb
            ent += bytes(reclen - len(ent))
            out.extend(ent)
        return bytes(out)

    def _on_svc(self, uc: Uc, intno: int, _data):
        if intno != 2:
            raise RuntimeError(f'Unexpected interrupt {intno} at PC={hex(uc.reg_read(arm.UC_ARM64_REG_PC))}')
        nr = uc.reg_read(arm.UC_ARM64_REG_X8)
        x0 = uc.reg_read(arm.UC_ARM64_REG_X0)
        x1 = uc.reg_read(arm.UC_ARM64_REG_X1)
        x2 = uc.reg_read(arm.UC_ARM64_REG_X2)
        x3 = uc.reg_read(arm.UC_ARM64_REG_X3)
        ret = -38  # ENOSYS

        if nr == 48:  # faccessat
            path = self.read_cstr(x1)
            ret = 0 if path in self.files else -2
        elif nr == 56:  # openat
            path = self.read_cstr(x1)
            flags = x2
            if flags & 0x4000:  # O_DIRECTORY
                fd = self.fd_next
                self.fd_next += 1
                self.fds[fd] = dict(kind='dir', data=self._build_dirents(path), pos=0)
                ret = fd
            elif flags & 0x40:  # O_CREAT / write
                if flags & 0x200 or path not in self.files:
                    self.files[path] = bytearray()
                fd = self.fd_next
                self.fd_next += 1
                self.fds[fd] = dict(kind='file', path=path, pos=0)
                ret = fd
            else:
                if path not in self.files:
                    ret = -2
                else:
                    fd = self.fd_next
                    self.fd_next += 1
                    self.fds[fd] = dict(kind='file', path=path, pos=0)
                    ret = fd
        elif nr == 57:  # close
            self.fds.pop(x0, None)
            self.pipes.pop(x0, None)
            ret = 0
        elif nr == 59:  # pipe2
            rfd, wfd = self.fd_next, self.fd_next + 1
            self.fd_next += 2
            buf = bytearray()
            self.fds[rfd] = dict(kind='pipe_r', buf=buf)
            self.fds[wfd] = dict(kind='pipe_w', buf=buf)
            uc.mem_write(x0, struct.pack('<ii', rfd, wfd))
            ret = 0
        elif nr == 61:  # getdents64
            ent = self.fds.get(x0)
            if not ent or ent['kind'] != 'dir':
                ret = -9
            else:
                rem = ent['data'][ent['pos']:]
                chunk = rem[:x2]
                uc.mem_write(x1, chunk)
                ent['pos'] += len(chunk)
                ret = len(chunk)
        elif nr == 62:  # lseek
            ent = self.fds.get(x0)
            if not ent or ent['kind'] != 'file':
                ret = -9
            else:
                data = self.files[ent['path']]
                if x2 == 0:
                    ent['pos'] = x1
                elif x2 == 1:
                    ent['pos'] += x1
                elif x2 == 2:
                    ent['pos'] = len(data) + x1
                ret = ent['pos']
        elif nr == 63:  # read
            ent = self.fds.get(x0)
            if not ent:
                ret = -9
            elif ent['kind'] == 'pipe_r':
                chunk = bytes(ent['buf'][:x2])
                del ent['buf'][:len(chunk)]
                uc.mem_write(x1, chunk)
                ret = len(chunk)
            elif ent['kind'] == 'file':
                data = self.files[ent['path']]
                chunk = bytes(data[ent['pos']:ent['pos'] + x2])
                ent['pos'] += len(chunk)
                uc.mem_write(x1, chunk)
                ret = len(chunk)
        elif nr == 64:  # write
            ent = self.fds.get(x0)
            if not ent:
                ret = -9
            elif ent['kind'] == 'pipe_w':
                try:
                    chunk = bytes(uc.mem_read(x1, x2))
                    ent['buf'].extend(chunk)
                    ret = len(chunk)
                except Exception:
                    ret = -14
            elif ent['kind'] == 'file':
                chunk = bytes(uc.mem_read(x1, x2))
                data = self.files[ent['path']]
                pos = ent['pos']
                if pos == len(data):
                    data.extend(chunk)
                else:
                    end = pos + len(chunk)
                    if end > len(data):
                        data.extend(bytes(end - len(data)))
                    data[pos:end] = chunk
                ent['pos'] += len(chunk)
                ret = len(chunk)
        elif nr == 67:  # pread64
            ent = self.fds.get(x0)
            if not ent or ent['kind'] != 'file':
                ret = -9
            else:
                data = self.files[ent['path']]
                chunk = bytes(data[x3:x3 + x2])
                uc.mem_write(x1, chunk)
                ret = len(chunk)
        elif nr == 82:  # fsync
            ret = 0
        elif nr == 101:  # nanosleep
            sec, nsec = struct.unpack('<QQ', bytes(uc.mem_read(x0, 16)))
            dt = sec * 1_000_000_000 + nsec
            self.clock_ns += dt
            self.sleeps_ms.append(dt // 1_000_000)
            ret = 0
        elif nr == 113:  # clock_gettime
            self.clock_ns += 1_000_000
            sec, nsec = divmod(self.clock_ns, 1_000_000_000)
            uc.mem_write(x1, struct.pack('<QQ', sec, nsec))
            ret = 0
        elif nr in (172, 178):  # getpid / gettid on the simulated main thread
            ret = 534
        elif nr == 215:  # munmap
            ret = 0
        elif nr == 222:  # mmap
            sz = (x1 + 4095) & ~4095
            addr = self.mmap_cursor
            self.mmap_cursor += sz + 0x1000
            self._map(addr, sz)
            ret = addr
        elif nr == 226:  # mprotect
            if (x0 & 0xFFF) != 0 or x1 == 0 or (x2 & ~7) != 0:
                ret = -22
            else:
                try:
                    self._protect(x0, x1, int(x2))
                    ret = 0
                except Exception:
                    ret = -12
        else:
            raise RuntimeError(f'Unhandled syscall {nr}')

        uc.reg_write(arm.UC_ARM64_REG_X0, ret & 0xFFFFFFFFFFFFFFFF)
