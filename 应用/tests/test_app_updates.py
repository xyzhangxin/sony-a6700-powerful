import hashlib
from http.client import BadStatusLine, IncompleteRead
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError, URLError

from a6700_unlock.desktop.app_updates import check_app_update, download_app_update, download_install_signature
from a6700_unlock.desktop.protocol import capabilities, decode_request


def release(version='0.4.10', **overrides):
    return dict({
        'tag_name': f'v{version}',
        'draft': False,
        'prerelease': False,
        'html_url': 'https://example.invalid/a-different-download',
        'assets': [
            {'name': f'Powerful6700-{version}-macOS-arm64.zip', 'state': 'uploaded', 'size': 1024, 'digest': 'sha256:' + 'a' * 64},
            {'name': f'Powerful6700-{version}-Windows-x64.zip', 'state': 'uploaded', 'size': 1024, 'digest': 'sha256:' + 'a' * 64},
        ],
    }, **overrides)


class AppUpdateTests(unittest.TestCase):
    def check(self, current='0.4.3', payload=None, system='darwin', machine='arm64'):
        return check_app_update(current, system=system, machine=machine,
                                fetch=lambda: release() if payload is None else payload)

    def test_newer_release_selects_matching_platform_asset(self):
        for system, machine, suffix in (('darwin', 'arm64', 'macOS-arm64'), ('win32', 'AMD64', 'Windows-x64')):
            filename = f'Powerful6700-0.4.10-{suffix}.zip'
            self.assertEqual(self.check(system=system, machine=machine),
                             {'status': 'available', 'version': '0.4.10', 'filename': filename,
                              'size': 1024, 'sha256': 'a' * 64})

    def test_numeric_comparison_and_stable_supersedes_matching_dev(self):
        for current, status in (('0.4.9', 'available'), ('0.4.10.dev2', 'available'),
                                ('0.4.10', 'up-to-date'), ('0.4.11.dev1', 'up-to-date'),
                                ('0.5.0', 'up-to-date')):
            with self.subTest(current=current):
                self.assertEqual(self.check(current)['status'], status)

    def test_draft_prerelease_missing_asset_or_invalid_tags_never_offer(self):
        candidates = (release(draft=True), release(prerelease=True), release(assets=[]),
                      release(tag_name='v0.04.10'), release(tag_name='v0.4.10-rc1'),
                      release(tag_name='v0.4.10%2Fother'), release(assets=[{'name': 'Powerful6700-0.4.10-Windows-x64.zip', 'state': 'uploaded'}]),
                      ['unexpected'])
        for payload in candidates:
            with self.subTest(payload=payload):
                self.assertEqual(self.check(payload=payload)['status'], 'unavailable')

    def test_offline_and_rate_limit_are_distinct_from_up_to_date(self):
        for failure, status in ((URLError('offline'), 'offline'), (TimeoutError(), 'offline'),
                                (HTTPError('', 429, 'limited', {}, None), 'rate-limited'),
                                (HTTPError('', 404, 'missing', {}, None), 'unavailable')):
            def fetch():
                raise failure
            with self.subTest(status=status):
                result = check_app_update('0.4.3', system='darwin', machine='arm64', fetch=fetch)
                self.assertEqual(result, {'status': status})

    def test_command_has_no_url_or_camera_arguments(self):
        request = decode_request('{"command":"check_app_update","request_id":"r1"}')
        self.assertEqual(request['request_id'], 'r1')
        with self.assertRaises(ValueError):
            decode_request('{"command":"check_app_update","url":"https://example.invalid"}')
        self.assertIn('check_app_update', capabilities('physical')['commands'])
        self.assertNotIn('check_app_update', capabilities('simulation')['commands'])

    def test_download_is_bound_to_offered_asset_and_checks_bytes_before_publish(self):
        data = b'PK test bytes'
        offer = self.check()
        offer.update(size=len(data), sha256=hashlib.sha256(data).hexdigest())
        seen = []
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            def open_asset(url):
                seen.append(url)
                return BytesIO(data)
            target = download_app_update(offer, directory, lambda _: None, open_asset=open_asset)
            self.assertEqual(target.read_bytes(), data)
            self.assertEqual(seen, ['https://github.com/xyzhangxin/sony-a6700-powerful/releases/download/v0.4.10/Powerful6700-0.4.10-macOS-arm64.zip'])
            with self.assertRaises(ValueError):
                download_app_update(offer, directory, lambda _: None,
                                    open_asset=lambda _: BytesIO(b'x' * len(data)))
            self.assertEqual(list(directory.iterdir()), [target])
            self.assertEqual(target.read_bytes(), data)

    def test_only_mac_offer_with_matching_detached_signature_enables_install(self):
        release_info = release()
        name = 'Powerful6700-0.4.10-macOS-arm64.zip'
        release_info['assets'].append({'name': name + '.ed25519', 'state': 'uploaded', 'size': 64})
        offer = self.check(payload=release_info)
        self.assertIs(offer.get('installable'), True)
        self.assertNotIn('installable', self.check(payload=release_info, system='win32', machine='AMD64'))
        with TemporaryDirectory() as directory:
            archive = Path(directory) / name
            seen = []
            def fetch(url):
                seen.append(url)
                return BytesIO(b's' * 64)
            download_install_signature(offer, archive, open_asset=fetch)
            self.assertEqual(archive.with_name(name + '.ed25519').read_bytes(), b's' * 64)
            self.assertTrue(seen[0].endswith('/v0.4.10/' + name + '.ed25519'))
            with self.assertRaises(ValueError):
                download_install_signature(offer, archive, open_asset=lambda _: BytesIO(b'partial'))


