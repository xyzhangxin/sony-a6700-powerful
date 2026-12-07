import base64
import hashlib
import io
import json
import math
from pathlib import Path
import struct
import tempfile
import unittest
import urllib.error

from a6700_unlock.desktop.audio_market import handle_request
from a6700_unlock.desktop.protocol import decode_request
from a6700_unlock.shutter_sound_market import (
    BUILTIN_SOUND_IDS,
    ShutterSoundMarketClient,
    ShutterSoundMarketError,
)


def _make_wav(frames=2400, amplitude=6000, sample_rate=24000, channels=1):
    samples = [int(round(math.sin(i * 0.2) * amplitude)) for i in range(frames * channels)]
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    block = channels * 2
    return (
        b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE"
        + b"fmt " + struct.pack("<IHHIIHH", 16, 1, channels, sample_rate, sample_rate * block, block, 16)
        + b"data" + struct.pack("<I", len(pcm)) + pcm
    )


class _FakeResponse:
    def __init__(self, status: int, body: bytes, headers=None):
        self.status = status
        self._body = body
        self.headers = headers or {}

    def read(self, n=-1):
        return self._body if n < 0 else self._body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _FakeCloud:
    def __init__(self):
        self.sounds = {}
        self.blobs = {}
        self.tokens = {}
        self.favorites = {}
        self.installs = {}
        self.builtin = {sid: {"install_count": 0, "favorite_count": 0} for sid in BUILTIN_SOUND_IDS}
        self.offline = False

    def open(self, request, timeout=None):
        if self.offline:
            raise urllib.error.URLError("offline")
        method = request.get_method()
        url = request.full_url
        path = url.split("://", 1)[1].split("/", 1)[1]
        path = "/" + path
        base_path = path.split("?", 1)[0]
        headers = {k.lower(): v for k, v in request.header_items()}
        raw = request.data or b""

        if method == "GET" and base_path == "/v1/shutter-sounds":
            items = list(self.sounds.values())
            body = json.dumps({"items": items, "builtin_stats": self.builtin, "total": len(items)}).encode("utf-8")
            return _FakeResponse(200, body)

        if method == "POST" and base_path == "/v1/shutter-sounds":
            doc = json.loads(raw.decode("utf-8"))
            wav = base64.b64decode(doc["wav_base64"])
            sha = hashlib.sha256(wav).hexdigest()
            if any(row["wav_sha256"] == sha for row in self.sounds.values()):
                raise urllib.error.HTTPError(
                    url, 409, "Conflict", {}, io.BytesIO(json.dumps({"error": {"code": "duplicate_audio"}}).encode())
                )
            sid = doc["sound_id"]
            frames = max(1, (len(wav) - 44) // 2)
            item = {
                "sound_id": sid,
                "title": doc["title"],
                "description": doc.get("description", ""),
                "author": doc.get("author") or "匿名",
                "tags": doc.get("tags", []),
                "license": doc["license"],
                "wav_sha256": sha,
                "bytes": len(wav),
                "duration_ms": min(2000, max(1, round(frames * 1000 / 24000))),
                "sample_rate": 24000,
                "channels": 1,
                "bit_depth": 16,
                "install_count": 0,
                "favorite_count": 0,
                "created_at": 1765000000,
            }
            self.sounds[sid] = item
            self.blobs[sid] = wav
            self.tokens[sid] = headers.get("x-delete-token")
            return _FakeResponse(201, json.dumps(item).encode("utf-8"))

        if method == "GET" and base_path.startswith("/v1/shutter-sounds/") and base_path.endswith("/audio"):
            sid = base_path.split("/")[3]
            if sid not in self.blobs:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b'{"error":{"code":"not_found"}}'))
            return _FakeResponse(200, self.blobs[sid], {"Content-Type": "audio/wav"})

        if method == "DELETE" and base_path.startswith("/v1/shutter-sounds/"):
            sid = base_path.split("/")[3]
            if sid not in self.sounds or self.tokens.get(sid) != headers.get("x-delete-token"):
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b'{"error":{"code":"not_found"}}'))
            del self.sounds[sid]
            del self.blobs[sid]
            return _FakeResponse(204, b"")

        if method == "PUT" and base_path.endswith("/favorite"):
            sid = base_path.split("/")[3]
            doc = json.loads(raw.decode("utf-8"))
            inst = doc["installation_id"]
            fav = bool(doc["favorited"])
            bucket = self.favorites.setdefault(sid, set())
            if fav:
                bucket.add(inst)
            else:
                bucket.discard(inst)
            count = len(bucket)
            if sid in self.builtin:
                self.builtin[sid]["favorite_count"] = count
            elif sid in self.sounds:
                self.sounds[sid]["favorite_count"] = count
            return _FakeResponse(200, json.dumps({"sound_id": sid, "favorited": fav, "favorite_count": count}).encode())

        if method == "POST" and base_path.endswith("/install"):
            sid = base_path.split("/")[3]
            doc = json.loads(raw.decode("utf-8"))
            ev = doc["event_id"]
            seen = self.installs.setdefault(sid, set())
            counted = ev not in seen
            seen.add(ev)
            count = len(seen)
            if sid in self.builtin:
                self.builtin[sid]["install_count"] = count
            elif sid in self.sounds:
                self.sounds[sid]["install_count"] = count
            return _FakeResponse(201 if counted else 200, json.dumps({"sound_id": sid, "install_count": count, "counted": counted}).encode())

        raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b"{}"))


