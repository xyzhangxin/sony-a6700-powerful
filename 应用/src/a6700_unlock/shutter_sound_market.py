"""Shared community shutter-sound marketplace client, cache, and ownership store.

All downloaded community audio is strictly data-only PCM WAV validated by
SHA-256 and RIFF/PCM parameters before previewing or entering the local
user-confirmed camera import flow. Network failures never block local sounds
or camera transactions.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
from threading import RLock
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from .audio_packages import (
    AudioPackageError,
    MAX_WAV_BYTES,
    inspect_pcm_wav,
    normalize_camera_clip,
)
from .custom_sound_slots import encode_slot_name
from .feedback import API_BASE
from .host_io import (
    default_state_dir,
    default_user_cache_root,
    exclusive_lock,
    is_directory_writable,
)

SHARE_CONSENT_VERSION = "shutter-sound-share-v1"
ALLOWED_LICENSES = ("CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "MIT", "Apache-2.0")
ALLOWED_SORTS = ("popular", "recent", "favorites")
MAX_COMMUNITY_WAV_BYTES = 131072
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
REQUEST_TIMEOUT_SECONDS = 12

BUILTIN_SOUND_IDS = frozenset({
    "336BFC4B-BBDB-4285-ADDF-353B4D2223F9",
    "9A2DB6E8-7A5F-4D5B-B57E-71323E52122A",
    "D0C80002-0000-4000-8000-000000000002",
    "1C5A4886-53D4-4B3A-BEB2-31025EC74BB0",
    "demo-0",
    "demo-1",
    "demo-2",
})

_UUID4_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}\Z")

_ERROR_MESSAGES = {
    "duplicate_audio": "市场中已存在完全相同的快门声音频，无需重复上传。",
    "sound_conflict": "该声音编号已存在冲突，请重新尝试上传。",
    "sound_unavailable": "该声音已下架或删除，暂不可用。",
    "shutter_sounds_paused": "社区快门声上传功能暂未开放，请稍后再试。",
    "daily_budget_exceeded": "今日社区上传配额已满，请明天再试。",
    "rate_limited": "请求过于频繁，请稍后再试。",
    "invalid_title": "名称格式不支持相机槽位命名（支持中英文、数字、空格及 ._-，不能以 . 开头或含 ..）。",
    "unsupported_wav_format": "仅支持 24000 Hz / 16 位单声道 PCM WAV 音频。",
    "wav_duration_exceeded": "音频时长超过 2 秒，请先裁剪后再上传。",
    "silent_wav": "音频为静音片段，请更换有效音频后再上传。",
    "invalid_wav": "音频文件格式无效，无法上传。",
    "not_found": "未找到该快门声，可能已被删除或下架。",
}


class ShutterSoundMarketError(ValueError):
    """Domain error with localized Chinese explanation for marketplace actions."""

    def __init__(self, message: str, *, code: str = "market_error", status: int | None = None):
        super().__init__(message)
        self.code = code
        self.status = status


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _resolve_api_base(api_base: str | None) -> str:
    candidate = (api_base or os.environ.get("POWERFUL6700_API_BASE") or API_BASE).strip().rstrip("/")
    parsed = urllib.parse.urlparse(candidate)
    if parsed.scheme == "https" and parsed.netloc:
        return candidate
    if parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost"):
        return candidate
    raise ShutterSoundMarketError("市场服务地址配置无效。", code="invalid_api_base")


def _validate_target_sound_id(sound_id: object) -> str:
    if not isinstance(sound_id, str) or (
        sound_id not in BUILTIN_SOUND_IDS and not _UUID4_RE.fullmatch(sound_id)
    ):
        raise ShutterSoundMarketError("声音 ID 无效。", code="invalid_sound_id")
    return sound_id


def _validate_community_sound_id(sound_id: object) -> str:
    if not isinstance(sound_id, str) or not _UUID4_RE.fullmatch(sound_id):
        raise ShutterSoundMarketError("社区声音 ID 无效。", code="invalid_sound_id")
    return sound_id


def _clean_tags(tags) -> list[str]:
    if tags is None:
        return []
    if isinstance(tags, str):
        raw = [part.strip() for part in re.split(r"[,，、\s]+", tags) if part.strip()]
    elif isinstance(tags, (list, tuple)):
        raw = [str(item).strip() for item in tags if str(item).strip()]
    else:
        raise ShutterSoundMarketError("标签格式无效。", code="invalid_tags")
    if len(raw) > 5:
        raise ShutterSoundMarketError("最多只能填写 5 个标签。", code="invalid_tags")
    seen = set()
    cleaned = []
    for tag in raw:
        if len(tag) > 20:
            raise ShutterSoundMarketError("单个标签不能超过 20 个字符。", code="invalid_tags")
        key = tag.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(tag)
    return cleaned


def _extract_error(payload: bytes, status: int) -> tuple[str, str]:
    code = f"http_{status}"
    try:
        parsed = json.loads(payload.decode("utf-8"))
        if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict):
            raw_code = parsed["error"].get("code")
            if isinstance(raw_code, str) and raw_code:
                code = raw_code
    except (UnicodeDecodeError, json.JSONDecodeError):
        pass
    if code in _ERROR_MESSAGES:
        return code, _ERROR_MESSAGES[code]
    if status == 429:
        return code, _ERROR_MESSAGES["rate_limited"]
    if status >= 500:
        return code, "云端服务暂时不可用，请稍后再试。"
    return code, f"请求未完成（{code}）。"


class ShutterSoundMarketClient:
    """Thread-safe shared marketplace client backed by a local state & WAV cache."""

    def __init__(self, state_dir=None, *, api_base: str | None = None, opener=None, timeout: float = REQUEST_TIMEOUT_SECONDS):
        root = Path(state_dir) if state_dir is not None else default_state_dir()
        if state_dir is None and sys.platform == "win32":
            if not is_directory_writable(root) or not is_directory_writable(root / "shutter-sound-cache"):
                root = default_user_cache_root() / "shutter-sound-market"
        self.directory = root
        self.state_path = self.directory / "shutter-sound-market.json"
        self.lock_path = self.directory / "shutter-sound-market.lock"
        self.cache_dir = self.directory / "shutter-sound-cache"
        self.api_base = _resolve_api_base(api_base)
        self.opener = opener or urllib.request.build_opener(_NoRedirects()).open
        self.timeout = timeout
        self._lock = RLock()

    def _default_state(self) -> dict:
        return {
            "schema_version": 1,
            "installation_id": self._inherit_installation_id() or str(uuid.uuid4()),
            "uploaded": {},
            "cached_catalog": None,
        }

    def _inherit_installation_id(self) -> str | None:
        usage_path = self.directory / "usage.json"
        try:
            attrs = usage_path.lstat()
            if not stat.S_ISREG(attrs.st_mode) or attrs.st_size > 256 * 1024:
                return None
            saved = json.loads(usage_path.read_text(encoding="utf-8"))
            candidate = saved.get("installation_id")
            if isinstance(candidate, str) and _UUID4_RE.fullmatch(candidate):
                return candidate
        except (OSError, ValueError, TypeError):
            pass
        return None

    def _read_state(self) -> dict:
        try:
            attrs = self.state_path.lstat()
            if not stat.S_ISREG(attrs.st_mode) or attrs.st_size > 4 * 1024 * 1024:
                return self._default_state()
            saved = json.loads(self.state_path.read_text(encoding="utf-8"))
            if not isinstance(saved, dict) or saved.get("schema_version") != 1:
                return self._default_state()
            installation_id = saved.get("installation_id")
            if not isinstance(installation_id, str) or not _UUID4_RE.fullmatch(installation_id):
                installation_id = self._inherit_installation_id() or str(uuid.uuid4())
            uploaded = saved.get("uploaded")
            if not isinstance(uploaded, dict):
                uploaded = {}
            cached = saved.get("cached_catalog")
            if not isinstance(cached, dict):
                cached = None
            return {
                "schema_version": 1,
                "installation_id": installation_id,
                "uploaded": uploaded,
                "cached_catalog": cached,
            }
        except FileNotFoundError:
            return self._default_state()
        except (OSError, ValueError, TypeError):
            return self._default_state()

    def _write_state(self, state: dict) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        temp = self.directory / f"shutter-sound-market-{uuid.uuid4().hex}.tmp"
        try:
            with temp.open("x", encoding="utf-8") as stream:
                if sys.platform != "win32":
                    os.chmod(temp, 0o600)
                json.dump(state, stream, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self.state_path)
        finally:
            temp.unlink(missing_ok=True)

    @contextmanager
    def _state_tx(self, *, write: bool = False):
        with self._lock:
            self.directory.mkdir(parents=True, exist_ok=True)
            if self.lock_path.is_symlink():
                raise ShutterSoundMarketError("市场状态锁路径无效。", code="invalid_state_path")
            flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
            handle = os.open(self.lock_path, flags, 0o600)
            with os.fdopen(handle, "r+b") as stream, exclusive_lock(stream):
                state = self._read_state()
                created = not self.state_path.exists()
                yield state
                if write or created:
                    self._write_state(state)

    def _http_request(
        self,
        method: str,
        path: str,
        *,
        body: dict | None = None,
        headers: dict[str, str] | None = None,
        max_bytes: int = MAX_RESPONSE_BYTES,
    ) -> tuple[int, dict[str, str], bytes]:
        url = self.api_base + path
        req_headers = {"Accept": "application/json, audio/wav", "User-Agent": "Powerful6700-Market/1"}
        if headers:
            req_headers.update(headers)
        raw_body = None
        if body is not None:
            raw_body = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            req_headers["Content-Type"] = "application/json; charset=utf-8"
        request = urllib.request.Request(url, data=raw_body, headers=req_headers, method=method)
        try:
            with self.opener(request, timeout=self.timeout) as response:
                status = int(getattr(response, "status", 200))
                resp_headers = {k.lower(): v for k, v in response.headers.items()} if getattr(response, "headers", None) else {}
                data = response.read(max_bytes + 1)
                if len(data) > max_bytes:
                    raise ShutterSoundMarketError("云端响应体积超出限制。", code="response_too_large")
                return status, resp_headers, data
        except urllib.error.HTTPError as exc:
            err_body = b""
            try:
                err_body = exc.read(16384)
            except Exception:
                pass
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
            code, message = _extract_error(err_body, int(exc.code))
            raise ShutterSoundMarketError(message, code=code, status=int(exc.code)) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ShutterSoundMarketError("无法连接社区快门声服务，当前已切换离线视图。", code="network_unavailable") from exc

    def _annotate_items(self, items: list[dict], uploaded: dict) -> list[dict]:
        annotated = []
        for raw in items:
            if not isinstance(raw, dict) or not isinstance(raw.get("sound_id"), str):
                continue
            item = dict(raw)
            sid = item["sound_id"]
            item["owned"] = sid in uploaded
            if sid in uploaded and isinstance(uploaded[sid], dict):
                local_id = uploaded[sid].get("local_id")
                if isinstance(local_id, str) and local_id:
                    item["local_id"] = local_id
            annotated.append(item)
        return annotated

    def list_sounds(self, *, sort: str = "popular", limit: int = 100, offset: int = 0) -> dict:
        if sort not in ALLOWED_SORTS:
            raise ShutterSoundMarketError("排序方式无效。", code="invalid_sort")
        if type(limit) is not int or not (1 <= limit <= 100):
            raise ShutterSoundMarketError("分页数量无效。", code="invalid_limit")
        if type(offset) is not int or not (0 <= offset <= 5000):
            raise ShutterSoundMarketError("分页偏移无效。", code="invalid_offset")

        query = urllib.parse.urlencode({"sort": sort, "limit": limit, "offset": offset})
        try:
            status, _headers, data = self._http_request("GET", f"/v1/shutter-sounds?{query}")
            if status != 200:
                raise ShutterSoundMarketError("社区目录返回异常状态。", code=f"http_{status}", status=status)
            parsed = json.loads(data.decode("utf-8"))
            if not isinstance(parsed, dict) or not isinstance(parsed.get("items"), list):
                raise ShutterSoundMarketError("社区目录数据格式无效。", code="invalid_response")
            items = parsed["items"]
            builtin_stats = parsed.get("builtin_stats") if isinstance(parsed.get("builtin_stats"), dict) else {}
            total = int(parsed.get("total", len(items)))
        except (ShutterSoundMarketError, ValueError, UnicodeDecodeError) as exc:
            warning = str(exc)
            with self._state_tx(write=False) as state:
                uploaded = state["uploaded"]
                cached = state.get("cached_catalog")
                owned_ids = sorted(uploaded)
                if isinstance(cached, dict) and isinstance(cached.get("items"), list):
                    return {
                        "status": "cached",
                        "items": self._annotate_items(cached["items"], uploaded),
                        "builtin_stats": cached.get("builtin_stats") or {},
                        "total": int(cached.get("total", len(cached["items"]))),
                        "owned_ids": owned_ids,
                        "cached": True,
                        "warning": warning,
                    }
                return {
                    "status": "offline",
                    "items": [],
                    "builtin_stats": {},
                    "total": 0,
                    "owned_ids": owned_ids,
                    "cached": False,
                    "warning": warning,
                }

        with self._state_tx(write=True) as state:
            uploaded = state["uploaded"]
            state["cached_catalog"] = {
                "items": items,
                "builtin_stats": builtin_stats,
                "total": total,
                "fetched_at": int(time.time()),
            }
            annotated = self._annotate_items(items, uploaded)
            owned_ids = sorted(uploaded)
        return {
            "status": "ready",
            "items": annotated,
            "builtin_stats": builtin_stats,
            "total": total,
            "owned_ids": owned_ids,
            "cached": False,
        }

    def _cache_wav(self, sound_id: str, wav_bytes: bytes) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        dest = self.cache_dir / f"{sound_id}.wav"
        temp = self.cache_dir / f"{sound_id}-{uuid.uuid4().hex}.tmp"
        try:
            with temp.open("xb") as stream:
                if sys.platform != "win32":
                    os.chmod(temp, 0o600)
                stream.write(wav_bytes)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, dest)
        finally:
            temp.unlink(missing_ok=True)
        return dest

    def _read_cached_wav(self, sound_id: str, expected_sha256: str | None) -> tuple[Path, bytes, str] | None:
        dest = self.cache_dir / f"{sound_id}.wav"
        try:
            attrs = dest.lstat()
            if not stat.S_ISREG(attrs.st_mode) or attrs.st_size > MAX_COMMUNITY_WAV_BYTES:
                return None
            raw = dest.read_bytes()
            actual = hashlib.sha256(raw).hexdigest()
            if expected_sha256 and actual != expected_sha256:
                return None
            inspect_pcm_wav(raw, f"{sound_id}.wav")
            return dest, raw, actual
        except (OSError, AudioPackageError):
            return None

    def download_sound(self, sound_id: str, *, expected_sha256: str | None = None) -> dict:
        sound_id = _validate_community_sound_id(sound_id)
        if expected_sha256 is not None:
            if not isinstance(expected_sha256, str) or not _SHA256_RE.fullmatch(expected_sha256):
                raise ShutterSoundMarketError("音频校验摘要无效。", code="invalid_sha256")
        else:
            with self._state_tx(write=False) as state:
                cached = state.get("cached_catalog") or {}
                for row in cached.get("items", []):
                    if isinstance(row, dict) and row.get("sound_id") == sound_id and _SHA256_RE.fullmatch(str(row.get("wav_sha256", ""))):
                        expected_sha256 = row["wav_sha256"]
                        break

        cached_hit = self._read_cached_wav(sound_id, expected_sha256)
        if cached_hit is not None:
            path, raw, actual = cached_hit
            return {
                "status": "ready",
                "sound_id": sound_id,
                "path": str(path),
                "wav_sha256": actual,
                "wav_bytes": raw,
                "cached": True,
            }

        status, _headers, raw = self._http_request(
            "GET",
            f"/v1/shutter-sounds/{sound_id}/audio",
            max_bytes=MAX_COMMUNITY_WAV_BYTES,
        )
        if status != 200 or not raw:
            raise ShutterSoundMarketError("无法下载该快门声音频。", code=f"http_{status}", status=status)

        actual = hashlib.sha256(raw).hexdigest()
        if expected_sha256 and actual != expected_sha256:
            raise ShutterSoundMarketError("下载的音频哈希校验不一致，已拒绝使用。", code="digest_mismatch")
        try:
            inspect_pcm_wav(raw, f"{sound_id}.wav")
        except AudioPackageError as exc:
            raise ShutterSoundMarketError(f"下载的音频格式校验失败：{exc}", code="invalid_wav") from exc

        path = self._cache_wav(sound_id, raw)
        return {
            "status": "ready",
            "sound_id": sound_id,
            "path": str(path),
            "wav_sha256": actual,
            "wav_bytes": raw,
            "cached": False,
        }

    def upload_sound(
        self,
        *,
        path: str | Path | None = None,
        wav_bytes: bytes | None = None,
        title: str,
        description: str = "",
        author: str = "",
        tags=(),
        license: str = "CC0-1.0",
        local_id: str | None = None,
    ) -> dict:
        if (path is None) == (wav_bytes is None):
            raise ShutterSoundMarketError("请提供要上传的本地 WAV 音频。", code="invalid_wav")
        if path is not None:
            selected = Path(path)
            if selected.is_symlink() or not selected.is_file():
                raise ShutterSoundMarketError("音频路径必须是普通文件。", code="invalid_wav")
            if selected.stat().st_size > MAX_WAV_BYTES:
                raise ShutterSoundMarketError("音频文件超过大小限制。", code="invalid_wav")
            raw = selected.read_bytes()
        else:
            raw = wav_bytes

        if not isinstance(title, str) or not title.strip() or len(title.strip()) > 60:
            raise ShutterSoundMarketError("请输入 1～60 字的快门声名称。", code="invalid_title")
        clean_title = title.strip()
        try:
            encode_slot_name(clean_title)
        except ValueError as exc:
            raise ShutterSoundMarketError(str(exc), code="invalid_title") from exc

        clean_desc = description.strip() if isinstance(description, str) else ""
        if len(clean_desc) > 200:
            raise ShutterSoundMarketError("简介不能超过 200 字。", code="invalid_description")
        clean_author = author.strip() if isinstance(author, str) else ""
        if len(clean_author) > 40:
            raise ShutterSoundMarketError("作者昵称不能超过 40 字。", code="invalid_author")
        clean_tags = _clean_tags(tags)
        if license not in ALLOWED_LICENSES:
            raise ShutterSoundMarketError("请选择支持的共享许可协议。", code="invalid_license")

        try:
            canonical_wav = normalize_camera_clip(raw)
            inspected = inspect_pcm_wav(canonical_wav, clean_title)
        except AudioPackageError as exc:
            raise ShutterSoundMarketError(str(exc), code="invalid_wav") from exc
        if inspected["peak_amplitude"] <= 0:
            raise ShutterSoundMarketError(_ERROR_MESSAGES["silent_wav"], code="silent_wav")
        canonical_sha = inspected["sha256"]

        sound_id = str(uuid.uuid4())
        token = secrets.token_hex(32)

        with self._state_tx(write=True) as state:
            installation_id = state["installation_id"]
            duplicate_title = None
            for uploaded_entry in state.get("uploaded", {}).values():
                if isinstance(uploaded_entry, dict) and uploaded_entry.get("wav_sha256") == canonical_sha:
                    duplicate_title = str(uploaded_entry.get("title") or "").strip() or None
                    break
            if duplicate_title is None:
                cached = state.get("cached_catalog")
                if isinstance(cached, dict) and isinstance(cached.get("items"), list):
                    for cached_item in cached["items"]:
                        if isinstance(cached_item, dict) and cached_item.get("wav_sha256") == canonical_sha:
                            duplicate_title = str(cached_item.get("title") or "").strip() or None
                            break
            if duplicate_title is not None:
                raise ShutterSoundMarketError(
                    f"市场中已存在完全相同的快门声「{duplicate_title}」，无需重复上传。",
                    code="duplicate_audio",
                    status=409,
                )

        payload = {
            "schema_version": 1,
            "sound_id": sound_id,
            "installation_id": installation_id,
            "consent_version": SHARE_CONSENT_VERSION,
            "title": clean_title,
            "description": clean_desc,
            "author": clean_author,
            "tags": clean_tags,
            "license": license,
            "wav_base64": base64.b64encode(canonical_wav).decode("ascii"),
        }

        status, _headers, data = self._http_request(
            "POST",
            "/v1/shutter-sounds",
            body=payload,
            headers={"X-Delete-Token": token},
        )
        if status not in (200, 201):
            raise ShutterSoundMarketError("上传未完成。", code=f"http_{status}", status=status)
        item = json.loads(data.decode("utf-8"))
        if not isinstance(item, dict) or item.get("sound_id") != sound_id:
            raise ShutterSoundMarketError("云端返回的上传结果格式异常。", code="invalid_response")

        self._cache_wav(sound_id, canonical_wav)
        with self._state_tx(write=True) as state:
            state["uploaded"][sound_id] = {
                "delete_token": token,
                "title": item.get("title", clean_title),
                "author": item.get("author", clean_author or "匿名"),
                "description": item.get("description", clean_desc),
                "tags": item.get("tags", clean_tags),
                "license": item.get("license", license),
                "wav_sha256": item.get("wav_sha256", inspected["sha256"]),
                "created_at": item.get("created_at", int(time.time())),
                "local_id": local_id or "",
            }
            cached = state.get("cached_catalog")
            if isinstance(cached, dict) and isinstance(cached.get("items"), list):
                existing_items = [row for row in cached["items"] if row.get("sound_id") != sound_id]
                cached["items"] = [item] + existing_items
                cached["total"] = len(cached["items"])

        result_item = dict(item, owned=True)
        if local_id:
            result_item["local_id"] = local_id
        return {"status": "uploaded", "item": result_item}

    def delete_uploaded_sound(self, sound_id: str) -> dict:
        sound_id = _validate_community_sound_id(sound_id)
        with self._state_tx(write=False) as state:
            entry = state["uploaded"].get(sound_id)
        if not isinstance(entry, dict) or not isinstance(entry.get("delete_token"), str):
            raise ShutterSoundMarketError("仅可撤回当前设备上传的快门声。", code="not_owned")

        token = entry["delete_token"]
        try:
            self._http_request(
                "DELETE",
                f"/v1/shutter-sounds/{sound_id}",
                headers={"X-Delete-Token": token},
            )
        except ShutterSoundMarketError as exc:
            if exc.status != 404:
                raise

        with self._state_tx(write=True) as state:
            state["uploaded"].pop(sound_id, None)
            cached = state.get("cached_catalog")
            if isinstance(cached, dict) and isinstance(cached.get("items"), list):
                cached["items"] = [row for row in cached["items"] if row.get("sound_id") != sound_id]
                cached["total"] = max(0, int(cached.get("total", 1)) - 1)
        (self.cache_dir / f"{sound_id}.wav").unlink(missing_ok=True)
        return {"status": "deleted", "sound_id": sound_id}

    def set_favorite(self, sound_id: str, favorited: bool) -> dict:
        sound_id = _validate_target_sound_id(sound_id)
        if type(favorited) is not bool:
            raise ShutterSoundMarketError("收藏状态无效。", code="invalid_favorite")
        with self._state_tx(write=True) as state:
            installation_id = state["installation_id"]

        status, _headers, data = self._http_request(
            "PUT",
            f"/v1/shutter-sounds/{sound_id}/favorite",
            body={
                "schema_version": 1,
                "installation_id": installation_id,
                "favorited": favorited,
            },
        )
        if status != 200:
            raise ShutterSoundMarketError("收藏状态同步失败。", code=f"http_{status}", status=status)
        parsed = json.loads(data.decode("utf-8"))
        fav_count = int(parsed.get("favorite_count", 0))
        self._update_cached_counts(sound_id, favorite_count=fav_count)
        return {
            "status": "ok",
            "sound_id": sound_id,
            "favorited": bool(parsed.get("favorited", favorited)),
            "favorite_count": fav_count,
        }

    def record_install(self, sound_id: str, *, event_id: str | None = None) -> dict:
        sound_id = _validate_target_sound_id(sound_id)
        resolved_event = event_id if (isinstance(event_id, str) and _UUID4_RE.fullmatch(event_id)) else str(uuid.uuid4())
        with self._state_tx(write=True) as state:
            installation_id = state["installation_id"]

        status, _headers, data = self._http_request(
            "POST",
            f"/v1/shutter-sounds/{sound_id}/install",
            body={
                "schema_version": 1,
                "event_id": resolved_event,
                "installation_id": installation_id,
            },
        )
        if status not in (200, 201):
            raise ShutterSoundMarketError("安装次数上报失败。", code=f"http_{status}", status=status)
        parsed = json.loads(data.decode("utf-8"))
        install_count = int(parsed.get("install_count", 0))
        self._update_cached_counts(sound_id, install_count=install_count)
        return {
            "status": "ok",
            "sound_id": sound_id,
            "install_count": install_count,
            "counted": bool(parsed.get("counted", False)),
        }

    def _update_cached_counts(self, sound_id: str, *, install_count: int | None = None, favorite_count: int | None = None) -> None:
        with self._state_tx(write=True) as state:
            cached = state.get("cached_catalog")
            if not isinstance(cached, dict):
                return
            if sound_id in BUILTIN_SOUND_IDS:
                stats = cached.setdefault("builtin_stats", {})
                entry = stats.setdefault(sound_id, {"install_count": 0, "favorite_count": 0})
                if install_count is not None:
                    entry["install_count"] = install_count
                if favorite_count is not None:
                    entry["favorite_count"] = favorite_count
            elif isinstance(cached.get("items"), list):
                for row in cached["items"]:
                    if isinstance(row, dict) and row.get("sound_id") == sound_id:
                        if install_count is not None:
                            row["install_count"] = install_count
                        if favorite_count is not None:
                            row["favorite_count"] = favorite_count
                        break
