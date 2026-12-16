"""Cross-check the image operations against a direct pixel-by-pixel calculation."""

import random
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from pngmaskcheck import compare


def reference_result(width, channels, original, edited, masks):
    protected = 0
    inside_changed = 0
    violations = []
    total_error = 0
    maximum = 0
    for index in range(len(original) // channels):
        start = index * channels
        samples = range(start, start + channels)
        errors = [abs(original[i] - edited[i]) for i in samples]
        if any(mask[index] for mask in masks):
            inside_changed += int(any(errors))
            continue
        protected += 1
        total_error += sum(errors)
        maximum = max(maximum, max(errors))
        if any(errors):
            violations.append((index % width, index // width))

    bounds = None
    if violations:
        x_values, y_values = zip(*violations)
        bounds = (min(x_values), min(y_values), max(x_values) + 1, max(y_values) + 1)
    status = "fail" if violations else "pass"
    return {
        "status": status if protected else "no_coverage",
        "outside_pixels": protected,
        "outside_changed": len(violations),
        "inside_changed": inside_changed,
        "first_difference": violations[0] if violations else None,
        "outside_bbox": bounds,
        "outside_mae": total_error / (protected * channels) if protected else None,
        "max_delta": maximum if protected else None,
    }


class ReferenceTests(unittest.TestCase):
    def test_against_per_sample_arithmetic(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            for seed in range(200):
                mode = ("L", "LA", "RGB", "RGBA")[seed % 4]
                mask_count = (seed // 4) % 4
                with self.subTest(seed=seed, mode=mode, mask_count=mask_count):
                    self.check_case(folder, seed, mode, mask_count)

    def check_case(self, folder, seed, mode, mask_count):
        rng = random.Random(seed)
        width, height = rng.randint(1, 15), rng.randint(1, 10)
        count = width * height
        channels = Image.getmodebands(mode)
        original = rng.randbytes(count * channels)
        edited = bytearray(original)
        for _ in range(rng.randint(0, count)):
            edited[rng.randrange(len(edited))] = rng.randrange(256)
        masks = [
            bytes(rng.choice((0, 0, 0, 1, 22, 254, 255)) for _ in range(count))
            for _ in range(mask_count)
        ]
        expected = reference_result(width, channels, original, edited, masks)
        files = []
        for index, data in enumerate([original, bytes(edited), *masks]):
            path = folder / f"sample-{index}.png"
            image_mode = mode if index < 2 else "L"
            with Image.frombytes(image_mode, (width, height), data) as image:
                image.save(path)
            files.append(path)

        report = compare(files[0], files[1], files[2:])
        for field, value in expected.items():
            self.assertEqual(getattr(report, field), value, field)


if __name__ == "__main__":
    unittest.main()
