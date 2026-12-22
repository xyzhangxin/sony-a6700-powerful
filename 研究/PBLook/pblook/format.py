"""PowerBox v2 envelope and the supported identity base. No bundled camera data."""

import re
import struct
import zlib
from hashlib import sha256

import numpy as np

from .model import LIMIT, SHAPE, delta, stencil

BODY_START, BODY_END = 686, 11246
GRID_SIZE = 1215
# Hash the numerical payload only. Name, mask and description can vary.
IDENTITY_SHA256 = "e5af998057fcbe4975c261cb8edfbd959d8f561a85c9d9a6b1e164f4159d0815"
BLOCKED = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]")
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U0002fa1f]")

# Each row is a five-bit bitmap. Keep labels legible without a platform font.
FONT = {
    "0": [14, 17, 19, 21, 25, 17, 14],
    "1": [4, 12, 4, 4, 4, 4, 14],
    "2": [14, 17, 1, 2, 4, 8, 31],
    "3": [30, 1, 1, 14, 1, 1, 30],
    "4": [2, 6, 10, 18, 31, 2, 2],
    "5": [31, 16, 16, 30, 1, 1, 30],
    "6": [6, 8, 16, 30, 17, 17, 14],
    "7": [31, 1, 2, 2, 4, 4, 8],
    "8": [14, 17, 17, 14, 17, 17, 14],
    "9": [14, 17, 17, 15, 1, 2, 12],
    "A": [4, 10, 17, 17, 31, 17, 17],
    "B": [30, 17, 17, 30, 17, 17, 30],
    "C": [14, 17, 16, 16, 16, 17, 14],
    "D": [28, 18, 17, 17, 17, 18, 28],
    "E": [31, 16, 16, 30, 16, 16, 31],
    "F": [31, 16, 16, 30, 16, 16, 16],
    "G": [14, 17, 16, 23, 17, 17, 14],
    "H": [17, 17, 17, 31, 17, 17, 17],
    "I": [14, 4, 4, 4, 4, 4, 14],
    "J": [7, 2, 2, 2, 2, 18, 12],
    "K": [17, 18, 20, 24, 20, 18, 17],
    "L": [16, 16, 16, 16, 16, 16, 31],
    "M": [17, 27, 21, 21, 17, 17, 17],
    "N": [17, 25, 21, 21, 19, 17, 17],
    "O": [14, 17, 17, 17, 17, 17, 14],
    "P": [30, 17, 17, 30, 16, 16, 16],
    "Q": [14, 17, 17, 17, 21, 18, 13],
    "R": [30, 17, 17, 30, 20, 18, 17],
    "S": [15, 16, 16, 14, 1, 1, 30],
    "T": [31, 4, 4, 4, 4, 4, 4],
    "U": [17, 17, 17, 17, 17, 17, 14],
    "V": [17, 17, 17, 17, 17, 10, 4],
    "W": [17, 17, 17, 21, 21, 21, 10],
    "X": [17, 17, 10, 4, 10, 17, 17],
    "Y": [17, 17, 10, 4, 4, 4, 4],
    "Z": [31, 1, 2, 4, 8, 16, 31],
    "+": [0, 4, 4, 31, 4, 4, 0],
    "-": [0, 0, 0, 31, 0, 0, 0],
    "=": [0, 0, 31, 0, 31, 0, 0],
}


def icon(label):
    mask = np.zeros((19, 26), dtype=np.uint8)
    scale = 2 if len(label) <= 2 else 1
    x0 = (26 - (6 * len(label) - 1) * scale) // 2
    y0 = (19 - 7 * scale) // 2
    for i, letter in enumerate(label):
        for row, bits in enumerate(FONT[letter]):
            for col in range(5):
                if bits & (16 >> col):
                    x, y = x0 + (6 * i + col) * scale, y0 + row * scale
                    mask[y : y + scale, x : x + scale] = 255
    return mask.tobytes()


def validate_fields(name, label, description):
    if not HAN.search(name) or len(name.encode()) > 63:
        raise ValueError("name needs a Chinese character and at most 63 UTF-8 bytes")
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9+=-]{0,3}", label):
        raise ValueError("label must match [A-Z0-9][A-Z0-9+=-]{0,3}")
    if not description.strip() or len(description.encode()) > 240 or BLOCKED.search(name + description):
        raise ValueError("invalid text or description longer than 240 UTF-8 bytes")


