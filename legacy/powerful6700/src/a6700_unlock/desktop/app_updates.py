"""Check the latest published Powerful6700 desktop release without installing it."""
from __future__ import annotations

import base64
import binascii
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import platform
import re
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .. import __version__

_REPOSITORY = 'xyzhangxin/sony-a6700-powerful'
_LATEST_RELEASE = f'https://api.github.com/repos/{_REPOSITORY}/releases/latest'
_VERSION = r'(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})'
_LOCAL_VERSION = re.compile(_VERSION + r'(\.dev[0-9]+)?')
_RELEASE_TAG = re.compile('v' + _VERSION)
_MAX_RESPONSE_BYTES = 1024 * 1024
_MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
_DIGEST = re.compile(r'sha256:([0-9a-f]{64})')
_MIRROR = 'https://6700.susukele.com'
_INDEX_NAME = 'Powerful6700-update.json'
_INDEX_URLS = (_MIRROR + '/updates/' + _INDEX_NAME,
               f'https://github.com/{_REPOSITORY}/releases/latest/download/{_INDEX_NAME}')
_PUBLIC_KEY = 'QJ7yie3xdBnI6byKw3Fsgb6lRcMeT1Bv8AXsHLkgxPU='
_INDEX_DOMAIN = b'Powerful6700.AppUpdateIndex/v1\n'
_CACHE_SECONDS = 600
_DOWNLOAD_HOSTS = {'6700.susukele.com', 'github.com', 'objects.githubusercontent.com', 'release-assets.githubusercontent.com'}


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # The application queries exactly one public API endpoint.
        return None


def _fetch_latest():
    request = Request(_LATEST_RELEASE, headers={
        'Accept': 'application/vnd.github+json',
        'User-Agent': f'Powerful6700/{__version__}',
    })
    with build_opener(_NoRedirects()).open(request, timeout=8) as response:
        body = response.read(_MAX_RESPONSE_BYTES + 1)
    if len(body) > _MAX_RESPONSE_BYTES:
        raise ValueError('GitHub release response exceeds the size limit')
    return json.loads(body)


def _asset_platform(system, machine):
    architecture = machine.lower()
    if system == 'darwin' and architecture == 'arm64':
        return 'macOS-arm64'
    if system == 'win32' and architecture in ('amd64', 'x86_64'):
        return 'Windows-x64'
    return None


def _check_legacy_release(current_version=__version__, *, system=None, machine=None, fetch=None):
    """Return a desktop update status and, when available, a fixed GitHub page URL."""
    local = _LOCAL_VERSION.fullmatch(current_version)
    target = _asset_platform(system or sys.platform, machine or platform.machine())
    if local is None or target is None:
        return {'status': 'unavailable'}
    try:
        release = (fetch or _fetch_latest)()
    except HTTPError as exc:
        return {'status': 'rate-limited' if exc.code in (403, 429) else 'unavailable'}
    except (URLError, OSError, HTTPException):
        return {'status': 'offline'}
    except ValueError:
        return {'status': 'unavailable'}
    if not isinstance(release, dict) or release.get('draft') is not False or release.get('prerelease') is not False:
        return {'status': 'unavailable'}
    tag = release.get('tag_name')
    latest = _RELEASE_TAG.fullmatch(tag) if isinstance(tag, str) else None
    if latest is None:
        return {'status': 'unavailable'}
    current_tuple = tuple(int(part) for part in local.groups()[:3])
    latest_tuple = tuple(int(part) for part in latest.groups())
    if latest_tuple < current_tuple or (latest_tuple == current_tuple and local.group(4) is None):
        return {'status': 'up-to-date'}
    version = tag[1:]
    assets = release.get('assets')
    filename = f'Powerful6700-{version}-{target}.zip'
    if not isinstance(assets, list):
        return {'status': 'unavailable'}
    matches = [asset for asset in assets if isinstance(asset, dict) and asset.get('name') == filename]
    if len(matches) != 1 or matches[0].get('state') != 'uploaded':
        return {'status': 'unavailable'}
    asset = matches[0]
    size = asset.get('size')
    digest = asset.get('digest')
    sha = _DIGEST.fullmatch(digest) if isinstance(digest, str) else None
    if type(size) is not int or not 0 < size <= _MAX_DOWNLOAD_BYTES or sha is None:
        return {'status': 'unavailable'}
    offer = {'status': 'available', 'version': version, 'filename': filename,
             'size': size, 'sha256': sha[1]}
    if target == 'macOS-arm64':
        signatures = [item for item in assets if isinstance(item, dict)
                      and item.get('name') == filename + '.ed25519'
                      and item.get('state') == 'uploaded' and item.get('size') == 64]
        if len(signatures) == 1:
            offer['installable'] = True
    return offer


