"""Prepare the local PBA update feed. Without --private-key only stage review inputs."""
import argparse
import base64
import gzip
import hashlib
import io
import os
import subprocess
import tarfile
import tempfile
import json
from pathlib import Path
import time
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from build_packages import INSTALLER, OUT_DIR, RELEASE

DOMAIN = b'PowerBox.InstallerBundle/v1\n'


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


def read_rules(path):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate key in compatibility rules")
        return obj
    doc = json.loads(Path(path).read_bytes(), object_pairs_hook=unique)
    return json.dumps(doc, sort_keys=True, separators=(',', ':')).encode()


def replace_rules(bundle, rules):
    """Only the policy and the derived file manifest may change."""
    with tarfile.open(fileobj=io.BytesIO(bundle), mode='r:gz') as tf:
        files = {m.name: tf.extractfile(m).read() for m in tf}
    name = 'powerbox/compatibility.json'
    manifest = 'bundle-manifest.json'
    info = json.loads(files.pop(manifest))
    if name not in files:
        raise ValueError('Missing compatibility policy in base bundle')
    files[name] = rules
    info['files'][name] = dict(bytes=len(rules), sha256=hashlib.sha256(rules).hexdigest())
    info['raw_total_bytes'] = sum(map(len, files.values()))
    files[manifest] = json.dumps(info, sort_keys=True, indent=2, ensure_ascii=False).encode() + b'\n'
    return pack_deterministic_targz(files)


def validate_policy(rules):
    # Use the same parser and the exact embedded reader/writer set, before signing.
    with tempfile.TemporaryDirectory() as tmp:
        candidate = Path(tmp)/'compatibility.json'
        candidate.write_bytes(rules)
        subprocess.run(['go','test','-count=1','-run','^TestCandidatePolicy$','./internal/migrator'],
                       cwd=INSTALLER, env=dict(os.environ, CGO_ENABLED='0', PBA_RULES_FILE=str(candidate)), check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revision', required=True, type=int)
    parser.add_argument('--rules', type=Path, help='Replace just the rules on the staged base without changing the embedded assets')
    parser.add_argument('--private-key', type=Path)
    parser.add_argument('--output', type=Path, default=OUT_DIR/'feed')
    args = parser.parse_args()
    report = json.loads((OUT_DIR/'staged-assets.json').read_bytes())
    bundle = (INSTALLER/'internal/assets/bundle.tar.gz').read_bytes()
    sha = hashlib.sha256(bundle).hexdigest()
    meta = report['powerbox']
    if (not 0 < args.revision < 2**64 or report['bundle_sha256'] != sha
            or len(bundle) != report['bundle_bytes'] or len(bundle) > 4 << 20
            or (meta['target_model'], meta['target_firmware'], meta['channel']) !=
            ('ILCE-6700', '2.00', 'compatibility') or not 10100 <= meta['core_version_code'] < 10200):
        raise ValueError('Bundle does not match staging or host ABI')
    if args.rules:
        rules = read_rules(args.rules)
        bundle = replace_rules(bundle, rules)
        sha = hashlib.sha256(bundle).hexdigest()
    else:
        with tarfile.open(fileobj=io.BytesIO(bundle), mode='r:gz') as tf:
            rules = tf.extractfile('powerbox/compatibility.json').read()
    if len(bundle)>4 << 20:
        raise ValueError('Updated bundle exceeds the host limit')
    validate_policy(rules)
    issued = int(time.time())
    payload = dict(host='pba-1.1.0', model=meta['target_model'], firmware=meta['target_firmware'],
                   revision=args.revision, issued=issued, expires=issued+90*86400,
                   bytes=len(bundle), sha256=sha, core=meta['core_version_code'])
    body = json.dumps(payload, separators=(',', ':')).encode('ascii')
    name, data = 'index.unsigned.json', body
    if args.private_key:
        key = load_pem_private_key(args.private_key.read_bytes(), password=None)
        pin = (RELEASE/'desktop/macos/update-installer/public-key.txt').read_text().strip()
        if (not isinstance(key, Ed25519PrivateKey) or key.public_key().public_bytes_raw() != base64.b64decode(pin)
                or f'const releaseKey = "{pin}"' not in (INSTALLER/'internal/assets/online.go').read_text()):
            raise ValueError('Release signer does not match the pinned key')
        signature = key.sign(DOMAIN + body)
        key.public_key().verify(signature, DOMAIN + body)
        name, data = 'index.bin', signature + body
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output/(sha+'.tar.gz')).write_bytes(bundle)
    (args.output/name).write_bytes(data)
    print(name, sha)


if __name__ == '__main__':
    main()
