"""Local shutter sound market session, audio conversion, and preview playback for Windows."""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
import hashlib
import io
import json
import math
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import uuid
import wave

from PySide6.QtCore import QFile, QObject, QSettings, QTimer, Signal
from a6700_unlock.host_io import default_state_dir

if sys.platform == 'win32':
    import ctypes
    import ctypes.wintypes as wintypes
    import winsound


CAMERA_SAMPLE_RATE = 24000
CAMERA_CLIP_DURATION = 2.000
CAMERA_CLIP_FRAMES = 48000
DEMO_SAMPLE_FRAMES = 8400
MAX_CAMERA_SLOT_NAME_BYTES = 255
MAX_IMPORT_BYTES = 20 * 1024 * 1024
SUPPORTED_IMPORT_EXTS = {'wav', 'mp3', 'm4a', 'aac', 'aiff', 'aif', 'flac', 'wma'}

OFFICIAL_AUTHOR = 'Powerful6700 官方'

BUNDLED_DEFAULT_SOUNDS = (
    ('coin', '起跳吃金币', '经典像素金币提示音（官方内置）', 350, ('官方', '趣味'), '336bfc4b-bbdb-4285-addf-353b4d2223f9'),
    ('slap', '扇巴掌', '清脆趣味拍击声（官方内置）', 350, ('官方', '趣味'), '9a2db6e8-7a5f-4d5b-b57e-71323e52122a'),
    ('duck', '鸭叫', '搞怪鸭子叫快门声（官方内置）', 350, ('官方', '趣味'), 'd0c80002-0000-4000-8000-000000000002'),
    ('beep', '嘟嘟', '简洁明快的电子快门提示音（官方内置）', 350, ('官方', '提示音'), '1c5a4886-53d4-4b3a-beb2-31025ec74bb0'),
)

DEMO_EXAMPLES = (
    ('d0c80002-0000-4000-8000-000000000101', '清脆单音', '短促、清晰的拍摄提示（官方示例）', '提示音', 880.0, 0.16, False),
    ('d0c80002-0000-4000-8000-000000000102', '柔和双音', '两段柔和的确认声（官方示例）', '提示音', 520.0, 0.32, True),
    ('d0c80002-0000-4000-8000-000000000103', '轻触快门', '低沉短音与快速衰减（官方示例）', '机械感', 160.0, 0.12, False),
)

OFFICIAL_BUILTIN_IDS = frozenset({
    *(row[5].lower() for row in BUNDLED_DEFAULT_SOUNDS),
    *(row[0].lower() for row in DEMO_EXAMPLES),
    'demo-0',
    'demo-1',
    'demo-2',
})


class AudioMarketError(ValueError):
    """Domain error with localized Chinese explanation for the audio market UI."""


@dataclass
class MarketSound:
    id: str
    title: str
    subtitle: str
    author: str
    duration_ms: int
    tags: list[str]
    source_kind: str  # 'sample' | 'personal' | 'catalog' | 'community'
    file_path: Path | None = None
    package_id: str | None = None
    sound_id: str | None = None
    install_count: int | None = None
    favorite_count: int | None = None
    owned: bool = False
    license: str | None = None
    wav_sha256: str | None = None

    @property
    def personal(self) -> bool:
        return self.source_kind == 'personal'

    @property
    def is_community(self) -> bool:
        return self.source_kind == 'community'

    @property
    def is_built_in(self) -> bool:
        return self.source_kind == 'sample'

    @property
    def is_official(self) -> bool:
        return self.is_built_in or self.author == OFFICIAL_AUTHOR or self.id.lower() in OFFICIAL_BUILTIN_IDS

    @property
    def supports_cloud_stats(self) -> bool:
        return self.is_community or self.is_built_in


@dataclass
class MarketSlot:
    id: int
    sound: MarketSound | None = None

    @property
    def label(self) -> str:
        return f'槽位 {self.id}'


@dataclass
class AudioTrimRequest:
    id: str
    path: Path
    duration: float
    pcm_samples: list[int] = field(default_factory=list)
    sample_rate: int = CAMERA_SAMPLE_RATE
    replace_sound_id: str | None = None
    custom_title: str | None = None

    @property
    def title(self) -> str:
        return self.custom_title or self.path.stem

    @property
    def is_editing_existing(self) -> bool:
        return self.replace_sound_id is not None


def bundled_audio_dir() -> Path:
    if getattr(sys, 'frozen', False):
        return Path(sys._MEIPASS) / '默认音频'
    return Path(__file__).resolve().parents[1] / 'macos/默认音频'