class _ReleaseAssetRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        destination = urlsplit(newurl)
        if (destination.scheme != 'https' or destination.hostname not in _DOWNLOAD_HOSTS
                or destination.username or destination.password or destination.port not in (None, 443)):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_asset(url):
    request = Request(url, headers={'Accept': 'application/octet-stream',
                                    'User-Agent': f'Powerful6700/{__version__}'})
    return build_opener(_ReleaseAssetRedirects()).open(request, timeout=20)


def _download_one(offer, directory: Path, progress, *, open_asset=None, mirror=False):
    """Stage a verified release ZIP without following an arbitrary URL or replacing an app."""
    tag = f"v{offer['version']}"
    name = offer['filename']
    if _RELEASE_TAG.fullmatch(tag) is None or name not in (
        f"Powerful6700-{offer['version']}-macOS-arm64.zip",
        f"Powerful6700-{offer['version']}-Windows-x64.zip",
    ):
        raise ValueError('Invalid application update metadata')
    expected = offer['size']
    if type(expected) is not int or not 0 < expected <= _MAX_DOWNLOAD_BYTES or _DIGEST.fullmatch('sha256:' + offer['sha256']) is None:
        raise ValueError('Missing application update size or digest')
    url = (_MIRROR + f'/releases/{tag}/{name}' if mirror else
           f'https://github.com/{_REPOSITORY}/releases/download/{tag}/{name}')
    directory.mkdir(parents=True, exist_ok=True)
    partial = None
    try:
        total = 0
        digest = hashlib.sha256()
        previous = -1
        with (open_asset or _open_asset)(url) as response, tempfile.NamedTemporaryFile(
            mode='wb', dir=directory, prefix='.download-', suffix='.part', delete=False,
        ) as output:
            partial = Path(output.name)
            while chunk := response.read(512 * 1024):
                total += len(chunk)
                if total > expected:
                    raise ValueError('Application update is larger than the published size')
                digest.update(chunk)
                output.write(chunk)
                percent = min(99, (100 * total) // expected)
                if percent != previous:
                    progress(percent)
                    previous = percent
        if total != expected or digest.hexdigest() != offer['sha256']:
            raise ValueError('Application update size or digest does not match')
        target = directory / name
        os.replace(partial, target)
        return target
    finally:
        if partial is not None:
            partial.unlink(missing_ok=True)


def download_app_update(offer, directory: Path, progress, *, open_asset=None):
    """Try the official mirror, then GitHub; both must match the offered digest."""
    if offer.get('signed_index'):
        try:
            return _download_one(offer, directory, progress, open_asset=open_asset, mirror=True)
        except (OSError, URLError, HTTPException, ValueError):
            pass
    return _download_one(offer, directory, progress, open_asset=open_asset)


def download_install_signature(offer, archive: Path, *, open_asset=None):
    """Fetch the detached signature. The native installer authenticates it."""
    tag = f"v{offer['version']}"
    if (offer.get('installable') is not True or _RELEASE_TAG.fullmatch(tag) is None
            or archive.name != f"Powerful6700-{offer['version']}-macOS-arm64.zip"):
        raise ValueError('Invalid Mac update signature asset')
    name = archive.name + '.ed25519'
    url = f'https://github.com/{_REPOSITORY}/releases/download/{tag}/{name}'
    if offer.get('signed_index'):
        signature = _signature_bytes(offer.get('install_signature'))
    else:
        with (open_asset or _open_asset)(url) as response:
            signature = response.read(65)
    if len(signature) != 64:
        raise ValueError('Invalid Ed25519 signature length')
    with tempfile.NamedTemporaryFile(dir=archive.parent, prefix='.signature-', delete=False) as stream:
        path = Path(stream.name)
        try:
            stream.write(signature)
            stream.close()
            os.replace(path, archive.with_name(name))
        finally:
            path.unlink(missing_ok=True)


def index_signing_bytes(payload):
    """Versioned, domain-separated canonical JSON; shared by the release signer."""
    return _INDEX_DOMAIN + json.dumps(payload, sort_keys=True, separators=(',', ':'),
                                      ensure_ascii=True, allow_nan=False).encode('ascii')


def _signature_bytes(value):
    if not isinstance(value, str):
        raise ValueError('Missing update signature')
    try:
        signature = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError('Invalid update signature') from exc
    if len(signature) != 64:
        raise ValueError('Invalid update signature length')
    return signature


def verify_update_index(document, now=None):
    """Authenticate both platforms before interpreting any download metadata."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    now = time.time() if now is None else now
    if not isinstance(document, dict) or set(document) != {'payload', 'signature'}:
        raise ValueError('Invalid update index envelope')
    payload = document['payload']
    if not isinstance(payload, dict):
        raise ValueError('Invalid update index payload')
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(_PUBLIC_KEY)).verify(
            _signature_bytes(document['signature']), index_signing_bytes(payload))
    except (InvalidSignature, TypeError) as exc:
        raise ValueError('Update index signature verification failed') from exc
    if set(payload) != {'schema', 'version', 'issued_at', 'expires_at', 'assets'} or type(payload['schema']) is not int or payload['schema'] != 1:
        raise ValueError('Unsupported update index schema')
    version = payload['version']
    if not isinstance(version, str) or _RELEASE_TAG.fullmatch('v' + version) is None:
        raise ValueError('Invalid update version')
    issued, expires = payload['issued_at'], payload['expires_at']
    if (type(issued) is not int or type(expires) is not int or issued > now + 300
            or not issued < expires <= issued + 366 * 86400 or expires <= now):
        raise ValueError('Update index is expired or has invalid dates')
    assets = payload['assets']
    if not isinstance(assets, dict) or set(assets) != {'macOS-arm64', 'Windows-x64'}:
        raise ValueError('Missing update platform')
    for target, asset in assets.items():
        fields = {'size', 'sha256'} | ({'install_signature'} if target == 'macOS-arm64' else set())
        if not isinstance(asset, dict) or set(asset) != fields:
            raise ValueError('Invalid update asset')
        if (type(asset['size']) is not int or not 0 < asset['size'] <= _MAX_DOWNLOAD_BYTES
                or not isinstance(asset['sha256'], str)
                or _DIGEST.fullmatch('sha256:' + asset['sha256']) is None):
            raise ValueError('Invalid update asset size or digest')
        if target == 'macOS-arm64':
            _signature_bytes(asset['install_signature'])
    return payload


def _fetch_index(url):
    request = Request(url, headers={'Accept': 'application/json',
                                    'User-Agent': f'Powerful6700/{__version__}'})
    with build_opener(_ReleaseAssetRedirects()).open(request, timeout=8) as response:
        body = response.read(_MAX_RESPONSE_BYTES + 1)
    if len(body) > _MAX_RESPONSE_BYTES:
        raise ValueError('Update index exceeds size limit')
    return json.loads(body)


def _load_cache(path):
    if path is None:
        return {}
    try:
        with path.open('rb') as stream:
            raw = stream.read(_MAX_RESPONSE_BYTES + 1)
        result = json.loads(raw) if len(raw) <= _MAX_RESPONSE_BYTES else {}
        return result if isinstance(result, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_cache(path, data):
    if path is None:
        return
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.update-cache-', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps(data, separators=(',', ':')).encode())
        os.replace(temporary, path)
    except OSError:
        # A read-only cache must not prevent checking or downloading updates.
        pass
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def _index_offer(payload, local, target):
    latest = tuple(map(int, payload['version'].split('.')))
    current = tuple(map(int, local.groups()[:3]))
    if latest < current or (latest == current and local.group(4) is None):
        return {'status': 'up-to-date'}
    asset = payload['assets'][target]
    offer = dict(status='available', version=payload['version'],
                 filename=f"Powerful6700-{payload['version']}-{target}.zip",
                 size=asset['size'], sha256=asset['sha256'], signed_index=True)
    if target == 'macOS-arm64':
        offer.update(installable=True, install_signature=asset['install_signature'])
    return offer


def check_app_update(current_version=__version__, *, system=None, machine=None, fetch=None,
                     fetch_index=None, cache_path=None, now=None):
    """Check signed static indexes without the rate-limited anonymous GitHub API.

    `fetch` retains the old release parser for compatibility tests only. Desktop
    production callers always use the signed path; no unsigned network fallback.
    """
    if fetch is not None:
        return _check_legacy_release(current_version, system=system, machine=machine, fetch=fetch)
    local = _LOCAL_VERSION.fullmatch(current_version)
    target = _asset_platform(system or sys.platform, machine or platform.machine())
    if local is None or target is None:
        return {'status': 'unavailable'}
    now = time.time() if now is None else now
    path = Path(cache_path) if cache_path is not None else None
    cache = _load_cache(path)
    cached = None
    try:
        cached = verify_update_index(cache.get('document'), now)
    except (ValueError, TypeError):
        pass
    checked = cache.get('checked_at')
    if cached and type(checked) in (int, float) and 0 <= now - checked < _CACHE_SECONDS:
        return _index_offer(cached, local, target)
    retry_at = cache.get('retry_at')
    if type(retry_at) in (int, float) and 0 < retry_at - now <= 3600:
        if cached:
            offer = _index_offer(cached, local, target)
            if offer['status'] == 'available':
                return offer
        status = cache.get('failure')
        return {'status': status if status in ('offline', 'unavailable', 'rate-limited') else 'unavailable'}
    failures, delay = [], 60
    for url in _INDEX_URLS:
        try:
            document = (fetch_index or _fetch_index)(url)
            payload = verify_update_index(document, now)
            if cached and tuple(map(int, payload['version'].split('.'))) < tuple(map(int, cached['version'].split('.'))):
                raise ValueError('Update index rollback rejected')
        except HTTPError as exc:
            failures.append('rate-limited' if exc.code in (403, 429) else 'unavailable')
            if exc.code in (403, 429):
                try:
                    delay = max(delay, min(3600, max(60, int(exc.headers.get('Retry-After', '600')))))
                except (ValueError, TypeError, AttributeError):
                    delay = max(delay, 600)
        except (URLError, OSError, HTTPException):
            failures.append('offline')
        except (ValueError, TypeError):
            failures.append('unavailable')
        else:
            _save_cache(path, {'document': document, 'checked_at': now})
            return _index_offer(payload, local, target)
    status = 'rate-limited' if 'rate-limited' in failures else ('offline' if 'offline' in failures else 'unavailable')
    _save_cache(path, {'document': cache.get('document') if cached else None,
                       'checked_at': checked if cached else None,
                       'retry_at': now + delay, 'failure': status})
    if cached:
        offer = _index_offer(cached, local, target)
        if offer['status'] == 'available':
            return offer
    return {'status': status}
