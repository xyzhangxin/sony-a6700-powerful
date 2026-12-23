"""Check public inputs and cross-component versions without a device or a network."""
from pathlib import Path, PurePosixPath
import hashlib
import re
import unicodedata
import json
import tarfile

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads((ROOT / path).read_bytes())


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, label):
    if not condition:
        raise ValueError(label)


def bundle(core):
    folder = ROOT / 'installer/internal/assets'
    path = folder / 'bundle.tar.gz'
    require(sha(path.read_bytes()) == (folder / 'bundle_sha256.txt').read_text().strip(), 'bundle pin')
    data = {}
    total = 0
    with tarfile.open(path, 'r:gz') as archive:
        for entry in archive:
            name = entry.name
            key = PurePosixPath(name)
            total += entry.size
            require(entry.isfile() and not key.is_absolute() and '..' not in key.parts
                    and name == str(key) and name not in data and ':' not in name and chr(92) not in name
                    and len(data) < 128 and 0 <= entry.size <= 8 << 20 and total <= 16 << 20, name)
            data[name] = archive.extractfile(entry).read()
    manifest = json.loads(data.pop('bundle-manifest.json'))
    require(manifest['schema'] == 'powerbox.installer-bundle/v1', 'bundle version')
    require(manifest['file_count'] == len(data) and manifest['raw_total_bytes'] == sum(map(len, data.values())),
            'bundle size')
    require(manifest['files'] == {name: dict(bytes=len(raw), sha256=sha(raw)) for name, raw in data.items()},
            'manifest digests')
    meta = manifest['powerbox']
    require((meta['core_version'], meta['core_version_code'], meta['core_a1_sha256']) ==
            (core['version'], core['version_code'], core['code_sha256']), 'installer/core mismatch')
    require(json.loads(data['powerbox/compatibility.json']) == read('installer/scripts/compatibility.json'),
            'compatibility rules')
    print('Installer archive verified,', len(data), 'resources plus manifest')


def portable_paths():
    seen = set()
    for path in (ROOT / 'plugins').rglob('*'):
        name = path.name
        key = unicodedata.normalize('NFC', str(path)).casefold()
        require(key not in seen and not name.endswith((' ', '.')), str(path))
        require(not re.fullmatch(r'(?i)(aux|con|nul|prn|com[0-9]|lpt[0-9])([.].*)?', name), str(path))
        seen.add(key)


def main():
    portable_paths()
    bundle(read('core/build.json'))
    plugins = ROOT / 'plugins'
    catalog = read('plugins/catalog.json')
    require(set(catalog) == {p.parent.name for p in plugins.glob('*/build.json')}, 'plugin index')
    count = 0
    for name, record in catalog.items():
        folder = plugins / name
        config = read(folder / 'build.json')
        require(all(config[k] == v for k, v in record.items()), name)
        aux = folder / 'auxiliary/build.json'
        require(aux.exists() == bool(record['aux_bytes']), name)
        if aux.exists():
            require(read(aux)['code_sha256'] == record['aux_sha256'], name)
            count += 1
    for filename in ['pb_app.h', 'pb_menu_hub.h']:
        data = (ROOT / 'core/src' / filename).read_bytes()
        for folder in ['plugins/shared', 'skills/powerbox-plugin/assets/include']:
            require((ROOT / folder / filename).read_bytes() == data, folder + '/' + filename)
    print('Host ABI checked,', len(catalog), 'plugins and', count, 'auxiliary modules')
    pico = ROOT / 'pico'
    pins = read(pico / '已验证文件/文件校验.json')
    for label in ['Pico', '相机RAM']:
        item = pins[label]
        raw = (pico / '已验证文件' / item['文件']).read_bytes()
        require(item['字节数'] == len(raw) and item['sha256'] == sha(raw), label)
    for name, digest in pins['Pico源码'].items():
        require(digest == sha((pico / '源码/硬件/Pico注入/pico_boot' / name).read_bytes()), name)
    print('Pico boot files and source digests verified')


if __name__ == '__main__':
    main()