class SignedAppUpdateTests(unittest.TestCase):
    def setUp(self):
        import base64
        from unittest.mock import patch
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from a6700_unlock.desktop import app_updates
        self.module = app_updates
        self.key = Ed25519PrivateKey.generate()
        self.pin = patch.object(app_updates, '_PUBLIC_KEY', base64.b64encode(
            self.key.public_key().public_bytes_raw()).decode())
        self.pin.start()
        self.addCleanup(self.pin.stop)
        self.now = 1800000000
        self.data = b'PK signed release bytes'
        self.payload = dict(schema=1, version='0.5.4', issued_at=self.now - 60,
                            expires_at=self.now + 86400, assets={})
        for platform in ('macOS-arm64', 'Windows-x64'):
            self.payload['assets'][platform] = dict(size=len(self.data), sha256=hashlib.sha256(self.data).hexdigest())
        self.payload['assets']['macOS-arm64']['install_signature'] = base64.b64encode(b's' * 64).decode()

    def document(self):
        import base64
        import copy
        payload = copy.deepcopy(self.payload)
        return dict(payload=payload, signature=base64.b64encode(self.key.sign(
            self.module.index_signing_bytes(payload))).decode())

    def check(self, **kwargs):
        return check_app_update('0.5.3', system='win32', machine='AMD64', now=self.now,
                                **dict({'fetch_index': lambda _: self.document()}, **kwargs))

    def test_signed_index_platform_selection_and_embedded_mac_signature(self):
        for system, machine, target in [('win32', 'AMD64', 'Windows-x64'), ('darwin', 'arm64', 'macOS-arm64')]:
            offer = check_app_update('0.5.3', system=system, machine=machine, now=self.now,
                                     fetch_index=lambda _: self.document())
            self.assertEqual(offer['filename'], f'Powerful6700-0.5.4-{target}.zip')
            self.assertTrue(offer['signed_index'])
            if system == 'darwin':
                with TemporaryDirectory() as directory:
                    path = Path(directory) / offer['filename']
                    download_install_signature(offer, path, open_asset=lambda _: self.fail('No extra network request'))
                    self.assertEqual(path.with_suffix('.zip.ed25519').read_bytes(), b's' * 64)

    def test_tampering_expiry_unknown_fields_and_missing_platform_fail_closed(self):
        document = self.document()
        document['payload']['assets']['Windows-x64']['sha256'] = '0' * 64
        self.assertEqual(self.check(fetch_index=lambda _: document)['status'], 'unavailable')
        for modify in (lambda p: p.update(expires_at=self.now), lambda p: p.update(issued_at=self.now+301),
                       lambda p: p.update(version='../0.5.5'), lambda p: p.update(url='https://evil.invalid'),
                       lambda p: p['assets'].pop('macOS-arm64'),
                       lambda p: p['assets']['Windows-x64'].update(size=True)):
            import copy
            original = copy.deepcopy(self.payload)
            modify(self.payload)
            self.assertEqual(self.check()['status'], 'unavailable')
            self.payload = original

    def test_primary_and_static_github_fallback_never_call_api(self):
        calls = []
        def fetch(url):
            calls.append(url)
            if len(calls) == 1:
                raise URLError('offline')
            return self.document()
        self.assertEqual(self.check(fetch_index=fetch)['status'], 'available')
        self.assertEqual(calls, list(self.module._INDEX_URLS))
        self.assertTrue(all('api.github.com' not in url for url in calls))

    def test_interrupted_index_protocol_uses_static_backup_then_offline_cache(self):
        for failure in (IncompleteRead(b'{', 20), BadStatusLine('broken proxy response')):
            with self.subTest(failure=type(failure).__name__), TemporaryDirectory() as folder:
                calls = []
                def fetch(url):
                    calls.append(url)
                    if len(calls) == 1: raise failure
                    return self.document()
                path = Path(folder)/'index.json'
                self.assertEqual(self.check(cache_path=path, fetch_index=fetch)['status'], 'available')
                self.assertEqual(calls, list(self.module._INDEX_URLS))
                self.now += 700
                def interrupted(_): raise failure
                self.assertEqual(self.check(cache_path=path, fetch_index=interrupted)['status'], 'available')
                self.assertEqual(self.check(fetch_index=interrupted)['status'], 'offline')

    def test_interrupted_mirror_stream_falls_back_without_publishing_partial(self):
        offer = self.check()
        for failure in (IncompleteRead(b'partial', 20), BadStatusLine('broken proxy response')):
            with self.subTest(failure=type(failure).__name__), TemporaryDirectory() as folder:
                calls = []
                class Interrupted(BytesIO):
                    def read(self, size=-1): raise failure
                def fetch(url):
                    calls.append(url)
                    return Interrupted() if len(calls) == 1 else BytesIO(self.data)
                path = download_app_update(offer, Path(folder), lambda _: None, open_asset=fetch)
                self.assertEqual(path.read_bytes(), self.data)
                self.assertEqual(len(calls), 2)
                self.assertEqual(list(Path(folder).iterdir()), [path])

    def test_cache_reverified_and_expiry_never_reported_up_to_date(self):
        import json
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'index.json'
            self.assertEqual(self.check(cache_path=path)['status'], 'available')
            def offline(_):
                raise URLError('offline')
            self.assertEqual(self.check(cache_path=path, fetch_index=lambda _: self.fail('Fresh cache'))['status'], 'available')
            self.now += 700
            self.assertEqual(self.check(cache_path=path, fetch_index=offline)['status'], 'available')
            self.now += 86400
            self.assertEqual(self.check(cache_path=path, fetch_index=offline)['status'], 'offline')
            raw = json.loads(path.read_text())
            raw['document'] = self.document()
            raw['document']['payload']['version'] = '9.9.9'
            path.write_text(json.dumps(raw))
            self.assertEqual(self.check(cache_path=path, fetch_index=offline)['status'], 'offline')

    def test_rate_limit_cooldown_persists_across_checks_then_retries(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'index.json'
            calls = []
            def limited(url):
                calls.append(url)
                raise HTTPError(url, 429, 'limited', {'Retry-After': '120'}, None)
            self.assertEqual(self.check(cache_path=path, fetch_index=limited)['status'], 'rate-limited')
            self.assertEqual(len(calls), 2)
            self.now += 119
            self.assertEqual(self.check(cache_path=path, fetch_index=limited)['status'], 'rate-limited')
            self.assertEqual(len(calls), 2)
            self.now += 2
            self.assertEqual(self.check(cache_path=path)['status'], 'available')

    def test_cached_current_version_does_not_hide_network_failure_after_ttl(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'index.json'
            self.payload['version'] = '0.5.3'
            self.assertEqual(self.check(cache_path=path)['status'], 'up-to-date')
            self.now += 700
            def offline(_):
                raise URLError('offline')
            self.assertEqual(self.check(cache_path=path, fetch_index=offline)['status'], 'offline')

    def test_rollback_does_not_replace_newer_verified_cache(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'index.json'
            self.check(cache_path=path)
            self.now += 700
            self.payload['version'] = '0.5.2'
            self.assertEqual(self.check(cache_path=path)['version'], '0.5.4')

    def test_mirror_corruption_falls_back_with_same_digest_and_cleans_partials(self):
        offer = self.check()
        calls = []
        def fetch(url):
            calls.append(url)
            return BytesIO(b'x' if len(calls) == 1 else self.data)
        with TemporaryDirectory() as directory:
            path = download_app_update(offer, Path(directory), lambda _: None, open_asset=fetch)
            self.assertEqual(path.read_bytes(), self.data)
            self.assertEqual(len(calls), 2)
            self.assertTrue(calls[0].startswith('https://6700.susukele.com/releases/v0.5.4/'))
            self.assertTrue(calls[1].startswith('https://github.com/'))
            self.assertEqual(list(Path(directory).iterdir()), [path])
            with self.assertRaises(ValueError):
                download_app_update(offer, Path(directory), lambda _: None, open_asset=lambda _: BytesIO(b'bad'))
            self.assertEqual(path.read_bytes(), self.data)
            self.assertEqual(list(Path(directory).iterdir()), [path])

    def test_redirects_reject_credentials_ports_and_unknown_hosts(self):
        from urllib.request import Request
        handler = self.module._ReleaseAssetRedirects()
        for url in ('http://github.com/a', 'https://evil.invalid/a', 'https://u@github.com/a', 'https://github.com:444/a'):
            self.assertIsNone(handler.redirect_request(Request('https://github.com/a'), None, 302, '', {}, url))

    def test_read_only_cache_does_not_block_a_valid_update(self):
        from unittest.mock import patch
        with TemporaryDirectory() as directory, patch.object(Path, 'mkdir', side_effect=PermissionError('read only')):
            self.assertEqual(self.check(cache_path=Path(directory)/'index.json')['status'], 'available')

    def test_malformed_cache_and_future_timestamp_cannot_suppress_fetch(self):
        import json
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'index.json'
            for raw in ('[]', '{bad', json.dumps({'document': self.document(),
                                                'checked_at': self.now + 100, 'retry_at': self.now + 10000})):
                path.write_text(raw)
                calls = []
                def fetch(url):
                    calls.append(url)
                    return self.document()
                self.assertEqual(self.check(cache_path=path, fetch_index=fetch)['status'], 'available')
                self.assertEqual(len(calls), 1)

    def test_site_publisher_requires_both_verified_archives_before_replacing_index(self):
        import json
        import importlib.util
        from unittest.mock import patch
        script = Path(__file__).resolve().parents[1] / 'scripts/publish_app_update_index.py'
        spec = importlib.util.spec_from_file_location('publish_index_test', script)
        publisher = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(publisher)
        self.now = __import__('time').time()
        self.payload.update(issued_at=int(self.now)-60, expires_at=int(self.now)+86400)
        with TemporaryDirectory() as directory, patch.object(hashlib, 'file_digest', None, create=True):
            site = Path(directory)
            index = site/'candidate.json'
            index.write_text(json.dumps(self.document()))
            release_dir = site/'releases/v0.5.4'
            release_dir.mkdir(parents=True)
            mac = release_dir/'Powerful6700-0.5.4-macOS-arm64.zip'
            windows = release_dir/'Powerful6700-0.5.4-Windows-x64.zip'
            mac.write_bytes(self.data)
            with self.assertRaises(FileNotFoundError):
                publisher.publish(index, site)
            self.assertFalse((site/'updates/Powerful6700-update.json').exists())
            windows.write_bytes(b'bad')
            with self.assertRaises(ValueError):
                publisher.publish(index, site)
            windows.write_bytes(self.data)
            target = publisher.publish(index, site)
            self.assertEqual(target.read_bytes(), index.read_bytes())
            original = target.read_bytes()
            windows.write_bytes(b'bad')
            with self.assertRaises(ValueError):
                publisher.publish(index, site)
            self.assertEqual(target.read_bytes(), original)
