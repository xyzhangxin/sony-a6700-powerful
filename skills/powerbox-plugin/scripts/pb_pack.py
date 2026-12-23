"""Generated subset of PowerBox scripts/pb_pack.py."""
from __future__ import annotations
import hashlib
import struct
import zlib
from dataclasses import dataclass, field
from typing import Iterable
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

PB_FORMAT_VER = 1

PB_ABI_VER = 1

PB_KIND_NATIVE_PIC = 2

PB_PKG_FLAG_HOT_STOP = 1 << 0

PB_PKG_FLAG_DEV_SIGNED = 1 << 1

PB_PKG_FLAG_DEFAULT_AUTO = 1 << 2

PB_PKG_FLAG_HAS_FLASH_TX = 1 << 5

PB_BAND_MAIN = 2

PB_TRIG_COLD_BOOT = 1 << 0

PB_TRIG_MANUAL = 1 << 2

PB_CAP_FLASH_TX = 1 << 5

PKG_HEADER_PREFIX = struct.Struct('<8sIIIIQQIIIIII32s8s')  # 104 B

PKG_HEADER = struct.Struct('<8sIIIIQQIIIIII32s8s64s')     # 168 B

MANIFEST_HDR = struct.Struct('<32s48s16s16s32sQQIIII')    # 176 B

PHASE_DESC = struct.Struct('<24sBBHIIIII16s')             # 64 B

DEP_DESC = struct.Struct('<II32s24sQ')                    # 72 B

ADDR_CLAIM = struct.Struct('<QIIQ')                       # 24 B

def _fixed(s: str, n: int) -> bytes:
    b = s.encode('utf-8')
    if len(b) >= n:
        raise ValueError(f'{s!r} exceeds buffer {n - 1}')
    return b + bytes(n - len(b))

@dataclass
class PhaseSpec:
    phase_id: str
    band: int = PB_BAND_MAIN
    triggers: int = PB_TRIG_COLD_BOOT | PB_TRIG_MANUAL
    wait_for_mask: int = 0
    entry_index: int = 0
    max_attempts: int = 1
    backoff_ms: int = 0
    deadline_ms: int = 0
    batch_group: str = ''

@dataclass
class DepSpec:
    from_phase_idx: int
    kind: int
    target_app_id: str
    target_phase_id: str = ''
    min_version_code: int = 0

@dataclass
class ClaimSpec:
    rva_start: int
    rva_len: int
    flags: int = 0
    value_hash_lo: int = 0

def pack_pb(
    *,
    app_id: str,
    display_name: str,
    kind: int,
    version_code: int,
    payload: bytes,
    priv_key: Ed25519PrivateKey,
    key_id: bytes = b'PBMAIN01',
    flags: int = PB_PKG_FLAG_DEFAULT_AUTO,
    phases: Iterable[PhaseSpec] = (),
    deps: Iterable[DepSpec] = (),
    claims: Iterable[ClaimSpec] = (),
    aux: bytes = b'',
    target_model: str = 'ILCE-6700',
    target_fw: str = '2.00',
    requires_base_mask: int = 0,
    capabilities_mask: int = 0,
    flash_tx: bytes = b'',
) -> bytes:
    ph_list = list(phases)
    dp_list = list(deps)
    cl_list = list(claims)
    if flash_tx:
        flags |= PB_PKG_FLAG_HAS_FLASH_TX
        capabilities_mask |= PB_CAP_FLASH_TX

    man_parts = [
        MANIFEST_HDR.pack(
            _fixed(app_id, 32), _fixed(display_name, 48),
            _fixed(target_model, 16), _fixed(target_fw, 16),
            bytes(32), requires_base_mask, capabilities_mask,
            len(ph_list), len(dp_list), len(cl_list), len(flash_tx),
        )
    ]
    for p in ph_list:
        man_parts.append(PHASE_DESC.pack(
            _fixed(p.phase_id, 24), p.band, p.triggers, p.wait_for_mask,
            p.entry_index, p.max_attempts, p.backoff_ms, p.deadline_ms, 0,
            _fixed(p.batch_group, 16),
        ))
    for d in dp_list:
        man_parts.append(DEP_DESC.pack(
            d.from_phase_idx, d.kind, _fixed(d.target_app_id, 32),
            _fixed(d.target_phase_id, 24), d.min_version_code,
        ))
    for c in cl_list:
        man_parts.append(ADDR_CLAIM.pack(c.rva_start, c.rva_len, c.flags, c.value_hash_lo))
    if flash_tx:
        man_parts.append(flash_tx)

    manifest = b''.join(man_parts)
    man_off = PKG_HEADER.size
    pay_off = man_off + len(manifest)
    aux_off = pay_off + len(payload)
    total = aux_off + len(aux)
    content = manifest + payload + aux
    digest = hashlib.sha256(content).digest()

    prefix = PKG_HEADER_PREFIX.pack(
        b'PBPKG01\x00', PB_FORMAT_VER, PB_ABI_VER, kind, flags,
        version_code, total, man_off, len(manifest),
        pay_off, len(payload), aux_off, len(aux),
        digest, key_id.ljust(8, b'\x00')[:8],
    )
    sig = priv_key.sign(prefix)
    return prefix + sig + content
