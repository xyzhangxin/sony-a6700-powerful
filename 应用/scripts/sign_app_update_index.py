"""Create the signed, static desktop update index after both ZIPs are frozen."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from a6700_unlock.desktop.app_updates import (  # noqa: E402
    _PUBLIC_KEY, index_signing_bytes, verify_update_index,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', required=True)
    parser.add_argument('--artifacts', required=True, type=Path)
    parser.add_argument('--private-key', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--valid-days', type=int, default=180)
    args = parser.parse_args()
    private = load_pem_private_key(args.private_key.read_bytes(), password=None)
    if (not isinstance(private, Ed25519PrivateKey)
            or private.public_key().public_bytes_raw() != base64.b64decode(_PUBLIC_KEY)
            or (ROOT / 'desktop/macos/update-installer/public-key.txt').read_text().strip() != _PUBLIC_KEY):
        raise ValueError('Release signing key does not match both application pins')
    issued = int(time.time())
    payload = dict(schema=1, version=args.version, issued_at=issued,
                   expires_at=issued + args.valid_days * 86400, assets={})
    for platform in ('macOS-arm64', 'Windows-x64'):
        path = args.artifacts / f'Powerful6700-{args.version}-{platform}.zip'
        with path.open('rb') as stream:
            hasher = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                hasher.update(chunk)
            digest = hasher.hexdigest()
        asset = dict(size=path.stat().st_size, sha256=digest)
        if platform == 'macOS-arm64':
            signature = path.with_suffix('.zip.ed25519').read_bytes()
            # Existing native installer signature binds the bundle ID as well.
            import zipfile
            import plistlib
            with zipfile.ZipFile(path) as archive:
                names = [n for n in archive.namelist() if n.endswith('.app/Contents/Info.plist')]
                if len(names) != 1:
                    raise ValueError('Mac archive must contain one app')
                info = plistlib.loads(archive.read(names[0]))
            if info['CFBundleShortVersionString'] != args.version:
                raise ValueError('Mac bundle version does not match index')
            message = (f"Powerful6700.AppUpdate/v1\nmacOS-arm64\n{info['CFBundleIdentifier']}\n"
                       f"{args.version}\n{asset['size']}\n{digest}\n").encode()
            private.public_key().verify(signature, message)
            asset['install_signature'] = base64.b64encode(signature).decode('ascii')
        payload['assets'][platform] = asset
    document = dict(payload=payload, signature=base64.b64encode(
        private.sign(index_signing_bytes(payload))).decode('ascii'))
    verify_update_index(document, issued)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(document, stream, sort_keys=True, indent=2)
        stream.write('\n')
    print('Signed desktop update index:', args.output.name)


if __name__ == '__main__':
    main()