def build_wav_bytes(samples: list[int], sample_rate: int = CAMERA_SAMPLE_RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        if samples:
            wf.writeframes(struct.pack(f'<{len(samples)}h', *samples))
        else:
            wf.writeframes(b'')
    return buf.getvalue()


def _resample_linear(mono: list[float], src_rate: int, dst_rate: int) -> list[int]:
    if not mono:
        return []
    if src_rate == dst_rate:
        return [max(-32767, min(32767, int(round(v * 32767.0)))) for v in mono]
    out_len = max(1, int(round(len(mono) * dst_rate / src_rate)))
    ratio = src_rate / dst_rate
    last_idx = len(mono) - 1
    out: list[int] = []
    for i in range(out_len):
        pos = i * ratio
        idx = int(pos)
        if idx >= last_idx:
            val = mono[last_idx]
        else:
            frac = pos - idx
            val = mono[idx] * (1.0 - frac) + mono[idx + 1] * frac
        out.append(max(-32767, min(32767, int(round(val * 32767.0)))))
    return out


def _decode_wav_bytes(raw: bytes) -> tuple[list[int], float]:
    """Decode uncompressed PCM or IEEE-float RIFF/WAV into 24kHz mono 16-bit samples."""
    if len(raw) < 12 or raw[:4] != b'RIFF' or raw[8:12] != b'WAVE':
        raise AudioMarketError('无法读取或解码该 WAV 文件。')
    pos = 12
    fmt_tag = None
    channels = 0
    rate = 0
    bits = 0
    data_bytes = None
    while pos + 8 <= len(raw):
        chunk_id = raw[pos:pos + 4]
        chunk_size = struct.unpack_from('<I', raw, pos + 4)[0]
        pos += 8
        chunk = raw[pos:pos + chunk_size]
        pos += chunk_size + (chunk_size & 1)
        if chunk_id == b'fmt ' and len(chunk) >= 16:
            fmt_tag, channels, rate, _, _, bits = struct.unpack_from('<HHIIHH', chunk, 0)
            if fmt_tag == 0xFFFE and len(chunk) >= 40:
                sub_tag = struct.unpack_from('<H', chunk, 24)[0]
                fmt_tag = sub_tag
        elif chunk_id == b'data':
            data_bytes = chunk
    if fmt_tag not in (1, 3) or channels <= 0 or rate <= 0 or not data_bytes:
        raise AudioMarketError('不支持该 WAV 音频编码或采样参数。')
    frame_bytes = channels * (bits // 8)
    if frame_bytes <= 0:
        raise AudioMarketError('音频文件位深无效，无法导入。')
    total_frames = len(data_bytes) // frame_bytes
    if total_frames <= 0:
        raise AudioMarketError('音频文件为空，无法导入。')
    duration = total_frames / rate
    # Trim candidate decode ceiling before converting 20MB+ long tracks in pure Python.
    mono: list[float] = []
    if fmt_tag == 1:
        if bits == 8:
            for off in range(0, total_frames * frame_bytes, frame_bytes):
                mono.append(sum((data_bytes[off + c] - 128) / 128.0 for c in range(channels)) / channels)
        elif bits == 16:
            vals = struct.unpack_from(f'<{total_frames * channels}h', data_bytes, 0)
            for i in range(0, len(vals), channels):
                mono.append(sum(vals[i:i + channels]) / (channels * 32768.0))
        elif bits == 24:
            for off in range(0, total_frames * frame_bytes, frame_bytes):
                s = 0.0
                for c in range(channels):
                    b = data_bytes[off + c * 3:off + c * 3 + 3]
                    v = int.from_bytes(b, 'little', signed=True)
                    s += v / 8388608.0
                mono.append(s / channels)
        elif bits == 32:
            vals = struct.unpack_from(f'<{total_frames * channels}i', data_bytes, 0)
            for i in range(0, len(vals), channels):
                mono.append(sum(vals[i:i + channels]) / (channels * 2147483648.0))
        else:
            raise AudioMarketError('不支持该 WAV 位深，请选择常见音频文件。')
    else:
        if bits != 32:
            raise AudioMarketError('不支持 64 位浮点 WAV，请选择常见音频文件。')
        vals = struct.unpack_from(f'<{total_frames * channels}f', data_bytes, 0)
        for i in range(0, len(vals), channels):
            mono.append(max(-1.0, min(1.0, sum(vals[i:i + channels]) / channels)))
    return _resample_linear(mono, rate, CAMERA_SAMPLE_RATE), duration


def _decode_media_foundation(path: Path) -> tuple[list[int], float]:
    """Decode WAV/MP3/M4A/AAC/FLAC/WMA via Windows Media Foundation to 24kHz mono 16-bit PCM."""
    if sys.platform != 'win32':
        raise AudioMarketError('当前系统无法解码该音频格式，请转换为 WAV 后重试。')

    class GUID(ctypes.Structure):
        _fields_ = [
            ('Data1', wintypes.DWORD),
            ('Data2', wintypes.WORD),
            ('Data3', wintypes.WORD),
            ('Data4', ctypes.c_ubyte * 8),
        ]

    def guid(text: str) -> GUID:
        return GUID.from_buffer_copy(uuid.UUID(text).bytes_le)

    def vcall(ptr, idx: int, restype, *argtypes):
        vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[idx])

    ole32 = ctypes.windll.ole32
    mfplat = ctypes.windll.mfplat
    mfreadwrite = ctypes.windll.mfreadwrite

    MF_API_VERSION = (0x0002 << 16) | 0x0070
    MF_FIRST_AUDIO_STREAM = 0xFFFFFFFD
    MF_AUDIO = guid('73647561-0000-0010-8000-00AA00389B71')
    MF_PCM = guid('00000001-0000-0010-8000-00AA00389B71')
    MF_MAJOR = guid('48eba18e-f8c9-4687-bf11-0a74c9f96a8f')
    MF_SUBTYPE = guid('f7e34c9a-42e8-4714-b74b-cb29d72c35e5')
    MF_CHANNELS = guid('37e48bf5-645e-4c5b-89de-ada9e29b696a')
    MF_RATE = guid('5faeeae7-0290-4c31-9e8a-c534f68d9dba')
    MF_BITS = guid('f2deb57f-40fa-4764-aa33-ed4f2d1ff669')

    co_hr = ole32.CoInitializeEx(None, 2)
    co_owned = co_hr in (0, 1)
    if mfplat.MFStartup(MF_API_VERSION, 0) != 0:
        if co_owned:
            ole32.CoUninitialize()
        raise AudioMarketError('Windows 音频解码服务初始化失败。')

    reader = ctypes.c_void_p()
    mt = ctypes.c_void_p()
    pcm_raw = bytearray()
    try:
        if mfreadwrite.MFCreateSourceReaderFromURL(ctypes.c_wchar_p(str(path)), None, ctypes.byref(reader)) != 0 or not reader:
            raise AudioMarketError('无法读取或解码该音频文件，请确认文件未损坏且为标准音频。')
        if mfplat.MFCreateMediaType(ctypes.byref(mt)) != 0 or not mt:
            raise AudioMarketError('无法准备相机音频转换。')
        vcall(mt, 24, ctypes.c_long, ctypes.POINTER(GUID), ctypes.POINTER(GUID))(mt, ctypes.byref(MF_MAJOR), ctypes.byref(MF_AUDIO))
        vcall(mt, 24, ctypes.c_long, ctypes.POINTER(GUID), ctypes.POINTER(GUID))(mt, ctypes.byref(MF_SUBTYPE), ctypes.byref(MF_PCM))
        vcall(mt, 21, ctypes.c_long, ctypes.POINTER(GUID), ctypes.c_uint32)(mt, ctypes.byref(MF_CHANNELS), 1)
        vcall(mt, 21, ctypes.c_long, ctypes.POINTER(GUID), ctypes.c_uint32)(mt, ctypes.byref(MF_RATE), CAMERA_SAMPLE_RATE)
        vcall(mt, 21, ctypes.c_long, ctypes.POINTER(GUID), ctypes.c_uint32)(mt, ctypes.byref(MF_BITS), 16)
        if vcall(reader, 7, ctypes.c_long, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p)(
            reader, MF_FIRST_AUDIO_STREAM, None, mt
        ) != 0:
            raise AudioMarketError('无法转换该音频文件的编码格式。')

        # Cap decoded buffer at ~30 minutes of 24kHz mono audio to avoid OOM on malformed files.
        max_bytes = 30 * 60 * CAMERA_SAMPLE_RATE * 2
        while len(pcm_raw) < max_bytes:
            actual = ctypes.c_uint32()
            flags = ctypes.c_uint32()
            ts = ctypes.c_int64()
            sample = ctypes.c_void_p()
            hr = vcall(
                reader, 9, ctypes.c_long,
                ctypes.c_uint32, ctypes.c_uint32,
                ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32),
                ctypes.POINTER(ctypes.c_int64), ctypes.POINTER(ctypes.c_void_p),
            )(reader, MF_FIRST_AUDIO_STREAM, 0, ctypes.byref(actual), ctypes.byref(flags), ctypes.byref(ts), ctypes.byref(sample))
            if hr != 0:
                raise AudioMarketError('音频解码过程中发生错误。')
            if not sample:
                break
            try:
                buf = ctypes.c_void_p()
                if vcall(sample, 41, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(sample, ctypes.byref(buf)) == 0 and buf:
                    try:
                        pdata = ctypes.c_void_p()
                        maxlen = ctypes.c_uint32()
                        curlen = ctypes.c_uint32()
                        if vcall(
                            buf, 3, ctypes.c_long,
                            ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32)
                        )(buf, ctypes.byref(pdata), ctypes.byref(maxlen), ctypes.byref(curlen)) == 0 and curlen.value:
                            pcm_raw.extend(ctypes.string_at(pdata.value, curlen.value))
                            vcall(buf, 4, ctypes.c_long)(buf)
                    finally:
                        vcall(buf, 2, ctypes.c_ulong)(buf)
            finally:
                vcall(sample, 2, ctypes.c_ulong)(sample)
    finally:
        if mt:
            vcall(mt, 2, ctypes.c_ulong)(mt)
        if reader:
            vcall(reader, 2, ctypes.c_ulong)(reader)
        mfplat.MFShutdown()
        if co_owned:
            ole32.CoUninitialize()

    if len(pcm_raw) < 2:
        raise AudioMarketError('音频文件为空或无音频轨道，无法导入。')
    frame_count = len(pcm_raw) // 2
    samples = list(struct.unpack_from(f'<{frame_count}h', pcm_raw, 0))
    return samples, frame_count / CAMERA_SAMPLE_RATE


