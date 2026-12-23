"""Build a manual PowerBox plugin for PBC 1.1.2 locally. No network or device I/O."""
from pathlib import Path
import argparse
import os
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import sys

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_arm64
import fl23_container
import pb_pack as pb

FLAGS = pb.PB_PKG_FLAG_DEV_SIGNED | pb.PB_PKG_FLAG_HOT_STOP


def validate(c):
    if not isinstance(c, dict) or set(c) != {'app_id', 'display_name', 'version_code', 'expect_detail'}:
        raise ValueError('Expected only app_id, display_name, version_code and expect_detail')
    aid = c['app_id']
    if (not isinstance(aid, str) or not re.fullmatch('[a-z0-9._-]{1,30}', aid)
            or '..' in aid or aid.startswith('com.powerbox.') or aid.startswith('.')):
        raise ValueError('app_id: use 1-30 lowercase ASCII letters, digits, . _ - ; avoid .. and reserved IDs')
    name = c['display_name']
    if not isinstance(name, str) or not name.strip() or not name.isprintable() or len(name.encode()) > 47:
        raise ValueError('display_name: use 1-47 printable UTF-8 bytes')
    if type(c['version_code']) is not int or not 0 < c['version_code'] < 2**64:
        raise ValueError('version_code: expected a positive integer in u64 range')
    values = c['expect_detail']
    if not isinstance(values, list) or len(values) != 5 or any(type(v) is not int or not 0 <= v < 2**64 for v in values):
        raise ValueError('expect_detail: five unsigned 64-bit results required')


def compile_plugin(project, work):
    clang = shutil.which('clang')
    linker = shutil.which('aarch64-elf-ld') or shutil.which('ld.lld')
    if not clang or not linker:
        raise RuntimeError('Need clang plus aarch64-elf-ld or ld.lld on PATH')
    subprocess.run([clang, '-target', 'aarch64-none-elf', '-O2', '-Wall', '-Werror',
                    '-fPIC', '-fvisibility=hidden', '-ffreestanding', '-fno-builtin',
                    '-fno-stack-protector', '-mgeneral-regs-only', '-mstrict-align',
                    '-mno-outline-atomics', '-I', str(HERE.parent / 'assets/include'),
                    '-c', str(project / 'plugin.c'), '-o', 'plugin.o'], cwd=work, check=True)
    subprocess.run([linker, '-shared', '-Bsymbolic', '-z', 'defs', '-z', 'noexecstack',
                    '-z', 'max-page-size=4096', '--build-id=none', '--entry=pb_app_entry',
                    '-o', 'plugin.elf', 'plugin.o'], cwd=work, check=True)
    return fl23_container.pack((work / 'plugin.elf').read_bytes(), 'pb_app_entry')