def unpack(data: bytes) -> bytes:
    """Verify a complete local file before extracting the numerical payload."""
    if not BODY_END < len(data) <= BODY_END + 240:
        raise ValueError("invalid v2 file size")
    if struct.unpack_from("<8s4I", data) != (b"PBLF0001", 2, 31, 2, len(data)):
        raise ValueError("unsupported PBLook header")
    if struct.unpack_from("<I", data, 24)[0] != zlib.crc32(data[64:]):
        raise ValueError("invalid PBLook CRC32")

    def field(start, size):
        part, sep, tail = data[start : start + size].partition(b"\0")
        if not sep or any(tail):
            raise ValueError("invalid fixed-width field")
        return part.decode()

    if (field(32, 16), field(48, 16)) != ("ILCE-6700", "2.00"):
        raise ValueError("expected ILCE-6700 2.00")
    name, label = field(64, 64), field(128, 8)
    validate_fields(name, label, data[BODY_END:].decode())
    if field(136, 16) != "PBL_" + label:
        raise ValueError("inconsistent label")
    if struct.unpack_from("<I", data, 172)[0] != 494 or len(set(data[192:BODY_START])) < 2:
        raise ValueError("invalid PBLook icon")
    body = data[BODY_START:BODY_END]
    if data[152:168] != sha256(name.encode() + body).digest()[:16]:
        raise ValueError("invalid name/payload digest")
    grid = np.frombuffer(body, np.int8, count=GRID_SIZE)
    if grid.min() < -LIMIT or grid.max() > LIMIT:
        raise ValueError("grid outside supported range")
    return body


def read_identity(path):
    with path.open("rb") as source:
        body = unpack(source.read(BODY_END + 241))
    if sha256(body).hexdigest() != IDENTITY_SHA256:
        raise ValueError("unknown base: export the generated identity CUBE with PowerBox v2")
    return body


def pack(body, grid, name, label, description, score):
    validate_fields(name, label, description)
    if len(body) != BODY_END - BODY_START or grid.shape != SHAPE:
        raise ValueError("invalid payload dimensions")
    if grid.dtype.kind not in "iu" or grid.min() < -LIMIT or grid.max() > LIMIT:
        raise ValueError("grid must contain integers in [-63, 63]")
    payload = grid.astype(np.int8).tobytes() + body[GRID_SIZE:]
    data = bytearray(BODY_END) + description.encode()
    struct.pack_into("<8s4I", data, 0, b"PBLF0001", 2, 31, 2, len(data))
    for offset, value in [
        (32, "ILCE-6700"),
        (48, "2.00"),
        (64, name),
        (128, label),
        (136, "PBL_" + label),
    ]:
        data[offset : offset + len(value.encode())] = value.encode()
    data[152:168] = sha256(name.encode() + payload).digest()[:16]
    struct.pack_into("<2I", data, 168, score, 494)
    data[192:BODY_START] = icon(label)
    data[BODY_START:BODY_END] = payload
    struct.pack_into("<I", data, 24, zlib.crc32(data[64:]))
    result = bytes(data)
    if unpack(result) != payload:
        raise ValueError("PBLook round-trip mismatch")
    return result


def curve(body, index=0):
    return np.frombuffer(body, dtype="<u4", count=129, offset=2496 + 576 * index)


def tone(identity, strength):
    """Return a modified copy and the estimated transfer of its first table."""
    body = bytearray(identity)
    ramp = np.linspace(0, 255, 129)
    if strength:
        gain = 1 + strength * (1 - np.arange(1, 32) / 32) ** 2
        for index in range(14):
            table = curve(body, index)
            table[1:32] = np.rint(table[1:32] * gain)
            if np.any(table[1:] < table[:-1]):
                raise ValueError("non-monotone shadow curve")
    axis = ramp * curve(body) / np.maximum(curve(identity), 1)
    return bytes(body), axis


def web_score(cube, axis, grid):
    """Reproduce the v2 compatibility field on the identity matrix/saturation base."""
    i = np.arange(1000)
    patches = np.c_[i // 100 + 0.35, i // 10 % 10 + 0.45, i % 10 + 0.55] / 10
    gray = np.repeat((np.arange(64)[:, None] + 0.25) / 64, 3, axis=1)
    x = np.vstack((patches, gray))
    r, g, b = x.T
    coords = 4 * np.c_[x @ [0.2126, 0.7152, 0.0722], 1 + r - g, 1 + b - (r + g) / 2]
    base = np.interp(x, np.linspace(0, 1, 129), axis)
    rgb = base + (255 / 126) * (stencil(coords) @ grid.reshape(3, -1).T)
    return int(np.floor(100 * delta(rgb.clip(0, 255), cube(x * 255)).mean() + 0.5))
