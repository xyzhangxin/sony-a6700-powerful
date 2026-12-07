"""Device-independent local and community audio market worker for the desktop app."""
import base64
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from ..shutter_sound_market import ShutterSoundMarketClient, ShutterSoundMarketError
from .protocol import decode_request
from .update_service import DesktopUpdateService


def handle_request(request, *, update_service=None, market_client=None):
    command = request["command"]
    if command == "list_audio":
        service = update_service or DesktopUpdateService()
        return service.audio_catalog()
    if command == "preview_audio":
        service = update_service or DesktopUpdateService()
        with TemporaryDirectory(prefix="a6700-market-preview-") as directory:
            result = service.audio_preview(
                request.get("package_id"), request.get("sound_id"), preview_dir=directory
            )
            if result["status"] == "ready":
                path = Path(result.pop("path"))
                result["wav"] = base64.b64encode(path.read_bytes()).decode("ascii")
            return result
    if command == "list_community_sounds":
        client = market_client or ShutterSoundMarketClient()
        return client.list_sounds(
            sort=request.get("sort", "popular"),
            limit=request.get("limit", 100),
            offset=request.get("offset", 0),
        )
    if command == "download_community_sound":
        client = market_client or ShutterSoundMarketClient()
        result = client.download_sound(
            request.get("sound_id"),
            expected_sha256=request.get("expected_sha256"),
        )
        wav_bytes = result.pop("wav_bytes")
        if request.get("include_wav", True):
            result["wav"] = base64.b64encode(wav_bytes).decode("ascii")
        return result
    if command == "upload_community_sound":
        client = market_client or ShutterSoundMarketClient()
        return client.upload_sound(
            path=request.get("path"),
            title=request.get("title", ""),
            description=request.get("description", ""),
            author=request.get("author", ""),
            tags=request.get("tags", ()),
            license=request.get("license", "CC0-1.0"),
            local_id=request.get("local_id"),
        )
    if command == "delete_community_sound":
        client = market_client or ShutterSoundMarketClient()
        return client.delete_uploaded_sound(request.get("sound_id"))
    if command == "set_sound_favorite":
        client = market_client or ShutterSoundMarketClient()
        return client.set_favorite(request.get("sound_id"), request.get("favorited"))
    if command == "record_sound_install":
        client = market_client or ShutterSoundMarketClient()
        return client.record_install(
            request.get("sound_id"),
            event_id=request.get("event_id"),
        )
    raise ValueError("音频市场命令不可用。")


def main():
    try:
        request = decode_request(sys.stdin.readline())
        result = handle_request(request)
    except ShutterSoundMarketError as exc:
        result = {"status": "error", "error": str(exc), "code": exc.code}
    except (OSError, ValueError) as exc:
        result = {"status": "error", "error": str(exc)}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