def verify(blob, public, config, payload, personal=False):
    aux = public.public_bytes_raw() if personal else b''
    h = pb.PKG_HEADER.unpack_from(blob)
    public.verify(h[-1], blob[:pb.PKG_HEADER_PREFIX.size])
    start = pb.PKG_HEADER.size
    n = pb.MANIFEST_HDR.size + pb.PHASE_DESC.size
    if (len(blob) > 2097152 or h[:13] != (b'PBPKG01\0', 1, 1, 2, FLAGS, config['version_code'],
            len(blob), start, n, start+n, len(payload), len(blob)-len(aux), len(aux)) or
            h[13] != hashlib.sha256(blob[start:]).digest() or h[14] != (b'PBUSR001' if personal else b'PBDEV001') or
            blob[start+n:] != payload + aux):
        raise ValueError('Invalid header, digest or payload')
    m = pb.MANIFEST_HDR.unpack_from(blob, start)
    phase = pb.PHASE_DESC.unpack_from(blob, start + pb.MANIFEST_HDR.size)
    if ([v.rstrip(b'\0').decode() for v in m[:4]] !=
            [config['app_id'], config['display_name'], 'ILCE-6700', '2.00']
            or m[4:] != (bytes(32), 0, 0, 1, 0, 0, 0)
            or phase != (b'main'.ljust(24, b'\0'), 2, 4, 0, 0, 1, 0, 0, 0, bytes(16))):
        raise ValueError('Unexpected target, capabilities or phase')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('output', type=Path, help='New directory for this run')
    parser.add_argument('--dev-key', type=Path, help='Explicit local raw 32-byte Ed25519 key outside project')
    parser.add_argument('--third-party', action='store_true',
                        help='Build a signed manual plugin for on-camera Developer Mode (PBC 1.1.2)')
    args = parser.parse_args()
    create_key = False
    if args.third_party and not args.dev_key:
        home = Path.home() / '.powerbox'
        if home.is_symlink():
            parser.error('Use a private signing directory')
        home.mkdir(mode=0o700, exist_ok=True)
        if os.name == 'posix' and (home.stat().st_uid != os.getuid() or home.stat().st_mode & 0o077):
            parser.error('Use a private directory or specify --dev-key')
        args.dev_key = home / 'plugin-signing.key'
        if args.dev_key.is_symlink() or (args.dev_key.exists() and os.name == 'posix'
                and (args.dev_key.stat().st_uid != os.getuid() or args.dev_key.stat().st_mode & 0o077)):
            parser.error('Expected a private signing key')
        create_key = not args.dev_key.exists()
    project, output = args.project.resolve(), args.output.resolve()
    if output.exists():
        raise ValueError('Choose a new output directory to preserve earlier results')
    cfg = json.loads((project / 'plugin.json').read_text(encoding='utf-8'))
    validate(cfg)
    with tempfile.TemporaryDirectory() as tmp:
        payload, meta = compile_plugin(project, Path(tmp))
    steps = check_arm64.exercise(payload, meta, cfg['expect_detail'])
    if args.dev_key:
        path = args.dev_key.resolve(strict=not create_key)
        if create_key:
            if project in path.parents or HERE.parent in path.parents or output in path.parents or args.dev_key.is_symlink():
                raise ValueError('Use a new private key path outside the project and Skill')
            with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'wb') as stream:
                stream.write(Ed25519PrivateKey.generate().private_bytes_raw())
        if project in path.parents or HERE.parent in path.parents or not path.is_file() or path.stat().st_size != 32:
            raise ValueError('Provide an external 32-byte raw development key file')
        key = Ed25519PrivateKey.from_private_bytes(path.read_bytes())
    else:
        key = Ed25519PrivateKey.generate()
    public = key.public_key()
    blob = pb.pack_pb(app_id=cfg['app_id'], display_name=cfg['display_name'],
                      kind=pb.PB_KIND_NATIVE_PIC, version_code=cfg['version_code'], payload=payload,
                      priv_key=key, key_id=b'PBUSR001' if args.third_party else b'PBDEV001', flags=FLAGS,
                      aux=public.public_bytes_raw() if args.third_party else b'',
                      phases=[pb.PhaseSpec('main', triggers=pb.PB_TRIG_MANUAL)])
    verify(blob, public, cfg, payload, args.third_party)
    output.mkdir(parents=True, exist_ok=False)
    dest = output / (cfg['app_id'] + '.pb')
    dest.write_bytes(blob)
    actual = dest.read_bytes()
    verify(actual, public, cfg, payload, args.third_party)
    report = dict(plugin=cfg, target='ILCE-6700 FW 2.00 / PB ABI 1', kind='Native PIC',
                  trigger='manual', signature='DEV_SIGNED', signer='provided' if args.dev_key else 'temporary',
                  public_key_sha256=hashlib.sha256(public.public_bytes_raw()).hexdigest(),
                  bytes=len(actual), sha256=hashlib.sha256(actual).hexdigest(),
                  local_verify=True, arm64_mock=steps, device_trust='unknown' if args.dev_key else 'offline_only',
                  camera_access=False, device_acceptance='not_run', upload=False)
    if args.third_party:
        report.update(device_trust='requires_on_camera_dev_mode',
                      required_capability='third_party_import', install_mode='manual',
                      fingerprint=report['public_key_sha256'][:16])
    text = json.dumps(report, ensure_ascii=False, indent=2)
    (output / 'report.json').write_text(text + '\n', encoding='utf-8')
    print(text)


if __name__ == '__main__':
    main()
