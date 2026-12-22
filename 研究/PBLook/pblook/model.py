"""Empirical Creative Look grid response and sRGB/D65 colour differences."""

from itertools import product

import numpy as np
from scipy.sparse import csr_matrix

# Joint fit on the ID/K pair at 1/30 s. See RESEARCH.md for its scope.
K, A = 22.13265220736214, 0.4785378403403724
D, H = 0.023053169592753733, 0.9817644549114368
SHAPE = (3, 5, 9, 9)
LIMIT = 63
NODES = 405
CORNERS = np.array(list(product((0, 1), repeat=3)))


def luminance(rgb):
    r, g, b = rgb.T
    return 0.299 * r + 0.587 * g + 0.114 * b


def encode(rgb):
    """Express colour in units of a one-step grid edit."""
    y = luminance(rgb)
    c = np.column_stack(((rgb[:, 2] - y) / 1.772, (rgb[:, 0] - y) / 1.402))
    return np.c_[y / H, np.sign(c) * np.log1p(abs(c) / K) / A / D]


def decode(q):
    y = q[:, 0] * H
    u = q[:, 1:] * D
    cb, cr = (np.sign(u) * K * np.expm1(A * abs(u))).T
    r, b = y + 1.402 * cr, y + 1.772 * cb
    return np.column_stack((r, (y - 0.299 * r - 0.114 * b) / 0.587, b))


def stencil(coords):
    """Sparse trilinear interpolator, Cr varying fastest."""
    coords = coords.clip(0, [4, 8, 8])
    lower = np.minimum(coords.astype(int), [3, 7, 7])
    frac = (coords - lower)[:, None, :]
    indices = (lower @ [81, 9, 1])[:, None] + CORNERS @ [81, 9, 1]
    weights = np.prod(np.where(CORNERS, frac, 1 - frac), axis=2)
    matrix = csr_matrix(
        (weights.ravel(), indices.ravel(), np.arange(0, weights.size + 1, 8)),
        shape=(len(coords), NODES),
    )
    matrix.eliminate_zeros()
    return matrix


def design(q):
    return stencil(q * [H / 64, D, D] + [0, 4, 4])


def predict(rgb, grid):
    q = encode(rgb)
    return decode(q + design(q) @ grid.reshape(3, NODES).T).clip(0, 255)


def lab(rgb):
    v = rgb / 255
    # The local metric probes just outside the display gamut.
    linear = np.where(v < 0.04045, v / 12.92, np.maximum((v + 0.055) / 1.055, 0) ** 2.4)
    xyz = (
        linear
        @ np.array(
            [
                [0.4124564, 0.3575761, 0.1804375],
                [0.2126729, 0.7151522, 0.0721750],
                [0.0193339, 0.1191920, 0.9503041],
            ]
        ).T
        / [0.95047, 1.0, 1.08883]
    )
    x, y, z = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz * 841 / 108 + 4 / 29).T
    return np.column_stack((116 * y - 16, 500 * (x - y), 200 * (y - z)))


def delta_lab(first, second):
    """CIEDE2000 with kL = kC = kH = 1, vectorised over N×3 Lab pairs."""
    l1, a1, b1 = first.T
    l2, a2, b2 = second.T

    def ratio(c):
        return np.sqrt(c**7 / (c**7 + 25.0**7))

    scale = 1 + 0.5 * (1 - ratio((np.hypot(a1, b1) + np.hypot(a2, b2)) / 2))
    a1, a2 = a1 * scale, a2 * scale
    c1, c2 = np.hypot(a1, b1), np.hypot(a2, b2)
    h1 = np.degrees(np.arctan2(b1, a1)) % 360
    h2 = np.degrees(np.arctan2(b2, a2)) % 360
    diff = h2 - h1
    angle = np.where(diff > 180, diff - 360, np.where(diff < -180, diff + 360, diff))
    dh = 2 * np.sqrt(c1 * c2) * np.sin(np.radians(angle / 2))
    h = np.where(abs(diff) <= 180, (h1 + h2) / 2, ((h1 + h2) / 2 + 180) % 360)
    h = np.where(c1 * c2 == 0, h1 + h2, h)
    c = (c1 + c2) / 2
    t = (0.5 * (l1 + l2) - 50) ** 2
    weight = (
        1
        - 0.17 * np.cos(np.radians(h - 30))
        + 0.24 * np.cos(np.radians(2 * h))
        + 0.32 * np.cos(np.radians(3 * h + 6))
        - 0.20 * np.cos(np.radians(4 * h - 63))
    )
    x = (l2 - l1) / (1 + 0.015 * t / np.sqrt(20 + t))
    y = (c2 - c1) / (1 + 0.045 * c)
    z = dh / (1 + 0.015 * c * weight)
    rotation = -2 * ratio(c) * np.sin(np.radians(60 * np.exp(-(((h - 275) / 25) ** 2))))
    return np.sqrt(x * x + y * y + z * z + rotation * y * z)


def delta(rgb, other):
    return delta_lab(lab(rgb), lab(other))
