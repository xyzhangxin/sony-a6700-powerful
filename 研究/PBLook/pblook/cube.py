"""Full-range CUBE data. All RGB arrays outside this module use 0..255."""

from itertools import product
from pathlib import Path

import numpy as np
from scipy.interpolate import RegularGridInterpolator


def identity() -> str:
    rows = ['TITLE "Identity"', "LUT_3D_SIZE 17", "DOMAIN_MIN 0 0 0", "DOMAIN_MAX 1 1 1"]
    for b, g, r in product(range(17), repeat=3):
        rows.append(f"{r / 16:.9f} {g / 16:.9f} {b / 16:.9f}")
    return "\n".join(rows) + "\n"


def read_cube(path: Path) -> RegularGridInterpolator:
    """Read one RGB 3D LUT. Reject shapers, non-unit domains and clipping."""
    seen = set()
    size = count = 0
    with path.open(encoding="utf-8-sig") as source:
        for number, line in enumerate(source, 1):
            fields = line.partition("#")[0].split()
            if not fields:
                continue
            key, *args = fields
            if key in ("TITLE", "LUT_3D_SIZE", "DOMAIN_MIN", "DOMAIN_MAX"):
                if key in seen or count:
                    raise ValueError(f"line {number}: duplicate or misplaced {key}")
                seen.add(key)
                if key == "TITLE":
                    continue  # Never use file metadata as a path or display name.
                if key == "LUT_3D_SIZE":
                    if args not in (["17"], ["33"], ["65"]):
                        raise ValueError("expected LUT_3D_SIZE 17, 33 or 65")
                    size = int(args[0])
                    rows = np.empty((size**3, 3))
                elif list(map(float, args)) != [float(key == "DOMAIN_MAX")] * 3:
                    raise ValueError("only DOMAIN_MIN 0 0 0 and DOMAIN_MAX 1 1 1 are supported")
                continue
            if not size or count >= size**3 or len(fields) != 3:
                raise ValueError(f"line {number}: expected an RGB row after LUT_3D_SIZE")
            try:
                rows[count] = [float(s) for s in fields]
            except ValueError as error:
                raise ValueError(f"line {number}: invalid RGB row or unsupported directive") from error
            count += 1
    if not size or count != size**3:
        raise ValueError(f"missing size or incomplete LUT ({count} RGB rows)")
    if not np.isfinite(rows).all() or rows.min() < 0 or rows.max() > 1:
        raise ValueError("RGB entries must be finite and in [0, 1]")
    # R increments fastest in CUBE. Interpolator inputs are (R, G, B).
    values = rows.reshape(size, size, size, 3).transpose(2, 1, 0, 3)
    return RegularGridInterpolator([np.linspace(0, 255, size)] * 3, values * 255)
