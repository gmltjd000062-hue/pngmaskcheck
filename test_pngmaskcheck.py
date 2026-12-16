"""End-to-end tests for the pngmaskcheck command-line interface."""

import hashlib
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

from PIL import Image


class PngMaskCheckTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.master = self.directory / "원본 이미지.png"
        self.candidate = self.directory / "후보 [이미지].png"

    def write_png(self, path, mode, size, pixels):
        with Image.new(mode, size) as image:
            image.putdata(pixels)
            image.save(path, format="PNG")

    def run_cli(self, *options):
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "pngmaskcheck",
                str(self.master),
                str(self.candidate),
                *options,
                "--json",
            ],
            cwd=Path(__file__).resolve().parent,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=15,
        )

    def result(self, expected_code, *options):
        completed = self.run_cli(*options)
        self.assertEqual(
            completed.returncode,
            expected_code,
            f"stdout: {completed.stdout}\nstderr: {completed.stderr}",
        )
        return json.loads(completed.stdout)

    def assert_invalid(self, *options):
        completed = self.run_cli(*options)
        self.assertEqual(
            completed.returncode,
            2,
            f"stdout: {completed.stdout}\nstderr: {completed.stderr}",
        )
        self.assertNotIn("Traceback", completed.stdout + completed.stderr)
        self.assertEqual(json.loads(completed.stderr)["status"], "error")

    def test_identical_images_and_verified_master_hash(self):
        for mode, pixel in (
            ("L", 13),
            ("LA", (13, 0)),
            ("RGB", (1, 13, 255)),
            ("RGBA", (1, 13, 255, 0)),
        ):
            with self.subTest(mode=mode):
                self.write_png(self.master, mode, (2, 1), [pixel, pixel])
                self.write_png(self.candidate, mode, (2, 1), [pixel, pixel])
                original = self.master.read_bytes()
                candidate = self.candidate.read_bytes()
                digest = hashlib.sha256(original).hexdigest()
                report = self.result(0, "--master-sha256", digest)
                expected = {
                    "status": "pass",
                    "width": 2,
                    "height": 1,
                    "mode": mode,
                    "master_sha256": digest,
                    "candidate_sha256": hashlib.sha256(candidate).hexdigest(),
                    "outside_pixels": 2,
                    "outside_changed": 0,
                    "inside_changed": 0,
                    "outside_mae": 0,
                    "outside_bbox": None,
                    "first_difference": None,
                    "max_delta": 0,
                }
                for field, value in expected.items():
                    self.assertEqual(report[field], value, field)
                self.assertEqual(self.master.read_bytes(), original)
                self.assertEqual(self.candidate.read_bytes(), candidate)

    def test_rgba_changes_include_hidden_rgb_and_alpha(self):
        self.write_png(self.master, "RGBA", (3, 2), [(0, 0, 0, 0)] * 6)
        self.write_png(
            self.candidate,
            "RGBA",
            (3, 2),
            [
                (0, 0, 0, 0),
                (10, 0, 0, 0),
                (0, 0, 0, 0),
                (0, 0, 0, 50),
                (0, 0, 0, 0),
                (0, 0, 0, 0),
            ],
        )
        report = self.result(1)
        self.assertEqual(report["status"], "fail")
        self.assertEqual(report["outside_pixels"], 6)
        self.assertEqual(report["outside_changed"], 2)
        self.assertEqual(report["inside_changed"], 0)
        self.assertEqual(report["outside_bbox"], [0, 0, 2, 2])
        self.assertEqual(report["first_difference"], [1, 0])
        self.assertEqual(report["outside_mae"], 60 / (6 * 4))
        self.assertEqual(report["max_delta"], 50)

    def test_single_alpha_step_is_a_violation(self):
        clear = (0, 0, 0, 0)
        self.write_png(self.master, "RGBA", (2, 1), [clear, clear])
        self.write_png(self.candidate, "RGBA", (2, 1), [clear, (0, 0, 0, 1)])
        report = self.result(1)
        self.assertEqual(report["first_difference"], [1, 0])
        self.assertEqual(report["outside_changed"], 1)
        self.assertEqual(report["outside_mae"], 1 / 8)

    def test_16_bit_rgb_cannot_pass_after_implicit_downsampling(self):
        def chunk(kind, payload):
            crc = zlib.crc32(kind + payload)
            return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)

        self.write_png(self.master, "RGB", (1, 1), [(0, 0, 0)])
        header = struct.pack(">IIBBBBB", 1, 1, 16, 2, 0, 0, 0)
        scanline = struct.pack(">BHHH", 0, 1, 0, 0)
        self.candidate.write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(scanline))
            + chunk(b"IEND", b"")
        )
        with Image.open(self.candidate) as image:
            self.assertEqual(image.size, (1, 1))
            image.load()
        self.assert_invalid()

    def test_reencoding_same_pixels_passes_but_color_key_is_rejected(self):
        with Image.new("RGB", (16, 16), (12, 34, 56)) as image:
            image.save(self.master, compress_level=0)
            image.save(self.candidate, compress_level=9)
            report = self.result(0)
            self.assertNotEqual(report["master_sha256"], report["candidate_sha256"])
            self.assertEqual(report["outside_changed"], 0)
            image.save(self.candidate, transparency=(12, 34, 56))
            self.assert_invalid()

    def test_union_counts_overlaps_once_and_excludes_allowed_deltas(self):
        self.write_png(self.master, "LA", (3, 2), [(255, 0)] * 6)
        self.write_png(
            self.candidate,
            "LA",
            (3, 2),
            [(0, 255), (30, 0), (50, 0), (255, 0), (251, 2), (255, 0)],
        )
        first = self.directory / "허용 1.png"
        second = self.directory / "허용 2.png"
        self.write_png(first, "1", (3, 2), [255, 255, 0, 0, 0, 0])
        self.write_png(second, "L", (3, 2), [0, 1, 200, 0, 0, 0])
        report = self.result(1, "--mask", str(first), "-m", str(second))
        self.assertEqual(
            report["mask_sha256"],
            [hashlib.sha256(path.read_bytes()).hexdigest() for path in (first, second)],
        )
        self.assertEqual(report["outside_pixels"], 3)
        self.assertEqual(report["outside_changed"], 1)
        self.assertEqual(report["inside_changed"], 3)
        self.assertEqual(report["outside_bbox"], [1, 1, 2, 2])
        self.assertEqual(report["first_difference"], [1, 1])
        self.assertEqual(report["outside_mae"], 6 / (3 * 2))
        self.assertEqual(report["max_delta"], 4)

        third = self.directory / "허용 3.png"
        self.write_png(third, "L", (3, 2), [0, 0, 0, 0, 1, 0])
        report = self.result(
            0,
            "--mask",
            str(first),
            "-m",
            str(second),
            "-m",
            str(third),
        )
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["outside_pixels"], 2)
        self.assertEqual(report["outside_changed"], 0)
        self.assertEqual(report["inside_changed"], 4)
        self.assertEqual(report["outside_mae"], 0)

    def test_entire_mask_reports_no_coverage(self):
        self.write_png(self.master, "L", (2, 1), [0, 0])
        self.write_png(self.candidate, "L", (2, 1), [0, 255])
        mask = self.directory / "mask.png"
        self.write_png(mask, "L", (2, 1), [1, 255])
        report = self.result(3, "--mask", str(mask))
        self.assertEqual(report["status"], "no_coverage")
        self.assertEqual(report["outside_pixels"], 0)
        self.assertEqual(report["outside_changed"], 0)
        self.assertEqual(report["inside_changed"], 1)
        for field in ("outside_mae", "max_delta", "outside_bbox", "first_difference"):
            self.assertIsNone(report[field], field)

    def test_first_end_chunk_must_finish_the_file(self):
        self.write_png(self.master, "L", (1, 1), [0])
        data = self.master.read_bytes()
        for suffix in (data, data[-12:], b"extra" + data[-12:]):
            with self.subTest(trailing_bytes=len(suffix)):
                self.candidate.write_bytes(data + suffix)
                self.assert_invalid()

    def test_marker_inside_chunk_data_is_not_a_file_boundary(self):
        self.write_png(self.master, "L", (1, 1), [0])
        data = self.master.read_bytes()
        payload = data[-12:]
        kind = b"vpAg"
        chunk = struct.pack(">I", len(payload)) + kind + payload
        chunk += struct.pack(">I", zlib.crc32(kind + payload))
        self.candidate.write_bytes(data[:-12] + chunk + data[-12:])
        self.assertEqual(self.result(0)["outside_changed"], 0)

    def test_bad_candidates_are_rejected(self):
        self.write_png(self.master, "L", (2, 2), [0] * 4)
        for name, mode, size, pixel in (
            ("width", "L", (3, 2), 0),
            ("height", "L", (2, 3), 0),
            ("mode", "RGB", (2, 2), (0, 0, 0)),
            ("palette", "P", (2, 2), 0),
            ("1-bit", "1", (2, 2), 0),
            ("16-bit", "I;16", (2, 2), 0),
        ):
            with self.subTest(candidate=name):
                self.write_png(self.candidate, mode, size, [pixel] * (size[0] * size[1]))
                self.assert_invalid()

        with self.subTest(candidate="APNG"):
            with Image.new("L", (2, 2), 0) as frame, Image.new("L", (2, 2), 255) as next_frame:
                frame.save(self.candidate, save_all=True, append_images=[next_frame])
            with Image.open(self.candidate) as apng:
                self.assertEqual(apng.n_frames, 2)
            self.assert_invalid()

        with self.subTest(candidate="truncated PNG"):
            self.candidate.write_bytes(self.master.read_bytes()[:40])
            self.assert_invalid()

        with self.subTest(candidate="missing IEND checksum"):
            self.candidate.write_bytes(self.master.read_bytes()[:-4])
            self.assert_invalid()

        with self.subTest(candidate="non-PNG with PNG suffix"):
            with Image.new("L", (2, 2)) as image:
                image.save(self.candidate, format="BMP")
            self.assert_invalid()

    def test_bad_masks_and_master_hashes_are_rejected(self):
        for path in (self.master, self.candidate):
            self.write_png(path, "L", (2, 1), [0, 0])
        mask = self.directory / "mask.png"
        with self.subTest(mask="missing"):
            self.assert_invalid("--mask", str(mask))
        with self.subTest(mask="wrong mode"):
            self.write_png(mask, "RGB", (2, 1), [(0, 0, 0)] * 2)
            self.assert_invalid("--mask", str(mask))
        with self.subTest(mask="wrong size"):
            self.write_png(mask, "L", (1, 2), [0, 0])
            self.assert_invalid("--mask", str(mask))
        for digest in ("0" * 64, "z" * 64):
            with self.subTest(digest=digest):
                self.assert_invalid("--master-sha256", digest)


if __name__ == "__main__":
    unittest.main()
