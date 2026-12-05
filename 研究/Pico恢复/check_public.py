"""Check the public archive and run synthetic host tests; never access a device."""
from __future__ import annotations

import ast
from contextlib import ExitStack, redirect_stdout
import hashlib
import importlib
import io
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def require(value, message):
    if not value:
        raise ValueError(message)


def check_archive():
    manifest = json.loads((HERE / '源码清单.json').read_text('utf-8'))
    seen = set()
    for item in manifest['files']:
        name = item['path']
        path = (HERE / name).resolve()
        require(path.is_relative_to(HERE / 'tools') and name not in seen, 'Invalid source path')
        seen.add(name)
        raw = path.read_bytes()
        require(len(raw) == item['bytes'] and hashlib.sha256(raw).hexdigest() == item['sha256'],
                'Source bytes changed: ' + name)
        if path.suffix == '.py':
            ast.parse(raw, filename=name)
    actual = {p.relative_to(HERE).as_posix() for p in (HERE / 'tools').rglob('*')
              if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}
    require(actual == seen, 'Unlisted source file')
    originals = {item['original_path']: item['sha256'] for item in manifest['files']}
    for item in manifest['historically_bound_sources']:
        require(originals.get(item['source']) == item['sha256'], 'Historical source binding differs')
    summary = json.loads((HERE / '实机验收摘要.json').read_text('utf-8'))
    require(summary['publication_kind'] == 'allowlisted_summary_of_private_hardware_evidence'
            and summary['private_evidence_included'] is False
            and summary['hardware_rerun_during_publication'] is False, 'Wrong evidence classification')
    full = summary['full_image']
    require(full['raw_unique_scope_bytes'] == full['user_area_bytes'] + full['boot0_bytes'] + full['boot1_bytes']
            == 1962934272 and full['confirmed_storage_write_calls'] == 3744
            and full['automatic_write_retries'] == 0
            and full['failed_normal_boot_recovery_verified'] is False
            and full['RPMB_restored'] is False and full['other_independent_flash_restored'] is False,
            'Wrong hardware scope')
    return len(seen)


def synthetic_rows():
    rows = []
    for dev, sectors in ((0, 0x3a4000), (2, 0x2000), (1, 0x2000)):
        for start in range(sectors - 1024, -1, -1024):
            rows.append(dict(global_index=len(rows), dev=dev, start=start, sectors=1024,
                             sha256='0' * 64))
    require(len(rows) == 3744, 'Synthetic scope differs')
    return rows


def run_synthetic_tests():
    # Only imported archive paths change in memory. No historical source is edited.
    sys.path[:0] = [str(HERE / 'tools/pico_recovery'), str(HERE / 'tools'),
                    str(REPO / '应用/src'), str(REPO / '源码')]
    import prepare
    reports = []
    attempted_io = []

    def forbidden(*args, **kwargs):
        attempted_io.append('physical_device_access')
        raise RuntimeError('Public checks must not access a physical device')

    with tempfile.TemporaryDirectory(prefix='pico-public-check-') as temp, ExitStack() as stack:
        work = Path(temp)
        stack.enter_context(patch.object(prepare, 'ROOT', work))
        stack.enter_context(patch.object(prepare, 'REPO', REPO))
        stack.enter_context(patch.object(prepare, 'LAB', work / 'a6700-lab'))
        import usb.core
        import serial
        from serial.tools import list_ports
        from a6700_unlock import operations
        from 核心 import 设备查询
        for obj, name in ((usb.core, 'find'), (serial, 'Serial'), (list_ports, 'comports'),
                          (operations, 'device_lock'), (设备查询, 'connect')):
            stack.enter_context(patch.object(obj, name, forbidden))
        candidate = work / 'candidate'
        candidate.mkdir()
        (candidate / 'manifest.json').write_text(json.dumps({'rows': synthetic_rows(),
                                                           'snapshot_directory': 'synthetic'}), 'utf-8')
        # transfer reads the catalog before calling the mocked manifest adapter.
        # This synthetic byte buffer is not a hardware-authenticated table.
        (candidate / 'fixed-table.bin').write_bytes(bytes(164736))
        tests = (
            ('test_oneboot_host', (work, candidate)),
            ('test_prebattery_gate', ()),
            ('test_operator_power_gate', ()),
        )
        for module_name, args in tests:
            output = work / (module_name + '.json')
            with redirect_stdout(io.StringIO()):
                importlib.import_module(module_name).main(*args, output)
            report = json.loads(output.read_text('utf-8'))
            require(report['camera_access'] is False and report['physical_storage_writes'] == 0,
                    'Synthetic report incorrectly claims hardware execution')
            reports.append(dict(test=module_name, case_count=report['case_count'], status=report['status']))
    require(not attempted_io, 'A test attempted physical device access')
    return reports


def main():
    count = check_archive()
    reports = run_synthetic_tests()
    print(json.dumps(dict(result='passed_public_archive_and_synthetic_host_checks',
                          source_files=count, tests=reports, camera_access=False,
                          physical_storage_writes=0, historical_hardware_rerun=False),
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
