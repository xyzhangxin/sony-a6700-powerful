"""Validate a manual third-party plugin built with powerbox-plugin. No device or network I/O."""
import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verifier
import check_arm64


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path, cap=2**20):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > cap:
        raise ValueError('Missing, linked or oversized input: ' + path.name)
    return path.read_bytes()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def check_records(data, cfg, digest):
    """Compare user-supplied inventory snapshots, not a live attestation."""
    require(data['package_sha256'] == digest, 'Wrong evidence package')
    aid = cfg['app_id']
    previous = None
    for name, running in [('before', None), ('installed', 0), ('started', 1),
                          ('stopped', 0), ('removed', None)]:
        row = data[name]
        require(row['model'] == 'ILCE-6700' and row['firmware'] == '2.00'
                and row['core_version'] == '1.1.2' and row['third_party_import'] == 1 and row['dev_mode'] == 1
                and row['safe_mode'] == 0 and row['pending_core_status'] == 'none'
                and row['menu_mounted'] == 1, 'Incompatible camera state at ' + name)
        apps = {a['app_id']: a for a in row['apps']}
        require(len(apps) == len(row['apps']), 'Duplicate app at ' + name)
        current = apps.pop(aid, None)
        if running is None:
            require(current is None, 'Unexpected app at ' + name)
        else:
            require(current is not None and current['version_code'] == cfg['version_code']
                    and current['mode'] == 2 and current['running'] == running and current['needs_reboot'] == 0
                    and current['quarantined'] == 0, 'Wrong app state at ' + name)
        others = {k: [a[f] for f in ('version_code','mode','running','quarantined','needs_reboot')]
                  for k, a in apps.items()}
        baseline = (row['core_version'], row['boot_gen'], others)
        require(previous is None or previous == baseline, 'Boot or unrelated apps changed at ' + name)
        previous = baseline


def inspect(project, output, signer=None):
    cfg = json.loads(read(project/'plugin.json'))
    verifier.validate(cfg)
    require(not (project/'plugin.c').is_symlink(), 'Use reviewed local source')
    report = json.loads(read(output/'report.json'))
    blob = read(output/(cfg['app_id']+'.pb'), 2**21)
    require(report['plugin'] == cfg and report['sha256'] == sha(blob) and report['bytes'] == len(blob),
            'Package, source manifest or report mismatch')
    require(report['local_verify'] is True and report['device_trust'] == 'requires_on_camera_dev_mode'
            and report['required_capability'] == 'third_party_import' and report['install_mode'] == 'manual'
            and report['trigger'] == 'manual' and report['signature'] == 'DEV_SIGNED'
            and report['target'] == 'ILCE-6700 FW 2.00 / PB ABI 1', 'Unsupported build report')
    key = blob[-32:]
    require(report['public_key_sha256'] == sha(key) and (signer is None or sha(key) == signer),
            'Unexpected signing key')
    with tempfile.TemporaryDirectory() as work:
        payload, meta = verifier.compile_plugin(project, Path(work))
    verifier.verify(blob, Ed25519PublicKey.from_public_bytes(key), cfg, payload, personal=True)
    steps = check_arm64.exercise(payload, meta, cfg['expect_detail'])
    require(steps == report['arm64_mock'], 'Simulation differs from build report')
    return cfg, dict(offline='PASS', app_id=cfg['app_id'], version_code=cfg['version_code'],
                     package_sha256=sha(blob), public_key_sha256=sha(key), signer_pinned=bool(signer),
                     steps=steps, recorded_lifecycle='NOT_RUN', live_camera='NOT_RUN')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('build', type=Path)
    parser.add_argument('--expect-signer', help='Known SHA-256 of author public key from a trusted prior build')
    parser.add_argument('--records', type=Path, help='Five sanitized lifecycle snapshots')
    args = parser.parse_args()
    result = {'offline':'FAIL','live_camera':'NOT_RUN'}
    try:
        cfg, result = inspect(args.project.resolve(), args.build.resolve(), args.expect_signer)
        if args.records:
            result['recorded_lifecycle'] = 'FAIL'
            check_records(json.loads(read(args.records)), cfg, result['package_sha256'])
            result['recorded_lifecycle'] = 'PASS'
    except Exception as exc:
        result['error'] = ('Signature verification failed' if isinstance(exc, InvalidSignature)
                           else str(exc) if isinstance(exc, (KeyError, ValueError)) else type(exc).__name__)
        print(json.dumps(result, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
