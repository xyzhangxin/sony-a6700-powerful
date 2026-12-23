#!/usr/bin/env python3
"""Stage and cryptographically verify minimal embedded assets for PowerBox Installer.

Zero camera access. Reproduces the PowerBox 1.1.2 built-in carrier (or accepts an
explicit pre-signed carrier via --carrier), compiles the two fixed PowerBox helper ELFs,
collects ONLY the verified read/close/migration profiles & ELFs from release/src/a6700_unlock
(excluding all 30+ MB of Powerful6700 install carriers), verifies every upstream manifest
SHA-256, and emits a deterministic tar.gz bundle for Go `//go:embed`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import struct
import zlib
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [
    str(ROOT / 'scripts'),
    str(ROOT / 'release/src'),
    str(ROOT / 'release/scripts'),
]

import build_fl23
import build_powerbox as bp
import build_powerbox_core_112 as core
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
from build_packages import OUT_DIR
from sign_components import pack_deterministic_targz, read_rules
OUT_REPORT = OUT_DIR / 'staged-assets.json'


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


def build_slot_helper(work: Path, carrier: bytes) -> bytes:
    """Compile fixed, verified slot pairs. No runtime-supplied paths or hashes."""
    clang, linker = rfl23.tools()
    slots = json.loads(read_rules(Path(__file__).with_name('compatibility.json')))['slots']
    if not 1 <= len(slots) <= 64:
        raise ValueError('Invalid slot table size')
    def array(value):
        return '{' + ','.join(map(str, value)) + '}'
    constants = f'static const u64 target_size = {len(carrier)};\n'
    constants += 'static const u8 target_digest[] = ' + array(hashlib.sha256(carrier).digest()) + ';\n'
    constants += 'struct Slot {u64 code, bytes; u8 state[32], runtime[32];};\n'
    constants += 'static const struct Slot slots_approved[] = {\n'
    last = 0
    for row in slots:
        size, code = row['bytes'], row['code']
        runtime = bytes.fromhex(row['sha256'])
        if (type(size) is not int or type(code) is not int or len(runtime) != 32
                or not 0 < size <= 0x200000 or not max(last,9999) < code < core.CODE):
            raise ValueError('Invalid confirmed slot metadata')
        last = code
        state = struct.pack('<8sIIIIQIIQQ32s32s', b'PBCST01', 1, 0, 0, 1, code,
                            size, 0, 0, 0, runtime, bytes(32))
        state += struct.pack('<II', zlib.crc32(state), 0)
        constants += '{%d,%d,%s,%s},\n' % (code, size, array(hashlib.sha256(state).digest()), array(runtime))
    constants += '};\n'
    path = work/'file-tool.c'
    src = path.read_text()
    anchor = '__attribute__((constructor)) static void run(void)'
    branch = '    } else if (op == 6) {'
    if src.count(anchor)!=1 or src.count(branch)!=1:
        raise RuntimeError('Review fixed setting helper ABI')
    src = src.replace(anchor, constants + Path(__file__).with_name('repair_slot.h').read_text()+anchor)
    path.write_text(src.replace(branch, """    } else if (op == 8 || op == 9) {
        out[3] = op;
        out[1] = (len || rlen != 32 || (op == 8 && off) || (op == 9 && !off)) ? (u64)-22 : (u64)confirmed_slot(off, out);
""" + branch))
    subprocess.run([clang,'-target','aarch64-unknown-elf','-fPIC','-O2','-Wall','-Werror',
                    '-ffreestanding','-fno-builtin','-fno-stack-protector','-mgeneral-regs-only',
                    '-c',str(path),'-o',str(work/'file-tool.o')], check=True)
    subprocess.run([linker,'-shared','-Bsymbolic','-z','noexecstack','-z','defs','--build-id=none',
                    '-o',str(work/'file-tool.elf'),str(work/'file-tool.o')], check=True)
    return (work/'file-tool.elf').read_bytes()


def build_powerbox_assets(carrier_override: Path | None, channel: str) -> tuple[dict[str, bytes], dict]:
    """Build or verify PowerBox carrier + helper ELFs + dedicated 13-sector Stage-0 ELFs."""
    with tempfile.TemporaryDirectory(prefix='pb-installer-stage-') as tmp:
        work = Path(tmp)
        clang, linker = rfl23.tools()
        setting_elf = pbi.compile_setting_carrier_tool(work)
        # Keep scripts/powerbox_base_installer.py untouched so its L1 proof pin remains exact;
        # derive pb_observer.elf with one additional read-only read of /setting/pb/pending.log (128B)
        # into unused out_buf[512..640).
        pbi.compile_powerbox_observer(work)
        obs_c = work / 'pb_obs.c'
        obs_src = obs_c.read_text(encoding='utf-8')
        obs_anchor = '    long bl = read_all("/setting/pb/boot.log", out_buf + 320, 192);\n    hdr[7] = bl > 0 ? (u64)bl : 0;\n'
        if obs_src.count(obs_anchor) != 1:
            raise RuntimeError('Unexpected pb_observer.elf boot.log anchor')
        obs_src = obs_src.replace(
            obs_anchor,
            obs_anchor + '    (void)read_all("/setting/pb/pending.log", out_buf + 512, 128);\n',
            1,
        )
        obs_c.write_text(obs_src, encoding='utf-8')
        import subprocess
        subprocess.run([
            clang, '-target', 'aarch64-unknown-elf', '-fPIC', '-O2', '-Wall', '-Werror',
            '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-mgeneral-regs-only',
            '-c', str(obs_c), '-o', str(work / 'pb_obs.o'),
        ], check=True)
        subprocess.run([
            linker, '-shared', '-Bsymbolic', '-z', 'noexecstack', '-z', 'defs',
            '--build-id=none', '-o', str(work / 'pb_obs.elf'), str(work / 'pb_obs.o'),
        ], check=True)
        observer_elf = (work / 'pb_obs.elf').read_bytes()
        l1_elf, l1_build = pbi.compile_powerbox_l1_tool(work)
        l1_proof_raw = pbi.L1_PROOF_PATH.read_bytes()
        l1_proof_doc = json.loads(l1_proof_raw)
        if (l1_proof_doc.get('schema') != 'powerbox.l1-fixed.offline/v1'
                or l1_proof_doc.get('passed') is not True
                or l1_proof_doc.get('native_elf_sha256') != sha256_hex(l1_elf)
                or l1_proof_doc.get('native_source_sha256') != l1_build['native_source_sha256']):
            raise RuntimeError('Compiled pb_l1_tool.elf does not match pinned offline L1 proof')
        l1_proof = {'sha256': sha256_hex(l1_proof_raw)}
        cold_reboot_elf = pbi.compile_cold_reboot_helper(work)
        base_recipe, base_reader_elf, base_writer_elf = build_powerbox_base_stage0(work)

        if carrier_override is not None:
            carrier = carrier_override.read_bytes()
            carrier_info = pbi.verify_fl23a1r2_carrier(carrier)
            version = 'custom'
            version_code = 0
            core_a1_sha = ''
        else:
            _, core_a1, package = core.build()
            # Match the independently tested wireless upgrade package exactly.
            if sha256_hex(package) != 'f15bd176d20eccf38afe3872772c39e7bedbff4a0af8a73d4292a2b0f1211e9f':
                raise RuntimeError('Rebuilt PBC differs from the tested 1.1.2 candidate')
            _, carrier = bp.build_builtin_carrier(work, clang, linker, core_a1)
            carrier_info = pbi.verify_fl23a1r2_carrier(carrier)
            version = core.VERSION
            version_code = core.CODE
            core_a1_sha = sha256_hex(core_a1)
            setting_elf = build_slot_helper(work, carrier)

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
        'l1_tool_elf_bytes': len(l1_elf),
        'l1_tool_elf_sha256': sha256_hex(l1_elf),
        'l1_proof_sha256': l1_proof['sha256'],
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
        'powerbox/pb_l1_tool.elf': l1_elf,
        'powerbox/pb_cold_reboot.elf': cold_reboot_elf,
        'powerbox/base-recipe.json': base_recipe_bytes,
        'powerbox/pb_base_reader.elf': base_reader_elf,
        'powerbox/pb_base_writer.elf': base_writer_elf,
        'powerbox/manifest.json': (json.dumps(pb_meta, indent=2, sort_keys=True, ensure_ascii=False) + '\n').encode('utf-8'),
    }
    return pb_files, pb_meta


def verify_release_variant(files, doc):
    """Read-only variants of the existing managed fields, never writer patches."""
    recipe = files['legacy/fl23/recipe.json']
    rows = json.loads(recipe)['entries']
    base = OUT_DIR.parent
    evidence = json.loads((base/'Issue44卸载残留排查/fields-107.json').read_bytes())
    candidates = []
    for filename, ref in evidence['packages'].items():
        folder = base/('插件卸载回读-20261221' if ('1.6.10-' in filename or '3.3.3-' in filename)
                       else '核心1023上线-20261221/market/public/artifacts')
        raw = (folder/filename).read_bytes()
        assert sha256_hex(raw) == ref['sha256']
        values = {}
        for (lo,hi,anchor), digest in zip([(13,16,13),(22,30,24),(31,34,31)],ref['group_sha256'],strict=True):
            def group(i,key):
                return b''.join(bytes.fromhex(e[key]) for e in rows[i]['edits'])
            marker = group(anchor,'disabled') + (group(anchor,'enabled') if anchor != 31 else b'')
            assert raw.count(marker)==1
            pos = raw.index(marker)-2*sum(len(group(i,'disabled')) for i in range(lo,anchor))
            start = pos
            for i in range(lo,hi+1):
                src = group(i,'disabled')
                assert raw[pos:pos+len(src)] == src and rows[i]['scope']=='cp_fl23'
                observed = raw[pos+len(src):pos+2*len(src)]
                if observed != group(i,'enabled'):
                    values[str(i)] = observed.hex()
                pos += 2*len(src)
            assert sha256_hex(raw[start:pos]) == digest
        assert list(values)==['15','22','23','27','31','32','33','34']
        candidates.append(values)
    assert len(candidates)==4 and all(v==candidates[0] for v in candidates)
    assert any(v['fields']==candidates[0] for v in doc['variants'])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--carrier', type=Path, default=None, help='Optional pre-signed pb_carrier.bin override')
    ap.add_argument('--channel', default='compatibility', help='Trust channel label (compatibility or production)')
    ap.add_argument('--bind-setting-tool', action='store_true', help='Record the newly compiled setting tool digest in the source rules')
    args = ap.parse_args()

    legacy_files = collect_verified_legacy_files()
    pb_files, pb_meta = build_powerbox_assets(args.carrier, args.channel)

    all_files = {**legacy_files, **pb_files}
    policy = Path(__file__).with_name('compatibility.json')
    doc = json.loads(read_rules(policy))
    verify_release_variant(legacy_files, doc)
    if args.bind_setting_tool and args.carrier is None:
        doc['setting_tool'] = pb_meta['setting_tool_sha256']
        policy.write_text(json.dumps(doc, sort_keys=True, indent=2, ensure_ascii=False) + '\n')
    if doc['setting_tool'] != pb_meta['setting_tool_sha256']:
        raise ValueError('Review the rebuilt setting helper and bind its digest before staging')
    rules = read_rules(policy)
    all_files['powerbox/compatibility.json'] = rules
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
