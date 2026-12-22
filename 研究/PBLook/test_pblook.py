"""End-to-end tests with synthetic data. No real template or camera needed."""

import io
import json
import struct
import unittest
import zlib
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from numpy.testing import assert_allclose, assert_array_equal
from scipy.interpolate import RegularGridInterpolator

from pblook import Converter
from pblook import format as pb
from pblook.__main__ import main
from pblook.cube import identity, read_cube
from pblook.fit import diagnostics, fit, refine_neutrals
from pblook.model import SHAPE, decode, delta_lab, encode, predict, stencil


def synthetic_base():
    body = bytearray(10560)
    for i in range(14):
        pb.curve(body, i)[:] = np.arange(129) * 8192
    return bytes(body)


def mixed_target(x):
    """The synthetic X transformation, on normalised RGB."""
    r, g, b = x.T
    y = x @ [0.2126, 0.7152, 0.0722]
    h = 4 * y * (1 - y)
    return np.c_[
        r + 0.27 * (g - r) + h * (y - 0.65) * 0.23,
        g + 0.162 * (r - g) + h * (y - 0.4) * 0.1,
        b + 0.27 * (r - b) + h * (0.6 - y) * 0.35,
    ].clip(0, 1)


def synthetic_cube(fn):
    rgb = np.indices((17, 17, 17)).reshape(3, -1).T / 16
    values = fn(rgb).reshape(17, 17, 17, 3)
    return RegularGridInterpolator([np.linspace(0, 255, 17)] * 3, values * 255)


class ModelTests(unittest.TestCase):
    def test_lab_pairs(self):
        a = np.array([[50, 2.6772, -79.7751], [50, 3.1571, -77.2803], [50, 0, 0]])
        b = np.array([[50, 0, -82.7485], [50, 0, -82.7485], [50, -1, 2]])
        assert_allclose(delta_lab(a, b), [2.0425, 2.8615, 2.3669], atol=0.00005)
        assert_allclose(delta_lab(a, b), delta_lab(b, a))

    def test_inverse_and_interpolation(self):
        rng = np.random.default_rng(6700)
        rgb = rng.uniform(0, 255, (1000, 3))
        assert_allclose(decode(encode(rgb)), rgb, atol=1e-10)
        assert_allclose(predict(rgb, np.zeros(SHAPE)), rgb, atol=1e-10)
        points = np.vstack(([0, 0, 0], [4, 8, 8], rng.random((300, 3)) * [4, 8, 8]))
        grid = rng.integers(-63, 64, size=SHAPE)
        reference = RegularGridInterpolator(
            [np.arange(n) for n in SHAPE[1:]],
            grid.transpose(1, 2, 3, 0),
        )
        assert_allclose(stencil(points) @ grid.reshape(3, -1).T, reference(points), atol=1e-10)

    def test_channel_order(self):
        grid = np.zeros(SHAPE)
        grid[1, 0, 4, 4] = 10
        out = predict(np.array([[0, 0, 0], [64, 64, 64]]), grid)
        self.assertGreater(out[0, 2], 4)
        assert_allclose(out[0, :2], 0)
        assert_allclose(out[1], 64)

    def test_mixed_fit(self):
        cube = synthetic_cube(mixed_target)
        result = fit(cube, synthetic_base())
        report = diagnostics(cube, result)
        self.assertLessEqual(abs(result.grid.astype(int)).max(), 63)
        self.assertEqual(result.body, synthetic_base())
        self.assertEqual(report["rgb"]["n"], 16384)
        self.assertLess(report["rgb"]["median"], 0.4)
        self.assertLess(report["rgb"]["p95"], 3.7)
        self.assertLess(report["dark"]["p95"], 2.1)

    def test_neutral_seed_budget_and_failures(self):
        cube = synthetic_cube(lambda x: x)
        args = (cube, np.zeros(SHAPE), np.linspace(0, 255, 129), 1)
        seed = SimpleNamespace(x=np.zeros(6), status=0, cost=0, message="test")
        with patch("pblook.fit.least_squares", return_value=seed):
            (_, values), limited = refine_neutrals(*args)
            self.assertTrue(limited)
            assert_array_equal(values, 0)
            seed.cost = np.nan
            with self.assertRaisesRegex(RuntimeError, "non-finite"):
                refine_neutrals(*args)
            seed.status = -1
            with self.assertRaisesRegex(RuntimeError, "fit failed"):
                refine_neutrals(*args)

    def test_chroma_limit_and_opt_in_curve(self):
        cube = synthetic_cube(lambda x: x * [0.9, 0.95, 0.8] + [0, 0, 0.18])
        base = synthetic_base()
        for toe, variant in [(False, "neutral"), (True, "toe")]:
            result = fit(cube, base, toe)
            report = diagnostics(cube, result)
            self.assertEqual(result.variant, variant)
            self.assertGreater(report["requested_black_Y_Cb_Cr"][1], 63)
            self.assertLess(report["black"], 1)
            self.assertLess(report["rgb"]["median"], 0.2)
            expected = bytearray(base)
            for i in range(14):
                table = pb.curve(result.body, i)
                self.assertTrue(np.all(table[1:] >= table[:-1]))
                self.assertEqual(table[1] > pb.curve(base, i)[1], toe)
                pb.curve(expected, i)[1:32] = table[1:32]
            self.assertEqual(result.body, bytes(expected))


class FileTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.source = self.folder / "input"
        self.source.mkdir()
        self.cube = self.source / "测试.CUBE"
        self.cube.write_text(identity(), encoding="utf-8")
        self.output = self.folder / "out"
        self.base = self.folder / "template.pblook"
        self.grid = np.zeros(SHAPE, dtype=np.int8)
        self.template = pb.pack(synthetic_base(), self.grid, "恒等", "ID", "对照", 0)
        self.base.write_bytes(self.template)

    def test_cube_order_sizes_and_comments(self):
        for size in (17, 33, 65):
            with self.cube.open("w", encoding="utf-8-sig") as out:
                out.write(f"LUT_3D_SIZE {size}  # red first\n")
                rgb = np.indices((size, size, size)).reshape(3, -1).T[:, ::-1] / (size - 1)
                np.savetxt(out, rgb, fmt="%.9e")
            x = np.array([[11, 15, 99], [1, 255, 23], [0, 0, 0]])
            assert_allclose(read_cube(self.cube)(x), x)

    def test_invalid_cube(self):
        valid = identity()
        for text in [
            "",
            valid[:-100],
            valid + "0 0 0\n",
            "LUT_3D_SIZE 17\n" + valid,
            "LUT_1D_SIZE 17\n" + valid,
            valid.replace("DOMAIN_MAX 1", "DOMAIN_MAX 2"),
            valid.replace("LUT_3D_SIZE 17", "LUT_3D_SIZE 1024"),
            valid.replace("1.000000000", "nan", 1),
            valid.replace("1.000000000", "1.1", 1),
        ]:
            self.cube.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                read_cube(self.cube)

    def test_signed_layout_and_metadata(self):
        self.grid[0, 0, 0, 0] = -63
        self.grid[2, -1, -1, -1] = 63
        data = pb.pack(synthetic_base(), self.grid, "外观", "Q+2", "说明", 321)
        self.assertEqual(struct.unpack_from("<8s4I", data), (b"PBLF0001", 2, 31, 2, len(data)))
        self.assertEqual(struct.unpack_from("<I", data, 24)[0], zlib.crc32(data[64:]))
        self.assertEqual(struct.unpack_from("<2I", data, 168), (321, 494))
        self.assertEqual(data[152:168], sha256("外观".encode() + data[686:11246]).digest()[:16])
        self.assertEqual(set(data[192:686]), {0, 255})
        self.assertEqual((data[686], data[1900]), (193, 63))
        self.assertEqual(data[1901:11246], synthetic_base()[1215:])
        self.assertEqual(pb.unpack(data), data[686:11246])
        self.grid[0, 0, 0, 0] = -64
        with self.assertRaises(ValueError):
            pb.pack(synthetic_base(), self.grid, "外观", "ID", "说明", 0)

    def test_header_crc_identity_and_fields(self):
        for index in (0, 32, 48, 152, 686, 11246):
            bad = bytearray(self.template)
            bad[index] ^= 1
            if index == 152:
                struct.pack_into("<I", bad, 24, zlib.crc32(bad[64:]))
            with self.assertRaises(ValueError):
                pb.unpack(bad)
        with self.assertRaisesRegex(ValueError, "unknown base"):
            pb.read_identity(self.base)
        for fields in [
            ("ID", "ID", "ok"),
            ("超" * 22, "ID", "ok"),
            ("色", "A/B", "ok"),
            ("色", "ABCD1", "ok"),
            ("色", "A", " "),
            ("色", "A", "x\u202ez"),
        ]:
            with self.assertRaises(ValueError):
                pb.validate_fields(*fields)

    def cli(self, *args):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return main([str(arg) for arg in args])

    def test_cli_batch_and_no_overwrite(self):
        second = self.source / "B.cube"
        self.assertEqual(self.cli("identity", second), 0)
        self.assertEqual(self.cli("identity", second), 1)
        args = ("convert", self.source, "--base", self.base, "-o", self.output)
        with patch.object(pb, "IDENTITY_SHA256", sha256(synthetic_base()).hexdigest()):
            self.assertEqual(self.cli(*args), 0)
            self.assertEqual(self.cli(*args), 1)
        report = json.loads((self.output / "report.json").read_text(encoding="utf-8"))
        self.assertEqual([item["label"] for item in report["files"]], ["L001", "L002"])
        for item in report["files"]:
            self.assertEqual(item["web_error_field"], 0)
            self.assertEqual(item["predicted"]["rgb"]["p95"], 0)
            assert_array_equal(pb.unpack((self.output / item["output"]).read_bytes()), synthetic_base())
        self.assertEqual(self.base.read_bytes(), self.template)

    def test_single_file_and_api_agree(self):
        with patch.object(pb, "IDENTITY_SHA256", sha256(synthetic_base()).hexdigest()):
            data, record = Converter(self.base).convert(self.cube, name="示例", label="Q+2")
            self.assertFalse(self.output.exists())
            result = self.cli(
                "convert",
                self.cube,
                "--base",
                self.base,
                "-o",
                self.output,
                "--name",
                "示例",
                "--label",
                "Q+2",
            )
        self.assertEqual(result, 0)
        self.assertEqual((self.output / "PBL_Q+2.pblook").read_bytes(), data)
        report = json.loads((self.output / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["files"], [{**record, "output": "PBL_Q+2.pblook"}])

    def test_bad_second_file_leaves_no_output(self):
        (self.source / "缺表.cube").write_text("invalid", encoding="utf-8")
        with patch.object(pb, "IDENTITY_SHA256", sha256(synthetic_base()).hexdigest()):
            result = self.cli("convert", self.source, "--base", self.base, "-o", self.output)
        self.assertEqual(result, 1)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
