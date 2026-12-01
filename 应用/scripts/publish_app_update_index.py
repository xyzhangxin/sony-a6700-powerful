"""Publish a verified index into a staged website only after both ZIPs match.

The site root may be an isolated local staging directory. This command does not
contact a server or publish a GitHub release; deployment is a separate reviewed step.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from a6700_unlock.desktop.app_updates import verify_update_index  # noqa: E402


def publish(index: Path, site: Path):
    with index.open('rb') as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError('Index exceeds size limit')
    payload = verify_update_index(json.loads(raw))
    for platform, asset in payload['assets'].items():
        name = f"Powerful6700-{payload['version']}-{platform}.zip"
        archive = site / 'releases' / ('v' + payload['version']) / name
        with archive.open('rb') as stream:
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(chunk)
            if archive.stat().st_size != asset['size'] or digest.hexdigest() != asset['sha256']:
                raise ValueError('Website archive does not match signed index: ' + name)
    directory = site / 'updates'
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / 'Powerful6700-update.json'
    if destination.exists():
        old_document = json.loads(destination.read_bytes())
        # Authenticate the old version even when its freshness window has ended.
        previous = verify_update_index(old_document, now=old_document['payload']['issued_at'])
        if tuple(map(int, previous['version'].split('.'))) > tuple(map(int, payload['version'].split('.'))):
            raise ValueError('Refusing website index rollback')
    with tempfile.NamedTemporaryFile(dir=directory, prefix='.index-', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            temporary.chmod(0o644)
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--index', required=True, type=Path)
    parser.add_argument('--site-root', required=True, type=Path)
    args = parser.parse_args()
    print(publish(args.index, args.site_root))


if __name__ == '__main__':
    main()