def decode_audio_file(path: Path) -> tuple[list[int], float]:
    """Validate and decode an audio file into 24kHz mono 16-bit samples."""
    ext = path.suffix.lstrip('.').lower()
    if ext not in SUPPORTED_IMPORT_EXTS:
        shown = ext or '未知'
        raise AudioMarketError(f'不支持的音频格式「.{shown}」；请选择 MP3、M4A、AAC、WAV、AIFF、FLAC 或 WMA。')
    if not path.is_file():
        raise AudioMarketError('请选择有效的音频文件。')
    size = path.stat().st_size
    if size <= 0 or size > MAX_IMPORT_BYTES:
        raise AudioMarketError('请选择有效的音频文件（大小不超过 20 MB）。')
    if ext == 'wav':
        try:
            return _decode_wav_bytes(path.read_bytes())
        except AudioMarketError:
            if sys.platform != 'win32':
                raise
    return _decode_media_foundation(path)


def trim_waveform(samples: list[int], bins: int = 1200) -> list[float]:
    if not samples or bins <= 0:
        return [0.0] * max(1, bins)
    total = len(samples)
    peaks: list[float] = []
    for i in range(bins):
        start = min(total - 1, (i * total) // bins)
        end = min(total, max(start + 1, ((i + 1) * total) // bins))
        peak = max(abs(samples[j]) for j in range(start, end)) / 32768.0
        peaks.append(min(1.0, peak))
    top = max(peaks) if peaks else 0.0
    return [p / top if top > 0 else 0.0 for p in peaks]


def is_valid_camera_slot_scalar(ch: str) -> bool:
    value = ord(ch)
    if value < 0x80:
        return (
            (48 <= value <= 57)
            or (65 <= value <= 90)
            or (97 <= value <= 122)
            or value in (46, 95, 45, 32)
        )
    return not (
        (0x0080 <= value <= 0x009F)
        or (0x200B <= value <= 0x200F)
        or (0x202A <= value <= 0x202E)
        or (0x2066 <= value <= 0x2069)
        or (0xD800 <= value <= 0xDFFF)
        or value == 0xFEFF
        or (0xFFFE <= value <= 0xFFFF)
    )


def camera_slot_name_error(raw: str) -> str | None:
    if not raw:
        return '请输入写入相机的槽位名称。'
    if raw.startswith('.') or raw.startswith(' ') or '..' in raw:
        return '名称不能以 . 或空格开头，也不能包含 ..。'
    for ch in raw:
        if not is_valid_camera_slot_scalar(ch):
            return '名称包含不支持的符号（支持中英文、数字、空格及 ._-）。'
    if len(raw.encode('utf-8')) > MAX_CAMERA_SLOT_NAME_BYTES:
        return '名称 UTF-8 长度超过 255 字节，请缩短名称。'
    return None


def sanitize_camera_slot_name(raw: str) -> str:
    text = raw.strip()
    if text.lower().endswith('.wav'):
        text = text[:-4].strip()
    cleaned = ''.join(ch for ch in text if is_valid_camera_slot_scalar(ch))
    while '..' in cleaned:
        cleaned = cleaned.replace('..', '.')
    while cleaned and cleaned[0] in ('.', ' '):
        cleaned = cleaned[1:]
    cleaned = cleaned.strip()
    kept = []
    byte_count = 0
    for ch in cleaned:
        nb = len(ch.encode('utf-8'))
        if byte_count + nb > MAX_CAMERA_SLOT_NAME_BYTES:
            break
        byte_count += nb
        kept.append(ch)
    clipped = ''.join(kept).strip()
    return clipped or '自定义快门音'


def default_camera_target_name(sound: MarketSound) -> str:
    return sanitize_camera_slot_name(sound.title)


def validated_camera_target_name(raw: str) -> str:
    trimmed = raw.strip()
    err = camera_slot_name_error(trimmed)
    if err:
        raise AudioMarketError(err)
    return trimmed


class AudioMarketSession(QObject):
    """Manage bundled, local personal, and catalog sounds with preview playback."""

    changed = Signal()

    def __init__(
        self,
        library: Path | None = None,
        favorites_store: QSettings | dict | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.library = Path(library) if library is not None else default_state_dir() / 'audio-library'
        self._favorites_store = favorites_store if favorites_store is not None else QSettings('Powerful6700', 'AudioMarket')
        self.personal_sounds: list[MarketSound] = []
        self.demo_sounds: list[MarketSound] = []
        self.catalog_sounds: list[MarketSound] = []
        self.community_sounds: list[MarketSound] = []
        self.builtin_stats: dict[str, dict[str, int]] = {}
        self.favorites: set[str] = self._load_favorites()
        self.slots: list[MarketSlot] = [MarketSlot(id=i) for i in range(1, 11)]
        self.playing_id: str | None = None
        self.preparing_id: str | None = None
        self.loading_catalog = False
        self.uploading_sound = False
        self.query = ''
        self.category = '全部声音'
        self.sort_order = 'popular'
        self.selected_sound_id: str | None = None
        self.message = ''
        self.error = ''
        self.community_notice = ''
        self._play_timer = QTimer(self)
        self._play_timer.setSingleShot(True)
        self._play_timer.timeout.connect(self._on_playback_timeout)
        self._samples_dir = Path(tempfile.mkdtemp(prefix='powerful-audio-market-'))
        self._prepare_samples()
        self.load_imports()

    def cleanup(self) -> None:
        self.stop_preview()
        shutil.rmtree(self._samples_dir, ignore_errors=True)

    def _load_favorites(self) -> set[str]:
        if isinstance(self._favorites_store, dict):
            return set(self._favorites_store.get('audioMarketFavorites', []))
        val = self._favorites_store.value('audioMarketFavorites', [])
        if isinstance(val, str):
            return {val} if val else set()
        return set(val or [])

    def _save_favorites(self) -> None:
        items = sorted(self.favorites)
        if isinstance(self._favorites_store, dict):
            self._favorites_store['audioMarketFavorites'] = items
        else:
            self._favorites_store.setValue('audioMarketFavorites', items)

    def _prepare_samples(self) -> None:
        try:
            audio_dir = bundled_audio_dir()
            for filename, title, subtitle, duration_ms, tags, ident in BUNDLED_DEFAULT_SOUNDS:
                wav_path = audio_dir / f'{filename}.wav'
                if not wav_path.is_file():
                    continue
                self.demo_sounds.append(
                    MarketSound(
                        id=ident,
                        title=title,
                        subtitle=subtitle,
                        author=OFFICIAL_AUTHOR,
                        duration_ms=duration_ms,
                        tags=list(tags),
                        source_kind='sample',
                        file_path=wav_path,
                    )
                )
            for idx, (ident, title, subtitle, tag, freq, duration, double_tone) in enumerate(DEMO_EXAMPLES):
                url = self._samples_dir / f'demo-{idx}.wav'
                self._write_demo_sample(url, freq, duration, double_tone)
                self.demo_sounds.append(
                    MarketSound(
                        id=ident,
                        title=title,
                        subtitle=subtitle,
                        author=OFFICIAL_AUTHOR,
                        duration_ms=int(round(duration * 1000)),
                        tags=['官方', tag],
                        source_kind='sample',
                        file_path=url,
                    )
                )
        except OSError:
            self.error = '示例音频准备失败，请尝试导入本地 WAV。'

    def _write_demo_sample(self, path: Path, freq: float, duration: float, double_tone: bool) -> None:
        frames = int(round(duration * CAMERA_SAMPLE_RATE))
        samples: list[int] = []
        for i in range(DEMO_SAMPLE_FRAMES):
            if i >= frames:
                samples.append(0)
                continue
            t = i / CAMERA_SAMPLE_RATE
            progress = i / max(1, frames)
            envelope = math.sin(min(1.0, t / 0.008) * math.pi / 2.0) * math.exp(-progress * 3.8)
            if double_tone:
                pulse = 0.0 if (0.40 <= progress <= 0.54) else 1.0
                tone = math.sin(2.0 * math.pi * (freq if progress < 0.45 else freq * 1.25) * t)
                val = tone * envelope * pulse
            else:
                tone = math.sin(2.0 * math.pi * freq * t) + 0.25 * math.sin(2.0 * math.pi * freq * 2.0 * t)
                val = tone * 0.8 * envelope
            samples.append(max(-32767, min(32767, int(round(val * 24000.0)))))
        path.write_bytes(build_wav_bytes(samples))

    def load_imports(self) -> None:
        self.personal_sounds.clear()
        if not self.library.is_dir():
            return
        entries: list[tuple[float, MarketSound]] = []
        for folder in self.library.iterdir():
            if not folder.is_dir():
                continue
            try:
                uid = str(uuid.UUID(folder.name)).upper()
            except ValueError:
                continue
            if uid.lower() in OFFICIAL_BUILTIN_IDS:
                continue
            meta_file = folder / 'audio.json'
            if not meta_file.is_file():
                continue
            try:
                record = json.loads(meta_file.read_text(encoding='utf-8'))
                wav_name = record.get('wavFilename') or 'audio.wav'
                wav_path = folder / wav_name
                if not wav_path.is_file():
                    continue
                sound = MarketSound(
                    id=uid,
                    title=str(record['title']),
                    subtitle=str(record['subtitle']),
                    author='我的导入',
                    duration_ms=int(record['durationMS']),
                    tags=['本地导入'],
                    source_kind='personal',
                    file_path=wav_path,
                )
                stat = folder.stat()
                created = getattr(stat, 'st_birthtime', stat.st_mtime)
                entries.append((created, sound))
            except (OSError, ValueError, KeyError, TypeError):
                continue
        entries.sort(key=lambda item: item[0], reverse=True)
        self.personal_sounds = [item[1] for item in entries]

    def local_wav_sha256(self, sound: MarketSound) -> str | None:
        if sound.file_path is None:
            return None
        path = Path(sound.file_path)
        cache = getattr(self, '_local_wav_digest_cache', None)
        if cache is None:
            cache = {}
            self._local_wav_digest_cache = cache
        try:
            st = path.stat()
        except OSError:
            return None
        key = str(path)
        cached = cache.get(key)
        if cached is not None and cached[0] == st.st_size and cached[1] == st.st_mtime_ns:
            return cached[2]
        try:
            raw = path.read_bytes()
        except OSError:
            return None
        try:
            from a6700_unlock.audio_packages import AudioPackageError, normalize_camera_clip
            canonical = normalize_camera_clip(raw)
        except (ImportError, AudioPackageError):
            canonical = raw
        digest = hashlib.sha256(canonical).hexdigest()
        cache[key] = (st.st_size, st.st_mtime_ns, digest)
        return digest

    def find_duplicate_community_sound(self, sound: MarketSound) -> MarketSound | None:
        if not sound.personal:
            return None
        local_digest = self.local_wav_sha256(sound)
        if not local_digest:
            return None
        target = local_digest.lower()
        for item in self.community_sounds:
            if item.wav_sha256 and item.wav_sha256.lower() == target:
                return item
        return None

    def counts_for(self, sound: MarketSound) -> tuple[int, int] | None:
        if sound.is_community:
            return (int(sound.install_count or 0), int(sound.favorite_count or 0))
        if sound.is_built_in:
            entry = (
                self.builtin_stats.get(sound.id)
                or self.builtin_stats.get(sound.id.upper())
                or self.builtin_stats.get(sound.id.lower())
                or {}
            )
            return (int(entry.get('install_count', 0)), int(entry.get('favorite_count', 0)))
        if sound.personal:
            match = self.find_duplicate_community_sound(sound)
            if match is not None:
                return (int(match.install_count or 0), int(match.favorite_count or 0))
        return None

    def _map_community_sound(self, dto: dict) -> MarketSound:
        desc = str(dto.get('description') or '').strip()
        author = str(dto.get('author') or '').strip() or '匿名'
        return MarketSound(
            id=str(dto['sound_id']),
            title=str(dto['title']),
            subtitle=desc or '24000 Hz · 16 位单声道',
            author=author,
            duration_ms=int(dto.get('duration_ms', 350)),
            tags=[str(t) for t in (dto.get('tags') or [])],
            source_kind='community',
            sound_id=str(dto['sound_id']),
            install_count=int(dto.get('install_count', 0)),
            favorite_count=int(dto.get('favorite_count', 0)),
            owned=bool(dto.get('owned', False)),
            license=str(dto.get('license') or 'CC0-1.0'),
            wav_sha256=str(dto.get('wav_sha256') or ''),
        )

    def apply_community_catalog(self, result: dict) -> None:
        self.loading_catalog = False
        if result.get('status') == 'error':
            self.community_notice = str(result.get('error') or '社区快门声目录暂时不可用。')
            self.changed.emit()
            return
        self.community_sounds = [self._map_community_sound(item) for item in (result.get('items') or []) if isinstance(item, dict) and item.get('sound_id')]
        raw_stats = result.get('builtin_stats') or {}
        if isinstance(raw_stats, dict):
            self.builtin_stats = {
                str(k): {
                    'install_count': int(v.get('install_count', 0)),
                    'favorite_count': int(v.get('favorite_count', 0)),
                }
                for k, v in raw_stats.items()
                if isinstance(v, dict)
            }
        self.community_notice = str(result.get('warning') or '')
        self.changed.emit()

    def apply_uploaded_sound(self, item: dict) -> MarketSound:
        published = self._map_community_sound(item)
        self.community_sounds = [s for s in self.community_sounds if s.id != published.id]
        self.community_sounds.insert(0, published)
        self.message = f'「{published.title}」已发布到快门声市场'
        self.error = ''
        self.community_notice = ''
        self.changed.emit()
        return published

    def apply_deleted_community_sound(self, sound_id: str, title: str) -> None:
        if self.playing_id == sound_id:
            self.stop_preview()
        self.community_sounds = [s for s in self.community_sounds if s.id != sound_id]
        if self.selected_sound_id == sound_id:
            self.selected_sound_id = None
        if sound_id in self.favorites:
            self.favorites.remove(sound_id)
            self._save_favorites()
        for slot in self.slots:
            if slot.sound and slot.sound.id == sound_id:
                slot.sound = None
        self.message = f'已从社区市场撤回「{title}」'
        self.error = ''
        self.changed.emit()

    def apply_authoritative_counts(
        self,
        sound_id: str,
        *,
        installs: int | None = None,
        favorites: int | None = None,
    ) -> None:
        updated = False
        for sound in self.community_sounds:
            if sound.id == sound_id:
                if installs is not None:
                    sound.install_count = max(0, int(installs))
                if favorites is not None:
                    sound.favorite_count = max(0, int(favorites))
                updated = True
                break
        if not updated:
            entry = dict(self.builtin_stats.get(sound_id) or {'install_count': 0, 'favorite_count': 0})
            if installs is not None:
                entry['install_count'] = max(0, int(installs))
            if favorites is not None:
                entry['favorite_count'] = max(0, int(favorites))
            self.builtin_stats[sound_id] = entry
        self.changed.emit()

    def visible_sounds(self) -> list[MarketSound]:
        personal_ids = {s.id.lower() for s in self.personal_sounds}
        community_ids = {s.id.lower() for s in self.community_sounds}
        return (
            self.personal_sounds
            + self.community_sounds
            + self.catalog_sounds
            + [s for s in self.demo_sounds if s.id.lower() not in personal_ids and s.id.lower() not in community_ids]
        )

    def _sort_key(self, sound: MarketSound):
        counts = self.counts_for(sound)
        installs = counts[0] if counts else -1
        favs = counts[1] if counts else -1
        if self.sort_order == 'favorites':
            return (favs, installs)
        return (installs, favs)

    def filtered_sounds(self) -> list[MarketSound]:
        text = self.query.strip().lower()
        items: list[MarketSound] = []
        for sound in self.visible_sounds():
            if self.category == '社区分享' and not (sound.is_community or sound.is_built_in):
                continue
            if self.category == '收藏' and sound.id not in self.favorites:
                continue
            if self.category == '我的音频' and not sound.personal:
                continue
            if text:
                hay = ' '.join([sound.title, sound.subtitle, sound.author, *sound.tags]).lower()
                if text not in hay:
                    continue
            items.append(sound)
        if self.category == '全部声音' and self.sort_order != 'recent':
            personal = [s for s in items if s.personal]
            others = [s for s in items if not s.personal]
            others.sort(key=self._sort_key, reverse=True)
            return personal + others
        if self.category == '社区分享' and self.sort_order != 'recent':
            items.sort(key=self._sort_key, reverse=True)
        return items

    def set_catalog_from_worker(self, packages: list[dict]) -> None:
        loaded: list[MarketSound] = []
        for pkg in packages:
            pkg_id = pkg.get('package_id', '')
            pkg_title = pkg.get('title', pkg_id)
            for item in pkg.get('sounds', []):
                sid = item.get('sound_id') or item.get('id', '')
                loaded.append(
                    MarketSound(
                        id=f'{pkg_id}:{sid}',
                        title=item.get('title', sid),
                        subtitle=item.get('description', ''),
                        author=pkg_title,
                        duration_ms=int(item.get('duration_ms', 350)),
                        tags=list(item.get('tags', [])),
                        source_kind='catalog',
                        package_id=pkg_id,
                        sound_id=sid,
                    )
                )
        self.catalog_sounds = loaded
        self.loading_catalog = False
        self.changed.emit()

    def installed_slots(self, sound: MarketSound) -> list[int]:
        return [slot.id for slot in self.slots if slot.sound and slot.sound.id == sound.id]

    def toggle_favorite(self, sound: MarketSound, sync_cb=None) -> bool:
        if sound.id in self.favorites:
            self.favorites.remove(sound.id)
            favorited = False
        else:
            self.favorites.add(sound.id)
            favorited = True
        self._save_favorites()
        if sound.supports_cloud_stats:
            delta = 1 if favorited else -1
            if sound.is_community:
                sound.favorite_count = max(0, int(sound.favorite_count or 0) + delta)
            else:
                entry = dict(self.builtin_stats.get(sound.id) or {'install_count': 0, 'favorite_count': 0})
                entry['favorite_count'] = max(0, int(entry.get('favorite_count', 0)) + delta)
                self.builtin_stats[sound.id] = entry
        self.changed.emit()
        if sound.supports_cloud_stats and sync_cb is not None:
            sync_cb(sound.id, favorited)
        return favorited

    @property
    def suggested_slot(self) -> int | None:
        for slot in self.slots:
            if slot.sound is None:
                return slot.id
        return None

    def install_demo(self, sound: MarketSound, slot: int, replacing: str | None = None) -> bool:
        if not 1 <= slot <= 10:
            self.error = '请选择 1 到 10 号槽位。'
            self.changed.emit()
            return False
        current = self.slots[slot - 1].sound
        current_id = current.id if current else None
        if current_id != replacing:
            self.error = f'槽位 {slot} 状态已变化，请重新确认。'
            self.changed.emit()
            return False
        self.slots[slot - 1].sound = sound
        self.selected_sound_id = sound.id
        self.error = ''
        self.message = f'已演示安装「{sound.title}」到槽位 {slot}（仅演示）。'
        self.changed.emit()
        return True

    def import_local(self, path: Path) -> AudioTrimRequest:
        """Validate/decode local audio and return an AudioTrimRequest (10 ms - 2000 ms)."""
        samples, duration = decode_audio_file(path)
        if duration < 0.010 or len(samples) < 240:
            raise AudioMarketError('音频时长不足 10 毫秒，无法导入。')
        self.stop_preview()
        self.error = ''
        self.message = ''
        return AudioTrimRequest(id=str(uuid.uuid4()).upper(), path=path, duration=duration, pcm_samples=samples)

    def create_trim_request_for_sound(self, sound: MarketSound) -> AudioTrimRequest:
        """Open an existing personal sound in the audio trimmer for in-place re-trimming."""
        if not sound.personal or sound.file_path is None or not sound.file_path.is_file():
            raise AudioMarketError('仅支持裁剪「我的音频」中的本地音频。')
        samples, duration = decode_audio_file(sound.file_path)
        if duration < 0.010 or len(samples) < 240:
            raise AudioMarketError('音频时长不足 10 毫秒，无法裁剪。')
        self.stop_preview()
        self.error = ''
        self.message = ''
        return AudioTrimRequest(
            id=str(uuid.uuid4()).upper(),
            path=sound.file_path,
            duration=duration,
            pcm_samples=samples,
            replace_sound_id=sound.id,
            custom_title=sound.title,
        )

    def _slice_clip(self, req: AudioTrimRequest, start: float, end: float, *, pad: bool) -> bytes:
        lo = max(0, min(len(req.pcm_samples), int(round(start * req.sample_rate))))
        hi = max(lo, min(len(req.pcm_samples), int(round(end * req.sample_rate))))
        if hi <= lo:
            raise AudioMarketError('请先选择一段音频。')
        clipped = req.pcm_samples[lo:hi][:CAMERA_CLIP_FRAMES]
        if len(clipped) < 240:
            raise AudioMarketError('所选片段不足 10 毫秒，请拉长选区后再保存。')
        if not any(s != 0 for s in clipped):
            raise AudioMarketError('所选片段没有声音，请调整起点后重试。')
        if pad and len(clipped) < CAMERA_CLIP_FRAMES:
            clipped = clipped + [0] * (CAMERA_CLIP_FRAMES - len(clipped))
        return build_wav_bytes(clipped)

    def save_trim(self, req: AudioTrimRequest, start: float, end: float) -> MarketSound:
        wav_data = self._slice_clip(req, start, end, pad=False)
        title = req.title
        actual_frames = max(1, (len(wav_data) - 44) // 2)
        duration_ms = max(10, min(2000, int(round(actual_frames * 1000.0 / CAMERA_SAMPLE_RATE))))
        meta = {
            'title': title,
            'subtitle': '24000 Hz · 16 位单声道',
            'durationMS': duration_ms,
            'wavFilename': 'audio.wav',
        }

        if req.replace_sound_id is not None:
            uid = str(uuid.UUID(req.replace_sound_id)).upper()
            folder = self.library / uid
            folder.mkdir(parents=True, exist_ok=True)
            (folder / 'audio.wav').write_bytes(wav_data)
            (folder / 'audio.json').write_text(json.dumps(meta, ensure_ascii=False), encoding='utf-8')
            updated = MarketSound(
                id=uid,
                title=title,
                subtitle='24000 Hz · 16 位单声道',
                author='我的导入',
                duration_ms=duration_ms,
                tags=['本地导入'],
                source_kind='personal',
                file_path=folder / 'audio.wav',
            )
            replaced = False
            for idx, item in enumerate(self.personal_sounds):
                if item.id == uid:
                    self.personal_sounds[idx] = updated
                    replaced = True
                    break
            if not replaced:
                self.personal_sounds.insert(0, updated)
            for slot in self.slots:
                if slot.sound and slot.sound.id == uid:
                    slot.sound = updated
            self.selected_sound_id = uid
            self.message = f'已将「{title}」裁剪为 {duration_ms} 毫秒'
            self.error = ''
            self.changed.emit()
            return updated

        uid = str(uuid.uuid4()).upper()
        folder = self.library / uid
        folder.mkdir(parents=True, exist_ok=True)
        try:
            (folder / 'audio.wav').write_bytes(wav_data)
            (folder / 'audio.json').write_text(json.dumps(meta, ensure_ascii=False), encoding='utf-8')
        except OSError:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        sound = MarketSound(
            id=uid,
            title=title,
            subtitle='24000 Hz · 16 位单声道',
            author='我的导入',
            duration_ms=duration_ms,
            tags=['本地导入'],
            source_kind='personal',
            file_path=folder / 'audio.wav',
        )
        self.personal_sounds.insert(0, sound)
        self.selected_sound_id = uid
        self.message = f'已导入「{title}」（{duration_ms} 毫秒）'
        self.error = ''
        self.changed.emit()
        return sound

    def rename_personal_sound(self, sound: MarketSound, new_title: str) -> MarketSound:
        trimmed = new_title.strip()
        err = camera_slot_name_error(trimmed)
        if err:
            raise AudioMarketError(err)
        if not sound.personal:
            raise AudioMarketError('仅支持重命名「我的音频」中的本地音频。')
        try:
            uid = str(uuid.UUID(sound.id)).upper()
        except ValueError:
            raise AudioMarketError('仅支持重命名「我的音频」中的本地音频。')
        folder = self.library / uid
        meta_path = folder / 'audio.json'
        old_record = json.loads(meta_path.read_text(encoding='utf-8'))
        target_wav = folder / 'audio.wav'
        if not target_wav.is_file() and sound.file_path and sound.file_path.is_file():
            target_wav.write_bytes(sound.file_path.read_bytes())
        old_name = old_record.get('wavFilename')
        if old_name and old_name != 'audio.wav':
            (folder / old_name).unlink(missing_ok=True)
        new_record = {
            'title': trimmed,
            'subtitle': old_record['subtitle'],
            'durationMS': old_record['durationMS'],
            'wavFilename': 'audio.wav',
        }
        meta_path.write_text(json.dumps(new_record, ensure_ascii=False), encoding='utf-8')
        updated = MarketSound(
            id=sound.id,
            title=trimmed,
            subtitle=new_record['subtitle'],
            author=sound.author,
            duration_ms=int(new_record['durationMS']),
            tags=list(sound.tags),
            source_kind='personal',
            file_path=target_wav,
        )
        for idx, item in enumerate(self.personal_sounds):
            if item.id == sound.id:
                self.personal_sounds[idx] = updated
        for slot in self.slots:
            if slot.sound and slot.sound.id == sound.id:
                slot.sound = updated
        self.message = f'已将「{sound.title}」重命名为「{trimmed}」'
        self.error = ''
        self.changed.emit()
        return updated

    def trash_personal_sound(self, sound: MarketSound) -> None:
        if not sound.personal or not any(s.id == sound.id for s in self.personal_sounds):
            raise AudioMarketError('仅可删除「我的音频」中的本地音频。')
        try:
            uid = str(uuid.UUID(sound.id)).upper()
        except ValueError:
            raise AudioMarketError('仅可删除「我的音频」中的本地音频。')
        folder = self.library / uid
        if folder.exists():
            if not QFile.moveToTrash(str(folder)):
                shutil.rmtree(folder, ignore_errors=True)
        if self.playing_id == sound.id:
            self.stop_preview()
        self.personal_sounds = [s for s in self.personal_sounds if s.id != sound.id]
        if self.selected_sound_id == sound.id:
            self.selected_sound_id = None
        if sound.id in self.favorites:
            self.favorites.remove(sound.id)
            self._save_favorites()
        for slot in self.slots:
            if slot.sound and slot.sound.id == sound.id:
                slot.sound = None
        self.message = f'已移除「{sound.title}」'
        self.error = ''
        self.changed.emit()

    def preview(self, sound: MarketSound, worker_preview_cb=None, community_preview_cb=None) -> None:
        was_active = self.playing_id == sound.id or self.preparing_id == sound.id
        self.stop_preview()
        if was_active:
            return
        self.error = ''
        if sound.source_kind in ('sample', 'personal') and sound.file_path is not None:
            if not sound.file_path.is_file():
                self.error = '本地音频文件不存在，请重新导入。'
                self.changed.emit()
                return
            self._play_wav_bytes(sound.file_path.read_bytes(), sound.id, sound.duration_ms)
            return
        if sound.source_kind == 'catalog' and sound.package_id and sound.sound_id and worker_preview_cb is not None:
            self.preparing_id = sound.id
            self.changed.emit()
            worker_preview_cb(sound.package_id, sound.sound_id, sound.id)
            return
        if sound.source_kind == 'community' and community_preview_cb is not None:
            self.preparing_id = sound.id
            self.changed.emit()
            community_preview_cb(sound)
            return
        self.error = '试听音频不可用。'
        self.changed.emit()

    def play_wav_bytes(self, raw: bytes, sound_id: str, duration_ms: int = 350) -> None:
        self.preparing_id = None
        self._play_wav_bytes(raw, sound_id, duration_ms)

    def play_catalog_wav_b64(self, b64: str, sound_id: str, duration_ms: int = 350) -> None:
        try:
            raw = base64.b64decode(b64)
        except ValueError:
            self.preparing_id = None
            self.error = '无法解码云端音频数据。'
            self.changed.emit()
            return
        self.preparing_id = None
        self._play_wav_bytes(raw, sound_id, duration_ms)

    def preview_trim_range(self, req: AudioTrimRequest, start: float, end: float) -> None:
        if self.playing_id == req.id:
            self.stop_preview()
            return
        self.stop_preview()
        wav_bytes = self._slice_clip(req, start, end, pad=False)
        ms = max(50, int(round((end - start) * 1000)))
        self._play_wav_bytes(wav_bytes, req.id, ms)

    def _play_wav_bytes(self, raw: bytes, sound_id: str, duration_ms: int) -> None:
        self.preparing_id = None
        if not raw or not raw.startswith(b'RIFF'):
            self.error = '试听音频格式无效。'
            self.changed.emit()
            return
        if sys.platform == 'win32':
            try:
                preview_path = self._samples_dir / 'current-preview.wav'
                preview_path.write_bytes(raw)
                winsound.PlaySound(str(preview_path), winsound.SND_FILENAME |
                                   winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            except OSError:
                self.error = '无法保存临时试听文件，请检查临时目录。'
                self.changed.emit()
                return
            except RuntimeError:
                self.error = '无法播放该声音，请检查系统音频输出设备。'
                self.changed.emit()
                return
        self.playing_id = sound_id
        self._play_timer.start(max(120, duration_ms + 80))
        self.changed.emit()

    def _on_playback_timeout(self) -> None:
        self.playing_id = None
        self.changed.emit()

    def stop_preview(self) -> None:
        self._play_timer.stop()
        if sys.platform == 'win32':
            try:
                winsound.PlaySound(None, 0)
            except RuntimeError:
                pass
        was_playing = self.playing_id is not None or self.preparing_id is not None
        self.playing_id = None
        self.preparing_id = None
        if was_playing:
            self.changed.emit()
