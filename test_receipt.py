"""Test receipts against independently computed protected-pixel differences."""

import random
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from pngmaskcheck import InputError
from pngmaskcheck_receipt import compare_receipts, make_receipt


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.master = self.directory / "\uc6d0\ubcf8 \uc774\ubbf8\uc9c0.png"
        self.candidate = self.directory / "\ud6c4\ubcf4 [\uc774\ubbf8\uc9c0].png"
        self.key = bytes(range(32))

    def write_png(self, path, mode, size, pixels):
        if mode == "L":
            pixels = [pixel[0] for pixel in pixels]
        with Image.new(mode, size) as image:
            image.putdata(pixels)
            image.save(path, format="PNG")

    def receipt(self, path, *masks):
        receipt = make_receipt(path, masks, key=self.key)
        self.assertIsInstance(receipt, bytes)
        self.assertEqual(len(receipt), 7880)
        return receipt

    def assert_difference(self, mode, size, before, after, allowed=(), masks=()):
        self.write_png(self.master, mode, size, before)
        self.write_png(self.candidate, mode, size, after)
        paths = (self.master, self.candidate, *masks)
        original = [path.read_bytes() for path in paths]
        reference = self.receipt(self.master, *masks)
        candidate = self.receipt(self.candidate, *masks)
        result = compare_receipts(reference, candidate)
        width, height = size
        differences = [
            (index, old, new)
            for index, (old, new) in enumerate(zip(before, after))
            if index not in allowed and old != new
        ]
        self.assertEqual((result.mode, result.width, result.height), (mode, *size))
        self.assertEqual(result.outside_pixels, width * height - len(allowed))
        if len(differences) > 4:
            self.assertEqual(result.status, "overflow")
            self.assertGreaterEqual(result.lower_bound, 5)
            self.assertEqual(result.coordinates, ())
        else:
            status = "pass" if result.outside_pixels else "no_coverage"
            if differences:
                status = "fail"
            self.assertEqual(result.status, status)
            coordinates = tuple((index % width, index // width) for index, _, _ in differences)
            changed_channels = tuple(
                band
                for channel, band in enumerate(mode)
                if any(old[channel] != new[channel] for _, old, new in differences)
            )
            self.assertEqual(result.coordinates, coordinates)
            self.assertEqual(result.changed_channels, changed_channels)
        if not differences:
            self.assertEqual(reference, candidate)
        self.assertEqual([path.read_bytes() for path in paths], original)

    def test_single_change_in_each_original_mode(self):
        for mode in ("L", "LA", "RGB", "RGBA"):
            with self.subTest(mode=mode):
                zero = (0,) * len(mode)
                after = tuple(range(1, len(mode) + 1))
                self.assert_difference(mode, (2, 2), [zero] * 4, [zero, zero, after, zero])

    def test_cancelling_changes_and_transparent_color(self):
        before = [(23, 0, 46, 0), (22, 46, 0, 0), (0, 0, 0, 0), (0, 0, 0, 1)]
        after = [(22, 46, 0, 0), (23, 0, 46, 0), (0, 0, 0, 1), (0, 0, 0, 0)]
        self.assert_difference("RGBA", (2, 2), before, after)

    def test_coordinates_at_base_23_boundary_and_first_six_positions(self):
        size = (25, 2)
        before = [(0,)] * 50
        for locations in ((0, 1, 2), (22, 23, 24, 25), (0, 1, 22, 23, 24), range(6)):
            with self.subTest(locations=locations):
                after = before.copy()
                for index, location in enumerate(locations, start=1):
                    after[location] = (23 * index,)
                self.assert_difference("L", size, before, after)

    def test_mask_union_uses_coverage_and_ignores_allowed_pixels(self):
        first = self.directory / "first.png"
        second = self.directory / "second.png"
        combined = self.directory / "union.png"
        size = (3, 2)
        self.write_png(first, "1", size, [255, 255, 0, 0, 0, 0])
        self.write_png(second, "L", size, [(value,) for value in (0, 1, 200, 0, 0, 0)])
        self.write_png(combined, "L", size, [(value,) for value in (1, 2, 3, 0, 0, 0)])
        masks = (first, second)
        before = [(0,)] * 6
        after = [(1,), (2,), (3,), (0,), (0,), (0,)]
        self.assert_difference("L", size, before, after, {0, 1, 2}, masks)
        self.assertEqual(
            self.receipt(self.master, *masks), self.receipt(self.candidate, combined)
        )
        self.assertEqual(
            self.receipt(self.master, *masks), self.receipt(self.master, second, first, first)
        )
        self.write_png(combined, "L", size, [(0,)] * 6)
        self.assertEqual(self.receipt(self.master, combined), self.receipt(self.master))
        after[4] = (200,)
        self.assert_difference("L", size, before, after, {0, 1, 2}, masks)

    def test_fully_allowed_images_have_no_coverage(self):
        mask = self.directory / "full.png"
        self.write_png(mask, "L", (2, 1), [(1,), (255,)])
        self.assert_difference("L", (2, 1), [(0,), (255,)], [(255,), (0,)], {0, 1}, (mask,))

    def test_invalid_inputs_and_incompatible_receipts(self):
        self.write_png(self.master, "L", (2, 1), [(0,), (1,)])
        reference = self.receipt(self.master)
        other_key = make_receipt(self.master, key=bytes(reversed(self.key)))
        mask = self.directory / "mask.png"
        self.write_png(mask, "L", (2, 1), [(255,), (0,)])
        other_coverage = self.receipt(self.master, mask)
        self.write_png(mask, "L", (2, 1), [(0,), (255,)])
        with self.assertRaises(InputError):
            compare_receipts(other_coverage, self.receipt(self.master, mask))
        self.write_png(self.candidate, "L", (1, 2), [(0,), (1,)])
        other_size = self.receipt(self.candidate)
        self.write_png(self.candidate, "LA", (2, 1), [(0, 0), (1, 0)])
        other_mode = self.receipt(self.candidate)
        corrupted = reference[:-1] + bytes([reference[-1] ^ 1])
        for label, invalid in (
            ("key", other_key),
            ("coverage", other_coverage),
            ("size", other_size),
            ("mode", other_mode),
            ("short", reference[:-1]),
            ("long", reference + b"\0"),
            ("corrupted", corrupted),
        ):
            with self.subTest(receipt=label), self.assertRaises(InputError):
                compare_receipts(reference, invalid)
        for length in (0, 31, 33):
            with self.subTest(key_length=length), self.assertRaises(InputError):
                make_receipt(self.master, key=bytes(length))
        self.write_png(mask, "L", (1, 2), [(0,), (0,)])
        for bad_mask in (mask, self.candidate, self.directory / "missing.png"):
            with self.subTest(mask=bad_mask.name), self.assertRaises(InputError):
                make_receipt(self.master, (bad_mask,), key=self.key)
        self.candidate.write_bytes(b"invalid PNG")
        with self.assertRaises(InputError):
            make_receipt(self.candidate, key=self.key)

    def test_seeded_small_cases(self):
        rng = random.Random(6928)
        size = (5, 3)
        mask = self.directory / "random.png"
        for mode in ("L", "LA", "RGB", "RGBA"):
            for changes in range(7):
                with self.subTest(mode=mode, changes=changes):
                    allowed = set(rng.sample(range(15), 4))
                    protected = sorted(set(range(15)) - allowed)
                    coverage = [
                        (rng.randrange(1, 256) if i in allowed else 0,) for i in range(15)
                    ]
                    self.write_png(mask, "L", size, coverage)
                    before = [tuple(rng.randrange(256) for _ in mode) for _ in range(15)]
                    after = before.copy()
                    for location in rng.sample(protected, changes) + sorted(allowed):
                        channels = rng.sample(range(len(mode)), rng.randint(1, len(mode)))
                        pixel = list(before[location])
                        for channel in channels:
                            pixel[channel] ^= rng.randrange(1, 256)
                        after[location] = tuple(pixel)
                    self.assert_difference(mode, size, before, after, allowed, (mask,))


if __name__ == "__main__":
    unittest.main()
