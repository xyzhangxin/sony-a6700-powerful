#!/usr/bin/env python3
"""Offline Python <-> Go parity & embedded 1.1.2 carrier verification.

Zero camera access. Verifies:
1. Go SHA1Faulty & AES-128-CTR match Python sony_pmca & packet_builder byte-for-byte.
2. Go --cli self-test bundle digests match Python upstream manifests.
3. Embedded pb_carrier.bin (1.1.2) passes FL23A1R2 receipt & Stage-1/core validation.
4. Go unit + mock-camera migration test suite passes cleanly.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[3]
INSTALLER = ROOT / 'release/powerbox-installer'
from build_packages import OUT_DIR, VERSION

sys.path[:0] = [
    str(ROOT / 'scripts'),
    str(ROOT / 'release/src'),
    str(ROOT / 'release/scripts'),
]

import powerbox_base_installer as pbi
from a6700_unlock.catalog import load_catalog
from a6700_unlock.device_profile import load_device_profile
from a6700_unlock.usb import packet_builder
from a6700_unlock.usb.reference.sony_pmca import crypto as pmca_crypto


def sdk_env() -> dict[str, str]:
    env = dict(os.environ)
    xcode_sdk = '/Applications/Xcode.app/Contents/Developer/Platforms/MacOSX.platform/Developer/SDKs/MacOSX.sdk'
    if Path(xcode_sdk).is_dir():
        env['SDKROOT'] = xcode_sdk
    env['MACOSX_DEPLOYMENT_TARGET'] = '13.0'
    return env


def main() -> int:
    # 1. Verify Python crypto vectors against Go via a small temporary Go test
    vectors = [
        b'',
        b'abc',
        b'A' * 31,
        b'A' * 32,
        b'A' * 36,
        bytes(range(256)) * 4,
    ]
    py_vectors = [
        {
            'input_hex': v.hex(),
            'sha1_faulty_hex': pmca_crypto.sha1_faulty(v).hex(),
            'aes_ctr_hex': packet_builder.aes_ctr_transform(v).hex(),
        }
        for v in vectors
    ]

    with tempfile.TemporaryDirectory(prefix='pb-go-parity-') as tmp:
        vec_path = Path(tmp) / 'vectors.json'
        vec_path.write_text(json.dumps(py_vectors), encoding='utf-8')

        # Run a quick go run check inside release/powerbox-installer using stdin/json?
        # Even cleaner: verify via go test in internal/usb using an env var!
        env = sdk_env()
        env['PB_PARITY_VECTORS'] = str(vec_path)
        proc = subprocess.run(
            ['go', 'test', '-count=1', '-v', './...'],
            cwd=INSTALLER,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            print(proc.stdout)
            print(proc.stderr, file=sys.stderr)
            raise SystemExit(proc.returncode)

    # 2. Verify embedded bundle.tar.gz contents match Python upstream manifests & FL23A1R2
    bundle_path = INSTALLER / 'internal/assets/bundle.tar.gz'
    bundle_sha = hashlib.sha256(bundle_path.read_bytes()).hexdigest()
    pinned_sha = (INSTALLER / 'internal/assets/bundle_sha256.txt').read_text(encoding='utf-8').strip()
    assert bundle_sha == pinned_sha, f'bundle_sha mismatch: {bundle_sha} != {pinned_sha}'

    with tarfile.open(bundle_path, 'r:gz') as tf:
        carrier = tf.extractfile('powerbox/pb_carrier.bin').read()
        pb_meta = json.loads(tf.extractfile('powerbox/manifest.json').read())
    candidate = ROOT / 'output/运行/PowerBox/核心112第三方插件-20261222'
    build = json.loads((candidate / 'build-info.json').read_bytes())
    runtime = (candidate / 'pb_core_112.a1').read_bytes()
    upgrade = (candidate / build['filename']).read_bytes()
    assert build['version'] == pb_meta['core_version'] == '1.1.2'
    assert build['version_code'] == pb_meta['core_version_code'] == 10102
    assert hashlib.sha256(runtime).hexdigest() == pb_meta['core_a1_sha256'] == build['runtime_sha256']
    assert hashlib.sha256(upgrade).hexdigest() == build['sha256']
    assert carrier.count(runtime) == 1 and upgrade.endswith(runtime)
    carrier_info = pbi.verify_fl23a1r2_carrier(carrier)
    assert carrier_info['carrier_sha256'] == pb_meta['carrier_sha256']

    # 3. Verify macOS .app bundled binary --cli self-test matches Python catalog & device profile digests
    bin_path = OUT_DIR / 'PowerBox 助手.app/Contents/MacOS/PowerBoxInstaller'
    self_test = json.loads(subprocess.check_output([str(bin_path), '--cli', 'self-test'], text=True))
    assert self_test['status'] == 'PASS'
    assert self_test['app_version'] == VERSION
    assert self_test['bundle_sha256'] == bundle_sha
    assert self_test['carrier_sha256'] == carrier_info['carrier_sha256']

    catalog = load_catalog()
    profile = load_device_profile(catalog)
    assert self_test['main_profile_sha256'] == profile.digest

    report = {
        'schema': 'powerbox.installer.parity/v1',
        'camera_access': False,
        'hardware_verified': False,
        'status': 'PASS',
        'bundle_sha256': bundle_sha,
        'carrier_version': pb_meta['core_version'],
        'carrier_sha256': carrier_info['carrier_sha256'],
        'main_profile_sha256': profile.digest,
        'crypto_vectors_checked': len(py_vectors),
        'go_tests': 'PASS',
    }
    (OUT_DIR / 'parity-report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