class ShutterSoundMarketTests(unittest.TestCase):
    def test_upload_list_download_favorite_install_and_delete(self):
        cloud = _FakeCloud()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav_file = root / "click.wav"
            wav_file.write_bytes(_make_wav())
            client = ShutterSoundMarketClient(state_dir=root / "state", api_base="https://api.example.test", opener=cloud.open)

            uploaded = client.upload_sound(
                path=wav_file,
                title="机械咔嚓",
                description="清脆机械感",
                author="测试摄影师",
                tags=["机械", "清脆"],
                license="CC0-1.0",
                local_id="local-1",
            )
            self.assertEqual(uploaded["status"], "uploaded")
            item = uploaded["item"]
            self.assertTrue(item["owned"])
            sid = item["sound_id"]

            # Duplicate upload rejected with friendly Chinese error
            with self.assertRaises(ShutterSoundMarketError) as ctx:
                client.upload_sound(path=wav_file, title="重复测试")
            self.assertEqual(ctx.exception.code, "duplicate_audio")

            # List marks owned item
            listed = client.list_sounds(sort="popular")
            self.assertEqual(listed["status"], "ready")
            self.assertEqual(len(listed["items"]), 1)
            self.assertTrue(listed["items"][0]["owned"])

            # Download hits cache and verifies SHA-256
            dl = client.download_sound(sid, expected_sha256=item["wav_sha256"])
            self.assertEqual(dl["status"], "ready")
            self.assertTrue(dl["cached"])
            self.assertTrue(Path(dl["path"]).is_file())

            # Tampered expected digest rejected on cache miss
            (client.cache_dir / f"{sid}.wav").unlink()
            with self.assertRaises(ShutterSoundMarketError) as bad:
                client.download_sound(sid, expected_sha256="0" * 64)
            self.assertEqual(bad.exception.code, "digest_mismatch")

            # Favorite & install counts sync for both community and built-in sounds
            fav = client.set_favorite(sid, True)
            self.assertEqual(fav["favorite_count"], 1)
            inst = client.record_install(sid)
            self.assertEqual(inst["install_count"], 1)

            builtin_id = "336BFC4B-BBDB-4285-ADDF-353B4D2223F9"
            self.assertEqual(client.set_favorite(builtin_id, True)["favorite_count"], 1)
            self.assertEqual(client.record_install(builtin_id)["install_count"], 1)

            # Offline falls back cleanly to cached catalog with updated counts
            cloud.offline = True
            offline = client.list_sounds()
            self.assertEqual(offline["status"], "cached")
            self.assertEqual(offline["items"][0]["favorite_count"], 1)
            self.assertEqual(offline["items"][0]["install_count"], 1)
            self.assertEqual(offline["builtin_stats"][builtin_id]["install_count"], 1)

            # Online self-delete removes sound and local ownership
            cloud.offline = False
            deleted = client.delete_uploaded_sound(sid)
            self.assertEqual(deleted["status"], "deleted")
            self.assertEqual(client.list_sounds()["total"], 0)
            with self.assertRaises(ShutterSoundMarketError) as not_owned:
                client.delete_uploaded_sound(sid)
            self.assertEqual(not_owned.exception.code, "not_owned")

    def test_worker_protocol_roundtrip(self):
        cloud = _FakeCloud()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav_file = root / "tone.wav"
            wav_file.write_bytes(_make_wav(amplitude=8000))
            client = ShutterSoundMarketClient(state_dir=root / "state", api_base="https://api.example.test", opener=cloud.open)

            req = decode_request(json.dumps({
                "command": "upload_community_sound",
                "path": str(wav_file),
                "title": "协议测试音",
                "description": "短促清晰",
                "author": "A6700",
                "tags": ["清脆"],
                "license": "CC0-1.0",
            }))
            res = handle_request(req, market_client=client)
            self.assertEqual(res["status"], "uploaded")
            sid = res["item"]["sound_id"]

            dl_req = decode_request(json.dumps({
                "command": "download_community_sound",
                "sound_id": sid,
                "include_wav": True,
            }))
            dl = handle_request(dl_req, market_client=client)
            self.assertEqual(dl["status"], "ready")
            self.assertIn("wav", dl)
            self.assertTrue(Path(dl["path"]).is_file())

            fav_req = decode_request(json.dumps({
                "command": "set_sound_favorite",
                "sound_id": sid,
                "favorited": True,
            }))
            self.assertEqual(handle_request(fav_req, market_client=client)["favorite_count"], 1)

            inst_req = decode_request(json.dumps({
                "command": "record_sound_install",
                "sound_id": sid,
            }))
            self.assertEqual(handle_request(inst_req, market_client=client)["install_count"], 1)

            del_req = decode_request(json.dumps({
                "command": "delete_community_sound",
                "sound_id": sid,
            }))
            self.assertEqual(handle_request(del_req, market_client=client)["status"], "deleted")

    def test_rejects_silent_wav_and_bad_title(self):
        cloud = _FakeCloud()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            silent = root / "silent.wav"
            silent.write_bytes(_make_wav(amplitude=0))
            client = ShutterSoundMarketClient(state_dir=root / "state", api_base="https://api.example.test", opener=cloud.open)
            with self.assertRaises(ShutterSoundMarketError) as s_err:
                client.upload_sound(path=silent, title="静音")
            self.assertEqual(s_err.exception.code, "silent_wav")
            good = root / "good.wav"
            good.write_bytes(_make_wav())
            with self.assertRaises(ShutterSoundMarketError) as t_err:
                client.upload_sound(path=good, title="..非法")
            self.assertEqual(t_err.exception.code, "invalid_title")

    def test_upload_and_download_support_2000ms_variable_length_wav(self):
        cloud = _FakeCloud()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            two_sec = root / "two_sec.wav"
            two_sec.write_bytes(_make_wav(frames=48000, amplitude=6000))
            client = ShutterSoundMarketClient(state_dir=root / "state", api_base="https://api.example.test", opener=cloud.open)
            uploaded = client.upload_sound(path=two_sec, title="两秒机械声", license="CC0-1.0")
            item = uploaded["item"]
            self.assertEqual(item["duration_ms"], 2000)
            self.assertEqual(item["bytes"], 44 + 48000 * 2)
            # Clear cache so download exercises network max_bytes=131072
            (client.cache_dir / f"{item['sound_id']}.wav").unlink()
            dl = client.download_sound(item["sound_id"], expected_sha256=item["wav_sha256"])
            self.assertFalse(dl["cached"])
            self.assertEqual(len(dl["wav_bytes"]), 44 + 48000 * 2)


if __name__ == "__main__":
    unittest.main()
