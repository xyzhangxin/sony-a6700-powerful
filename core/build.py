#!/usr/bin/env python3
"""Build the unsigned core or plugin entry modules. No network, packaging keys or camera."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'tools'))
from fl23_container import pack


def read(path):
    return json.loads(path.read_bytes())


def array(name, data):
    values = ','.join(map(str, data))
    return f'static const unsigned char {name}[{len(data)}] = {{{values}}};\n'


def headers(folder):
    keys = read(ROOT / 'verification-keys.json')
    names = ['pb_maintainer_pubkey', 'pb_feature_pubkey', 'pb_dev_pubkey', 'pb_menu_pubkey']
    if set(keys) != set(names) or any(len(bytes.fromhex(k)) != 32 for k in keys.values()):
        raise ValueError('Expected exactly four 32-byte verification keys')
    for file, subset in [('pb_keys.h', names[:3]), ('pb_menu_key.h', names[3:])]:
        (folder / file).write_text(''.join(array(k, bytes.fromhex(keys[k])) for k in subset))
    shell = gzip.compress((ROOT / 'web/index.html').read_bytes(), compresslevel=9, mtime=0)
    (folder / 'pb_webui.h').write_text(array('pb_webui_gz', shell))


def build(unit, dest):
    config = read(unit / 'build.json')
    core = unit == ROOT
    clang = os.environ.get('CC') or shutil.which('clang')
    ld = os.environ.get('AARCH64_LD') or shutil.which('aarch64-elf-ld') or shutil.which('ld.lld')
    if not clang or not ld:
        raise RuntimeError('Install clang and aarch64-elf-ld or ld.lld')
    src = ROOT / 'src' if core else unit
    source = src / config['source']
    if not source.exists() and not core:
        source = unit.parent / 'shared' / config['source']
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if core:
            headers(tmp)
        include = [src, tmp] if core else [src, unit.parent / 'shared']
        flags = config.get('cflags', read(ROOT / 'cflags.json')) + config['defines']
        obj = tmp / 'input.o'
        elf = tmp / 'module.elf'
        subprocess.run([clang, '-target', 'aarch64-none-elf', *flags,
                        *['-I' + str(path) for path in include],
                        '-c', str(source), '-o', str(obj)], check=True)
        subprocess.run([ld, '-shared', '-Bsymbolic', '-z', 'defs', '-z', 'noexecstack',
                        '-z', 'max-page-size=4096', '--build-id=none', '--entry='+config['entry'],
                        '-o', str(elf), str(obj)], check=True)
        raw = elf.read_bytes()
        code, meta = pack(raw, config['entry'])
    name = config.get('app_id', 'com.powerbox.core')
    digest = hashlib.sha256(code).hexdigest()
    report = dict(module=name, version=config['version'], elf_sha256=meta['elf_sha256'],
                  code_bytes=len(code), code_sha256=digest, reference_match=digest == config['code_sha256'],
                  signed=False, installable=False, camera_access=False)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / (name+'.elf')).write_bytes(raw)
    (dest / (name+'.a1')).write_bytes(code)
    (dest / (name+'.json')).write_text(json.dumps(report, indent=2)+'\n')
    print(name, config['version'], len(code), 'MATCH' if report['reference_match'] else 'DIFF')
    return report['reference_match']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True, help='New output directory')
    parser.add_argument('--plugins', type=Path, help='Also build the entries listed in this plugin directory')
    parser.add_argument('--check', action='store_true', help='Require the reference toolchain hashes')
    args = parser.parse_args()
    units = [ROOT]
    if args.plugins:
        catalog = read(args.plugins / 'catalog.json')
        for name, record in catalog.items():
            if name != Path(name).name or name in ('.', '..'):
                parser.error('Invalid plugin directory')
            unit = args.plugins / name
            config = read(unit / 'build.json')
            if config.get('app_id') != 'com.powerbox.'+name or any(config[k] != v for k, v in record.items()):
                parser.error('Plugin catalog mismatch: '+name)
            units.append(unit)
            if record['aux_bytes']:
                aux = read(unit / 'auxiliary/build.json')
                if (aux['app_id'] != record['app_id']+'.aux' or aux['version'] != record['version']
                        or aux['code_sha256'] != record['aux_sha256']):
                    parser.error('Auxiliary module mismatch: '+name)
                units.append(unit / 'auxiliary')
    args.out.mkdir(parents=True, exist_ok=False)
    matches = [build(unit, args.out) for unit in units]
    return int(args.check and not all(matches))


if __name__ == '__main__':
    raise SystemExit(main())
