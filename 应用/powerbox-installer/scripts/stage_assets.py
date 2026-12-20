#!/usr/bin/env python3
"""Stage and cryptographically verify minimal embedded assets for PowerBox Installer.

Zero camera access. Reproduces the PowerBox 1.0.22 built-in carrier (or accepts an
explicit pre-signed carrier via --carrier), compiles the two fixed PowerBox helper ELFs,
collects ONLY the verified read/close/migration profiles & ELFs from release/src/a6700_unlock
(excluding all 30+ MB of Powerful6700 install carriers), verifies every upstream manifest
SHA-256, and emits a deterministic tar.gz bundle for Go `//go:embed`.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [
    str(ROOT / 'scripts'),
    str(ROOT / 'release/src'),
    str(ROOT / 'release/scripts'),
]

import build_fl23
import build_powerbox as bp
import build_powerbox_core_1022 as core22
import powerbox_base_installer as pbi
import rebuild_fl23_runtime as rfl23

from a6700_unlock.catalog import load_catalog
from a6700_unlock.device_profile import load_device_profile
from a6700_unlock import close_state, close_setting, choice_state, custom_sound_native, ftp_migration
from a6700_unlock.custom_sound_capability_package import load_custom_sound_menu_ui_assets
from a6700_unlock.usb import backend as usb_backend

INSTALLER_ROOT = ROOT / 'release/powerbox-installer'
EMBED_DIR = INSTALLER_ROOT / 'internal/assets'
DATA_ROOT = ROOT / 'release/src/a6700_unlock/data'
OUT_REPORT = ROOT / 'output/运行/PowerBox/轻量迁移器/staged-assets.json'


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def collect_verified_legacy_files() -> dict[str, bytes]:
    """Validate every upstream Powerful6700 manifest & ELF hash before staging."""
    files: dict[str, bytes] = {}

    # 1. Core catalog + device profile + overlays + reader/writer ELFs
    catalog = load_catalog()
    profile = load_device_profile(catalog)
    native_payloads = usb_backend.payloads(profile)
    for rel in (
        'a6700-2.00.json',
        'device-profile.json',
        'guard-volatile.json',
        'guard-compatibility.json',
        'native/manifest.json',
        'native/reader.elf',
        'native/writer.elf',
    ):
        files[f'legacy/{rel}'] = (DATA_ROOT / rel).read_bytes()
    assert sha256_hex(files['legacy/native/reader.elf']) == sha256_hex(native_payloads['reader'])
    assert sha256_hex(files['legacy/native/writer.elf']) == sha256_hex(native_payloads['writer'])

    # 2. Close-preparation observers and verified setting resetter
    cs_bin, _ = close_state.observer_assets()
    ch_bin, _ = choice_state.observer_assets()
    st_bin, _ = close_setting.setting_assets()
    for rel in (
        'native/close-state.json',
        'native/close-state.elf',
        'native/choice-state.json',
        'native/choice-state.elf',
        'native/close-setting.json',
        'native/close-setting.elf',
    ):
        files[f'legacy/{rel}'] = (DATA_ROOT / rel).read_bytes()
    assert files['legacy/native/close-state.elf'] == cs_bin
    assert files['legacy/native/choice-state.elf'] == ch_bin
    assert files['legacy/native/close-setting.elf'] == st_bin

    # 3. Custom shutter sound slot reader (backup) & writer (wipe_csnd / clear_pending_autoload)
    csr_bin = custom_sound_native.load_custom_sound_reader()
    csw_bin = custom_sound_native.load_custom_sound_payload()
    for rel in (
        'native/custom-sound-reader.json',
        'native/custom-sound-reader.elf',
        'custom-sound/manifest.json',
        'custom-sound/custom-sound-writer.elf',
    ):
        files[f'legacy/{rel}'] = (DATA_ROOT / rel).read_bytes()
    assert files['legacy/native/custom-sound-reader.elf'] == csr_bin
    assert files['legacy/custom-sound/custom-sound-writer.elf'] == csw_bin

    # 4. Custom shutter sound menu-UI parts (needed to cleanly revert legacy custom_shutter_sound)
    menu_ui = load_custom_sound_menu_ui_assets()
    menu_root = DATA_ROOT / 'custom-sound/capability/menu-ui'
    files['legacy/custom-sound/menu-ui/manifest.json'] = (menu_root / 'manifest.json').read_bytes()
    for part in menu_ui['parts']:
        name = part['name']
        pdir = menu_root / name
        for fname in ('manifest.json', 'reader.elf', 'writer.elf'):
            files[f'legacy/custom-sound/menu-ui/{name}/{fname}'] = (pdir / fname).read_bytes()

    # 5. FL23 / Resident carrier inspection & full removal (ZERO install carriers)
    fl23_manifest = json.loads((DATA_ROOT / 'fl23/manifest.json').read_bytes())
    fl23_files = (
        'fl23/recipe.json',
        'fl23/manifest.json',
        'fl23/legacy-carriers.json',
        'fl23/reader.elf',
        'fl23/writer.elf',
        'fl23/files.elf',
    )
    for rel in fl23_files:
        files[f'legacy/{rel}'] = (DATA_ROOT / rel).read_bytes()
    for name in ('reader', 'writer', 'files'):
        expected = fl23_manifest['payloads'][name]['sha256']
        actual = sha256_hex(files[f'legacy/fl23/{name}.elf'])
        if actual != expected:
            raise RuntimeError(f'FL23 {name}.elf SHA-256 mismatch: {actual} != {expected}')

    # 6. Legacy FTP migration bundle (for old Powerful6700/third-party FTP revisions)
    ftp_bundle = ftp_migration.load_bundle()
    ftp_root = DATA_ROOT / 'ftp-migration'
    ftp_manifest = json.loads((ftp_root / 'manifest.json').read_bytes())
    files['legacy/ftp-migration/manifest.json'] = (ftp_root / 'manifest.json').read_bytes()
    for rel in sorted(ftp_manifest['files']):
        files[f'legacy/ftp-migration/{rel}'] = (ftp_root / rel).read_bytes()
    assert files['legacy/ftp-migration/native/reader.elf'] == ftp_bundle.assets['reader']
    assert files['legacy/ftp-migration/native/writer.elf'] == ftp_bundle.assets['writer']

    return files


EXT2_SUPERBLOCK_RUNTIME_OFFSETS = (
    list(range(12, 20))
    + list(range(44, 54))
    + list(range(58, 60))
    + list(range(64, 68))
    + list(range(232, 236))
)
EXT2_SUPERBLOCK_RUNTIME_SHA256 = 'a4c466b8180ca921b44dba2a7499a079a18b3b116f1d772ddb8d94fd9864bb10'
EXT2_SUPERBLOCK_RAW_SHA256 = '264930c556e6d4308bcc6e7b4dc6156e9e867fd7c02d056950c03b0c625207ad'


def build_powerbox_base_stage0(work: Path) -> tuple[dict, bytes, bytes]:
    """Build dedicated 13-sector Stage-0 PowerBox base reader/writer ELFs.

    Only opens /dev/nflasha15 and /dev/nflasha5 (zero /dev/nflasha8 CP writes or guards),
    normalizes ONLY the 28 verified ext2 runtime superblock bytes at /dev/nflasha15:1024
    (keeping ext2 magic 0xef53 and all 484 structural bytes cryptographically pinned),
    and retains all appFw.so extent, /usr/lib active directory, WBI2 header (0x0),
    WBI2 page-table, and 13 resident unmanaged_sha256 guards.
    """
    src_recipe = json.loads((DATA_ROOT / 'fl23/recipe.json').read_bytes())
    res_entries = []
    for row in src_recipe['entries']:
        scope = row.get('scope') or (row['edits'][0].get('scope') if row.get('edits') else None)
        if scope == 'resident':
            cp = json.loads(json.dumps(row))
            cp['index'] = len(res_entries)
            if cp['device'] not in (0, 1):
                raise RuntimeError(f"Unexpected resident device index: {cp['device']}")
            res_entries.append(cp)
    if len(res_entries) != 13 or not all(r.get('boot_entry') for r in res_entries[-2:]):
        raise RuntimeError(f'Unexpected resident Stage-0 entries: count={len(res_entries)}')

    guards = []
    sb_updated = False
    for g in src_recipe['guards']:
        if g['device'] not in (0, 1):
            # Drop /dev/nflasha8 CP guards: PowerBox base never opens or writes CP.
            continue
        gcp = json.loads(json.dumps(g))
        if gcp['device'] == 0 and gcp['device_offset'] == 1024:
            if gcp['sha256'] != EXT2_SUPERBLOCK_RAW_SHA256:
                raise RuntimeError('Unexpected upstream ext2 superblock SHA-256')
            gcp['ignored_offsets'] = list(EXT2_SUPERBLOCK_RUNTIME_OFFSETS)
            gcp['sha256'] = EXT2_SUPERBLOCK_RUNTIME_SHA256
            sb_updated = True
        guards.append(gcp)
    if not sb_updated:
        raise RuntimeError('Superblock guard (nflasha15:1024) not found in FL23 recipe')

    base_recipe = {
        'schema': 1,
        'feature': 'powerbox_stage0_base',
        'model': src_recipe['model'],
        'firmware': src_recipe['firmware'],
        'devices': ['/dev/nflasha15', '/dev/nflasha5'],
        'entries': res_entries,
        'guards': guards,
    }
    digest = sha256_hex(json.dumps(base_recipe, sort_keys=True, separators=(',', ':')).encode('utf-8'))
    base_recipe['profile_sha256'] = digest

    tx_work = work / 'pb-base-tx'
    tx_work.mkdir(parents=True, exist_ok=True)
    tx_src = (DATA_ROOT / 'fl23/transaction.c').read_text(encoding='utf-8')
    old_devs = 'static const char *const devices[]={"/dev/nflasha15","/dev/nflasha5","/dev/nflasha8"};\n#define DEVICE_COUNT 3u'
    new_devs = 'static const char *const devices[]={"/dev/nflasha15","/dev/nflasha5"};\n#define DEVICE_COUNT 2u'
    if old_devs not in tx_src:
        raise RuntimeError('Unexpected transaction.c device array layout')
    tx_src = tx_src.replace(old_devs, new_devs, 1)
    old_fds = 'long fds[DEVICE_COUNT]={-1,-1,-1};'
    new_fds = 'long fds[DEVICE_COUNT]={-1,-1};'
    if old_fds not in tx_src:
        raise RuntimeError('Unexpected transaction.c fds initializer')
    tx_src = tx_src.replace(old_fds, new_fds, 1)

    (tx_work / 'transaction.c').write_text(tx_src, encoding='utf-8')
    (tx_work / 'sha256.h').write_bytes((DATA_ROOT / 'fl23/sha256.h').read_bytes())
    (tx_work / 'profile.h').write_bytes(build_fl23.header(base_recipe))

    out_dir = work / 'pb-base-out'
    out_dir.mkdir(parents=True, exist_ok=True)
    build_fl23.compile(tx_work / 'transaction.c', out_dir, tx_work, 'pb_base_reader', defines=('-DBUILD_WRITER=0',))
    build_fl23.compile(tx_work / 'transaction.c', out_dir, tx_work, 'pb_base_writer', defines=('-DBUILD_WRITER=1',))
    return base_recipe, (out_dir / 'pb_base_reader.elf').read_bytes(), (out_dir / 'pb_base_writer.elf').read_bytes()


def build_powerbox_assets(carrier_override: Path | None, channel: str) -> tuple[dict[str, bytes], dict]:
    """Build or verify PowerBox carrier + helper ELFs + dedicated 13-sector Stage-0 ELFs."""
    with tempfile.TemporaryDirectory(prefix='pb-installer-stage-') as tmp:
        work = Path(tmp)
        clang, linker = rfl23.tools()
        setting_elf = pbi.compile_setting_carrier_tool(work)
        observer_elf = pbi.compile_powerbox_observer(work)
        cold_reboot_elf = pbi.compile_cold_reboot_helper(work)
        base_recipe, base_reader_elf, base_writer_elf = build_powerbox_base_stage0(work)

        if carrier_override is not None:
            carrier = carrier_override.read_bytes()
            carrier_info = pbi.verify_fl23a1r2_carrier(carrier)
            version = 'custom'
            version_code = 0
            core_a1_sha = ''
        else:
            _, core_a1, _ = core22.build()
            _, carrier = bp.build_builtin_carrier(work, clang, linker, core_a1)
            carrier_info = pbi.verify_fl23a1r2_carrier(carrier)
            version = core22.VERSION
            version_code = core22.CODE
            core_a1_sha = sha256_hex(core_a1)

    base_recipe_bytes = (json.dumps(base_recipe, indent=2, sort_keys=True, ensure_ascii=False) + '\n').encode('utf-8')
    pb_meta = {
        'schema': 'powerbox.installer-carrier/v1',
        'target_model': 'ILCE-6700',
        'target_firmware': '2.00',
        'core_version': version,
        'core_version_code': version_code,
        'channel': channel,
        'core_a1_sha256': core_a1_sha,
        'carrier_format': carrier_info['format'],
        'carrier_bytes': carrier_info['carrier_bytes'],
        'carrier_sha256': carrier_info['carrier_sha256'],
        'stage_bytes': carrier_info['stage_bytes'],
        'stage_sha256': carrier_info['stage_sha256'],
        'setting_tool_bytes': len(setting_elf),
        'setting_tool_sha256': sha256_hex(setting_elf),
        'observer_elf_bytes': len(observer_elf),
        'observer_elf_sha256': sha256_hex(observer_elf),
        'cold_reboot_elf_bytes': len(cold_reboot_elf),
        'cold_reboot_elf_sha256': sha256_hex(cold_reboot_elf),
        'base_profile_sha256': base_recipe['profile_sha256'],
        'base_recipe_bytes': len(base_recipe_bytes),
        'base_recipe_sha256': sha256_hex(base_recipe_bytes),
        'base_reader_bytes': len(base_reader_elf),
        'base_reader_sha256': sha256_hex(base_reader_elf),
        'base_writer_bytes': len(base_writer_elf),
        'base_writer_sha256': sha256_hex(base_writer_elf),
    }

    pb_files = {
        'powerbox/pb_carrier.bin': carrier,
        'powerbox/pb_setting_tool.elf': setting_elf,
        'powerbox/pb_observer.elf': observer_elf,
        'powerbox/pb_cold_reboot.elf': cold_reboot_elf,
        'powerbox/base-recipe.json': base_recipe_bytes,
        'powerbox/pb_base_reader.elf': base_reader_elf,
        'powerbox/pb_base_writer.elf': base_writer_elf,
        'powerbox/manifest.json': (json.dumps(pb_meta, indent=2, sort_keys=True, ensure_ascii=False) + '\n').encode('utf-8'),
    }
    return pb_files, pb_meta


def pack_deterministic_targz(files: dict[str, bytes]) -> bytes:
    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode='w', format=tarfile.USTAR_FORMAT) as tf:
        for name in sorted(files):
            raw = files[name]
            info = tarfile.TarInfo(name=name)
            info.size = len(raw)
            info.mtime = 0
            info.mode = 0o644
            info.uid = 0
            info.gid = 0
            info.uname = ''
            info.gname = ''
            tf.addfile(info, io.BytesIO(raw))
    gz_buf = io.BytesIO()
    with gzip.GzipFile(filename='', mode='wb', fileobj=gz_buf, compresslevel=9, mtime=0) as gz:
        gz.write(tar_buf.getvalue())
    return gz_buf.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--carrier', type=Path, default=None, help='Optional pre-signed pb_carrier.bin override')
    ap.add_argument('--channel', default='compatibility', help='Trust channel label (compatibility or production)')
    args = ap.parse_args()

    legacy_files = collect_verified_legacy_files()
    pb_files, pb_meta = build_powerbox_assets(args.carrier, args.channel)

    all_files = {**legacy_files, **pb_files}
    manifest = {
        'schema': 'powerbox.installer-bundle/v1',
        'powerbox': pb_meta,
        'file_count': len(all_files),
        'raw_total_bytes': sum(len(v) for v in all_files.values()),
        'files': {
            name: {'bytes': len(raw), 'sha256': sha256_hex(raw)}
            for name, raw in sorted(all_files.items())
        },
    }
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + '\n').encode('utf-8')
    all_files['bundle-manifest.json'] = manifest_bytes

    bundle_gz = pack_deterministic_targz(all_files)
    bundle_sha = sha256_hex(bundle_gz)

    EMBED_DIR.mkdir(parents=True, exist_ok=True)
    (EMBED_DIR / 'bundle.tar.gz').write_bytes(bundle_gz)
    (EMBED_DIR / 'bundle_sha256.txt').write_text(bundle_sha + '\n', encoding='utf-8')

    report = {
        'schema': 'powerbox.installer-staging-report/v1',
        'camera_access': False,
        'hardware_verified': False,
        'bundle_path': str((EMBED_DIR / 'bundle.tar.gz').relative_to(ROOT)),
        'bundle_bytes': len(bundle_gz),
        'bundle_sha256': bundle_sha,
        'raw_total_bytes': manifest['raw_total_bytes'],
        'file_count': manifest['file_count'],
        'powerbox': pb_meta,
    }
    OUT_REPORT.parent.mkdir(parents=True, exist_ok=True)
    OUT_REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
