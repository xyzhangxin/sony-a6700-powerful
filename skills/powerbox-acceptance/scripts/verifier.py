import hashlib, re, shutil, subprocess
from pathlib import Path
import pb_pack as pb, fl23_container
HERE = Path(__file__).resolve().parent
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
