"""Versioned command/event contract shared by the desktop bridges.

Transport is newline-delimited JSON over a local worker pipe. The contract
adds correlation metadata without exposing paths, backends or raw USB requests.
"""
from __future__ import annotations

import json
import re

from ..operation_workflow import EVIDENCE_SCHEMA, WORKFLOW_SCHEMA

API_VERSION = 1
MAX_REQUEST_BYTES = 8192

_COMMAND_FIELDS = {
    "prepare_and_inspect": {"acknowledged", "prepared"},
    "preview_failure_feedback": set(), "set_usage": {"enabled"}, "start_usage": set(),
    "set_automatic_failure_feedback": {"enabled"},
    "upload_failure_feedback": {"operation_id", "description", "email", "confirmed"},
    "environment": set(), "reset": {"scenario"}, "acknowledge": {"value"},
    "prepare": set(), "confirm": {"id", "value"}, "confirm_preparation": {"value"},
    "restart_preparation": set(), "select_feature": {"id", "value", "selection_action"},
    "select": {"mode", "selection_action"},
    "acknowledge_check": set(), "inspect": set(), "unlock": {"reinstall_confirmation"}, "close": set(),
    "backup": set(), "restore": {"backup_id"}, "update_fl23": {"reinstall_confirmation", "feature_id"}, "update_ftp": set(),
    "update_exposure": set(),
    "recover_custom_sound": set(),
    "takeover": {"confirmation", "confirmed"}, "cancel": set(), "disconnect": set(),
    "reconnect": set(), "home": set(), "shutdown": set(),
    "disconnect_camera": set(),
    "diagnostic": {"camera"}, "guided_diagnostic": {"action"},
    "upload_feedback": {"description", "images"},
    "check_updates": set(), "check_app_update": set(), "download_app_update": set(),
    "list_audio": set(),
    "list_community_sounds": {"sort", "limit", "offset"},
    "download_community_sound": {"sound_id", "expected_sha256", "include_wav"},
    "upload_community_sound": {"path", "title", "description", "author", "tags", "license", "local_id"},
    "delete_community_sound": {"sound_id"},
    "set_sound_favorite": {"sound_id", "favorited"},
    "record_sound_install": {"sound_id", "event_id"},
    "refresh_audio_slots": set(),
    "preview_audio": {"package_id", "sound_id"},
    "export_audio_package": {
        "path", "package_id", "version", "title", "description", "author",
        "license", "sound_title",
    },
    "plan_audio_import": {"source", "slot", "path", "package_id", "sound_id", "filename"},
    "plan_audio_import_batch": {"package_id"},
    "confirm_audio_import": {"plan_digest", "confirmed"},
    "gate_audio_import": {"plan_digest"},
    "confirm_audio_import_batch": {"batch_digest", "confirmed"},
    "gate_audio_import_batch": {"batch_digest"},
    "execute_audio_import": {"plan_digest"},
}
CAPABILITIES = dict(
    commands=sorted(_COMMAND_FIELDS), workflow_schema=WORKFLOW_SCHEMA,
    evidence_schema=EVIDENCE_SCHEMA, signed_packages=False,
    execution="local-core", arbitrary_device_requests=False,
)
_SIMULATION_ONLY = {"reset", "disconnect", "reconnect"}
_PHYSICAL_ONLY = {"set_automatic_failure_feedback", "disconnect_camera", "set_usage", "start_usage", "preview_failure_feedback", "upload_failure_feedback", "takeover", "diagnostic", "guided_diagnostic", "upload_feedback",
                  "recover_custom_sound",
                  "check_updates", "check_app_update", "download_app_update", "list_audio",
                  "list_community_sounds", "download_community_sound", "upload_community_sound",
                  "delete_community_sound", "set_sound_favorite", "record_sound_install",
                  "refresh_audio_slots", "preview_audio", "export_audio_package",
                  "plan_audio_import",
                  "plan_audio_import_batch",
                  "confirm_audio_import", "gate_audio_import",
                  "confirm_audio_import_batch", "gate_audio_import_batch",
                  "execute_audio_import"}


def capabilities(mode):
    if mode not in ("simulation", "physical"):
        raise ValueError("未知桌面模式。")
    unsupported = _PHYSICAL_ONLY if mode == "simulation" else _SIMULATION_ONLY
    return dict(CAPABILITIES, commands=sorted(set(_COMMAND_FIELDS) - unsupported))


_REQUEST_ID = re.compile(r"[A-Za-z0-9._:-]{1,64}\Z")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("请求包含重复字段。")
        result[key] = value
    return result


def decode_request(raw):
    """Parse one request, rejecting duplicate/unknown fields and bad versions."""
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > MAX_REQUEST_BYTES:
        raise ValueError("请求过长或格式无效。")
    request = json.loads(raw, object_pairs_hook=_unique_object)
    if not isinstance(request, dict):
        raise ValueError("无效请求。")
    version = request.get("api_version", API_VERSION)
    if type(version) is not int or version != API_VERSION:
        raise ValueError("不支持的桌面协议版本。")
    command = request.get("command")
    if not isinstance(command, str) or command not in _COMMAND_FIELDS:
        raise ValueError("未知桌面命令。")
    allowed = _COMMAND_FIELDS[command] | {"command", "request_id", "api_version"}
    if set(request) - allowed:
        raise ValueError("请求包含该命令不支持的字段。")
    request_id = request.get("request_id")
    if request_id is not None and (not isinstance(request_id, str) or not _REQUEST_ID.fullmatch(request_id)):
        raise ValueError("请求关联 ID 无效。")
    if command == 'update_fl23' and request.get('feature_id', 'fl23') not in ('fl23', 'creative_look_names', 'custom_shutter_sound', 'cine_ei'):
        raise ValueError('未知常驻功能。')
    confirmation = request.get('reinstall_confirmation')
    if request.get('selection_action') not in (None, 'unlock', 'close'):
        raise ValueError('未知功能操作方式。')
    if confirmation is not None and (not isinstance(confirmation, str) or not re.fullmatch(r"[a-f0-9]{64}", confirmation)):
        raise ValueError("重装确认无效。")
    return request


def event(kind, *, request_id=None, operation_id=None, **values):
    if not isinstance(kind, str) or not kind:
        raise ValueError("事件类型无效。")
    state = values.get("state")
    if operation_id is None and isinstance(state, dict):
        operation_id = state.get("operation_id")
    payload = dict(type=kind, api_version=API_VERSION)
    if request_id is not None:
        payload["request_id"] = request_id
    if operation_id is not None:
        payload["operation_id"] = operation_id
    payload.update(values)
    return payload
