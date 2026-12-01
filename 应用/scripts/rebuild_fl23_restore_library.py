"""Rebuild the flags-7 normal-restore parameter library without camera access.

The frozen manifest records the source order and reviewed ELF digest. Exact
binary reproduction uses the same clang/AArch64 GNU ld toolchain as the release.
Other toolchains are still covered by the native policy tests.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from rebuild_fl23_runtime import BASE, tools


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    source = BASE / 'variants/7/runtime/main'
    manifest = json.loads((source / 'source-manifest.json').read_bytes())
    for name, digest in manifest['sources'].items():
        if Path(name).name != name or hashlib.sha256((source/name).read_bytes()).hexdigest() != digest:
            raise ValueError('Frozen parameter source differs: ' + name)
    if args.output.exists():
        raise ValueError('Choose a new output file')
    clang, linker = tools()
    with tempfile.TemporaryDirectory(prefix='fl23-restore-library-') as folder:
        work = Path(folder)
        objects = []
        for name in manifest['source_order']:
            obj = work / (Path(name).stem + '.o')
            subprocess.run([clang, '-target', 'aarch64-none-elf', '-O2',
                '-mgeneral-regs-only', '-mstrict-align', '-fPIC', '-fvisibility=hidden',
                '-ffreestanding', '-fno-builtin', '-fno-stack-protector',
                '-c', str(source/name), '-o', str(obj)], check=True)
            objects.append(str(obj))
        output = work / 'main-runtime.elf'
        subprocess.run([linker, '-shared', '-Bsymbolic', '-z', 'defs', '-z', 'noexecstack',
            '--build-id=none', '-T', str(source/'main-runtime.ld'), '-o', str(output), *objects], check=True)
        raw = output.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != manifest['library_sha256']:
        raise ValueError('Rebuilt parameter library differs; check compiler/linker versions')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(raw)
    print(json.dumps(dict(passed=True, sha256=digest, camera_access=False)))


if __name__ == '__main__':
    main()
