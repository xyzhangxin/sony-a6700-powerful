"""Read-only online update checks over the signed local cache.

Production URLs are HTTPS and redirects are host-reviewed. Tests inject a
transport; no update check authenticates or writes to a camera.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from http.client import HTTPException
import urllib.error
import urllib.request

from . import __version__
from .package_updates import (
    CHANNELS, MAX_ADAPTER_BYTES, MAX_AUDIO_BUNDLE_BYTES, MAX_ENVELOPE, LocalUpdateCache,
    UpdateError, verify_index_envelope)

API_BASE = "https://powerful6700-api.susukele.com"
_DOWNLOAD_HOSTS = {"powerful6700-api.susukele.com", "github.com", "objects.githubusercontent.com",
                   "release-assets.githubusercontent.com"}


class UpdateNetworkError(OSError):
    pass


@dataclass
class HttpResponse:
    status: int
    headers: dict
    body: bytes


def _redirect_url(url):
    from urllib.parse import urlsplit
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname not in _DOWNLOAD_HOSTS
            or parsed.username or parsed.password or not parsed.path):
        raise UpdateError("更新重定向目标未经审查")
    return url


class ReviewedRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _redirect_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class UrllibTransport:
    def __init__(self, api_base=API_BASE):
        from urllib.parse import urlsplit
        parsed = urlsplit(api_base)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                or parsed.password or parsed.query or parsed.fragment):
            raise ValueError("更新服务地址必须使用无凭据的 HTTPS URL")
        self.api_base = api_base.rstrip("/")
        self.opener = urllib.request.build_opener(ReviewedRedirectHandler())

    def get(self, url, *, headers, max_bytes, timeout):
        request = urllib.request.Request(url, headers=headers)
        try:
            with self.opener.open(request, timeout=timeout) as response:
                body = response.read(max_bytes + 1)
                if len(body) > max_bytes:
                    raise UpdateError("更新响应超过大小上限")
                return HttpResponse(response.status, dict(response.headers.items()), body)
        except urllib.error.HTTPError as exc:
            with exc:
                try:
                    body = exc.read(4096)
                except (HTTPException, urllib.error.URLError, TimeoutError, OSError) as cause:
                    raise UpdateNetworkError("更新连接失败") from cause
            return HttpResponse(exc.code, dict((exc.headers or {}).items()), body)
        except (urllib.error.URLError, TimeoutError, OSError, HTTPException) as exc:
            raise UpdateNetworkError("更新连接失败") from exc


class UpdateClient:
    def __init__(self, cache, trusted_keys, *, transport=None, api_base=API_BASE):
        if not isinstance(cache, LocalUpdateCache):
            raise TypeError("cache must be LocalUpdateCache")
        self.cache = cache
        self.trusted_keys = trusted_keys
        self.transport = transport or UrllibTransport(api_base)
        self.api_base = api_base.rstrip("/")

    def _headers(self, channel, now):
        headers = {"User-Agent": "Powerful6700/" + __version__,
                   "Accept": "application/json"}
        etag = self.cache.cached_etag(channel)
        if etag:
            # A matching index alone cannot prove its attachments still exist.
            # Omit the validator when cleanup/quarantine removed an artifact so
            # a full signed response can restore the exact missing bytes.
            cached = self._cached(channel, now)
            if (cached["cache_status"] != "unavailable"
                    and cached["audio_cache_status"] != "unavailable"):
                headers["If-None-Match"] = etag
        return headers

    def _cached(self, channel, now):
        result = {}
        try:
            active = self.cache.active_adapter_set(channel, self.trusted_keys, now,
                                                   for_write=False)
            result.update(sequence=active["sequence"], cache_status=active["status"])
        except UpdateError:
            result.update(cache_status="unavailable")
        try:
            audio = self.cache.active_audio_bundles(channel, self.trusted_keys, now,
                                                    for_write=False)
            result.update(audio_cache_status=audio["status"],
                          audio_bundles=len(audio["bundles"]))
        except UpdateError:
            result.update(audio_cache_status="unavailable")
        return result

    def _status(self, status, channel, now, **extra):
        return dict(status=status, **self._cached(channel, now), **extra)

    def check(self, channel, now):
        if channel not in CHANNELS:
            raise ValueError("未知更新通道")
        url = self.api_base + "/v1/updates/" + channel + "/index.json"
        try:
            headers = self._headers(channel, now)
            response = self.transport.get(url, headers=headers,
                                          max_bytes=MAX_ENVELOPE, timeout=15)
        except UpdateNetworkError:
            return self._status("offline", channel, now)
        except UpdateError as exc:
            return self._status("rejected", channel, now, error=str(exc))
        if response.status == 304:
            if not headers.get("If-None-Match"):
                return self._status("rejected", channel, now, error="304_without_matching_cache")
            cached = self._cached(channel, now)
            if (cached["cache_status"] == "unavailable"
                    or cached["audio_cache_status"] == "unavailable"):
                return dict(status="rejected", **cached, error="304_without_usable_cache")
            return dict(status="not-modified", **cached)
        if response.status in (404, 503):
            return self._status("unavailable", channel, now)
        if response.status != 200:
            return self._status("http-error", channel, now, http_status=response.status)
        try:
            index = verify_index_envelope(response.body, self.trusted_keys, channel, now)
            artifact_bytes = {}
            for artifact in index["artifacts"]:
                if artifact["kind"] not in ("adapter-set", "audio-bundle"):
                    continue
                maximum = (MAX_AUDIO_BUNDLE_BYTES if artifact["kind"] == "audio-bundle"
                           else MAX_ADAPTER_BYTES)
                download = self.transport.get(artifact["url"], headers={
                    "User-Agent": "Powerful6700/" + __version__,
                    "Accept": "application/octet-stream"},
                    max_bytes=maximum, timeout=20)
                if download.status != 200:
                    return self._status("artifact-unavailable", channel, now,
                                        http_status=download.status)
                artifact_bytes[artifact["id"]] = download.body
            result = self.cache.activate_index(index, self.trusted_keys, now, artifact_bytes)
        except UpdateNetworkError:
            return self._status("offline", channel, now)
        except UpdateError as exc:
            return self._status("rejected", channel, now, error=str(exc))
        return self._status(result["status"], channel, now)


def envelope_etag(raw):
    """ETag used by the Worker: quoted SHA-256 of exact envelope bytes."""
    return '"' + hashlib.sha256(raw).hexdigest() + '"'
