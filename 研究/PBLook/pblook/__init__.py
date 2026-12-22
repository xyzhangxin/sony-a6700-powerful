"""Offline CUBE to PowerBox v2 conversion for the ILCE-6700 2.00."""

from pathlib import Path

from . import fit
from .cube import read_cube
from .format import pack, read_identity, validate_fields, web_score

DEFAULT_DESCRIPTION = "基于实测网格的 sRGB 近似拟合，效果请以实拍为准。"


class Converter:
    """Validate the reference once, then return bytes and diagnostics without writing files."""

    def __init__(self, identity_path: str | Path):
        self._base = read_identity(Path(identity_path))

    def convert(
        self,
        source: str | Path,
        *,
        name: str,
        label: str,
        description: str = DEFAULT_DESCRIPTION,
        toe: bool = False,
    ) -> tuple[bytes, dict]:
        validate_fields(name, label, description)
        path = Path(source)
        cube = read_cube(path)
        result = fit.fit(cube, self._base, toe)
        score = web_score(cube, result.axis, result.grid)
        data = pack(result.body, result.grid, name, label, description, score)
        return data, {
            "source": path.name,
            "name": name,
            "label": label,
            "web_error_field": score,
            "predicted": fit.diagnostics(cube, result),
        }
