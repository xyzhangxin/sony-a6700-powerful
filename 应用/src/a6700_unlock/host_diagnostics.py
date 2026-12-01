"""Bounded support evidence from host checks already performed by this operation."""
from contextlib import contextmanager
from contextvars import ContextVar
import re
import sys
import time

from .usb import INZONE_BUDS_PIDS

_active = ContextVar('powerful6700_host_diagnostics', default=None)
_HOST_SITES = {
    'a6700_unlock.windows_driver': {'devices', 'driver_state', 'prepare', 'start', '_runas', '_current_msc'},
    'a6700_unlock.usb.backend': {'capture_macos', '_bundled_capture', '_connect', 'capture', 'prepare_access'},
    'a6700_unlock.usb.legacy': {'choose_initial_device', 'iter_usb_devices', 'get_libusb_backend', 'candidates',
                               'wait_for_service_device', 'open_service_target', 'open_target', 'find_bulk_endpoints'},
}
_DRIVERS = {'winusb', 'libusbk', 'libusb0', 'usbstor', 'uaspstor'}


@contextmanager
def host_diagnostics():
    """The worker thread owns the observations, including on failure or cancellation."""
    evidence = {}
    token = _active.set((evidence, time.monotonic()))
    try:
        yield evidence
    finally:
        _active.reset(token)


def _sample(key, values):
    active = _active.get()
    if active is None:
        return
    evidence, started = active
    elapsed = min(86400000, max(0, int((time.monotonic() - started) * 1000)))
    row = dict(elapsed_ms=elapsed, **values)
    entry = evidence.setdefault(key, dict(first=row, samples=0))
    entry.update(last=row, samples=min(65535, entry['samples'] + 1))


def observe_usb_ids(pids, *, libusb=False):
    if _active.get() is None:
        return
    counts = dict(msc=0, pc_remote=0, power_only=0, service=0, audio_receiver=0, other_sony=0)
    modes = {0x047d: 'msc', 0x0e76: 'msc', 0x0e78: 'pc_remote', 0x0641: 'pc_remote',
             0x04ef: 'power_only', 0x0336: 'service'}
    unknown_products = set()
    for pid in pids:
        mode = 'audio_receiver' if pid in INZONE_BUDS_PIDS else modes.get(pid, 'other_sony')
        counts[mode] = min(255, counts[mode] + 1)
        if mode == 'other_sony' and type(pid) is int and 0 <= pid <= 65535 and len(unknown_products) < 8:
            unknown_products.add(pid)
    if unknown_products:
        counts['other_product_ids'] = sorted(unknown_products)
    _sample('libusb_inventory' if libusb else 'os_inventory', counts)


def observe_msc_driver(present, registered):
    if _active.get() is None:
        return
    def kinds(rows):
        return sorted({r['service'] if r['service'] in _DRIVERS else
                       'other' if r['service'] else 'unassigned' for r in rows})
    # Report only a present camera's current and registered driver categories.
    if present:
        _sample('msc_driver', dict(present=kinds(present), registered=kinds(registered)))


def observe_exception(exc):
    active = _active.get()
    if active is None:
        return
    chain = []
    seen = set()
    while exc is not None and id(exc) not in seen and len(chain) < 5:
        seen.add(id(exc))
        name = type(exc).__name__
        known = {'DeviceError', 'DeviceBusyError', 'ProbeError', 'USBError', 'USBTimeoutError',
                 'NoBackendError', 'PermissionError', 'TimeoutError', 'TimeoutExpired',
                 'FileNotFoundError', 'ConnectionRefusedError', 'BrokenPipeError', 'OSError',
                 'ValueError', 'RuntimeError', 'NotImplementedError', '_CaptureTransportError'}
        row = {'type': name if name in known else 'other'}
        for field in ('errno', 'winerror', 'backend_error_code'):
            code = getattr(exc, field, None)
            if type(code) is int and -(2**31) <= code <= 0xffffffff:
                row[field] = code
        frame = exc.__traceback__
        while frame is not None:
            module = frame.tb_frame.f_globals.get('__name__', '')
            function = frame.tb_frame.f_code.co_name
            if function in _HOST_SITES.get(module, ()):
                row.update(site=module.rsplit('.', 1)[-1] + '.' + function, line=frame.tb_lineno)
            frame = frame.tb_next
        chain.append(row)
        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    if chain:
        active[0]['exception_chain'] = chain


def host_runtime():
    result = {'python': '.'.join(map(str, sys.version_info[:3]))}
    pyusb = getattr(sys.modules.get('usb'), '__version__', None)
    if isinstance(pyusb, str) and re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{1,3}){1,3}', pyusb):
        result['pyusb'] = pyusb
    return result


def host_events(evidence, phase, elapsed):
    """Compact facts for maintainers when only the primary JSON arrives."""
    def event(step, status, event_phase=phase, at=elapsed):
        return dict(step_id=step, phase=event_phase, status=status, source='core', elapsed_ms=at)

    for source in ('os_inventory', 'libusb_inventory'):
        if source in evidence:
            last = evidence[source]['last']
            modes = [mode for mode in ('msc', 'pc_remote', 'power_only', 'service', 'audio_receiver', 'other_sony') if last[mode]]
            first = evidence[source]['first']
            if first['msc'] != last['msc']:
                yield event(source + '_msc_count_changed', 'observed', 'connect', last['elapsed_ms'])
            if last['msc'] > 1:
                yield event(source + '_multiple_msc', 'observed', 'connect', last['elapsed_ms'])
            for mode in modes or ['none']:
                yield event(source + '_' + mode, 'observed', 'connect', last['elapsed_ms'])
    driver = evidence.get('msc_driver', {}).get('last', {})
    for kind in driver.get('present', ()):
        yield event('host_msc_driver_' + kind, 'observed', 'connect', driver['elapsed_ms'])
    for kind in driver.get('registered', ()):
        if kind not in driver['present']:
            yield event('host_msc_registered_' + kind, 'observed', 'connect', driver['elapsed_ms'])
    chain = evidence.get('exception_chain') or []
    if chain:
        yield event('host_exception_' + chain[-1]['type'].lower().lstrip('_'), 'failed')
    site = next((item for item in reversed(chain) if 'site' in item), None)
    if site:
        yield event(f"host_site_{site['site']}_{site['line']}", 'observed')
    for key in ('backend_error_code', 'winerror', 'errno'):
        value = next((item[key] for item in reversed(chain) if key in item), None)
        if value is not None:
            yield event(f'host_{key}_{value}', 'failed')


def usb_error_category(evidence):
    """Only map a libusb status from a typed USB exception, never an OS-wide errno."""
    for row in reversed(evidence.get('exception_chain', ())):
        if row['type'] in ('USBError', 'USBTimeoutError'):
            return {-3: 'permission_denied', -4: 'usb_disconnected', -6: 'device_busy',
                    -7: 'usb_timeout'}.get(row.get('backend_error_code'), 'unknown')
    return 'unknown'
