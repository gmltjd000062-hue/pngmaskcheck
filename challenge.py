"""Reproduce the PNG challenges using temporary numeric samples."""

import argparse
import base64
import hashlib
import json
import platform
import statistics
import tempfile
import time
from dataclasses import asdict
from pathlib import Path

import PIL
from PIL import Image

from pngmaskcheck import compare
from pngmaskcheck_receipt import RECEIPT_SIZE, compare_receipts, make_answer, make_receipt

WIDTH, HEIGHT = 7680, 4320
# Public test vector only. Real jobs use a fresh, private key.
TEST_KEY = bytes(range(32))
FOUR = ((19, 27), (6131, 888), (1176, 3167), (7575, 4205))
AMBIGUOUS = (6436343, 5237551, 7228852, 10330601, 12540230)
CASES = {
    "allowed": (),
    "four": tuple(y * WIDTH + x for x, y in FOUR),
    "scratch": tuple(1000 * WIDTH + x for x in range(1000, 1024)),
    "grid": tuple(
        a + 529 * b + 12167 * c + 279841 * d
        for a in (0, 7, 14, 21)
        for b in (0, 10)
        for c in (0, 8)
        for d in (0, 2, 4)
    ),
    "ambiguous": AMBIGUOUS,
    "ambiguous_plus_origin": (*AMBIGUOUS, 0),
}


def write_sample(path, mode, data, size):
    with Image.frombytes(mode, size, data) as image:
        image.save(path, compress_level=1)


def make_inputs(folder, size):
    """Allow the central quarter. A repeated numeric row keeps disk use small."""
    master = folder / "master.png"
    mask = folder / "selection.png"
    width, height = size
    black = bytes(width)
    center = bytes(width // 4) + b"\xff" * (width // 2) + bytes(width // 4)
    margin = black * (height // 4)
    write_sample(mask, "L", margin + center * (height // 2) + margin, size)
    row = bytes(
        value
        for x in range(width)
        for value in (x % 256, (17 * x + 3) % 256, (x // 37) % 256, 0 if x % 19 == 0 else 255)
    )
    write_sample(master, "RGBA", row * height, size)
    return master, mask, row


def write_candidate(path, row, indices, size):
    # Replace every sample inside the mask. Protected changes are single-bit flips.
    width, height = size
    middle = row[:width] + bytes(2 * width) + row[3 * width :]
    margin = row * (height // 4)
    data = bytearray(margin + middle * (height // 2) + margin)
    for k, index in enumerate(indices):
        data[4 * index + k % 4] ^= 1
    write_sample(path, "RGBA", bytes(data), size)


def measure(path, mask):
    start = time.perf_counter()
    receipt = make_receipt(path, [mask], key=TEST_KEY)
    return receipt, round(time.perf_counter() - start, 4)


def run(folder, export, *, ultra=False):
    size = (15360, 8640) if ultra else (WIDTH, HEIGHT)
    width, height = size
    cases = CASES
    if ultra:
        # Fixed before running the large experiment. The last index forces
        # all six position digits to participate in the encoding.
        cases = {"four_16k": (0, width - 1, width * (height - 1), width * height - 1)}
    original, mask, row = make_inputs(folder, size)
    reference, baseline_seconds = measure(original, mask)
    results = {}
    if export:
        (export / ("baseline_16k.pmc" if ultra else "baseline.pmc")).write_bytes(reference)
    for name, indices in cases.items():
        path = folder / f"{name}.png"
        write_candidate(path, row, indices, size)
        check = compare(original, path, [mask])
        if (
            check.outside_changed != len(indices)
            or check.outside_pixels != 3 * width * height // 4
        ):
            raise AssertionError(f"direct check disagrees for {name}")
        candidate, seconds = measure(path, mask)
        if export:
            (export / f"{name}.pmc").write_bytes(candidate)
        durations = []
        for _ in range(11):
            start = time.perf_counter_ns()
            result = compare_receipts(reference, candidate, expand=True)
            durations.append((time.perf_counter_ns() - start) / 1_000_000)
        expected = tuple((i % width, i // width) for i in sorted(indices))
        follow_up = None
        if name.startswith("ambiguous"):
            if result.reason != "ambiguous" or result.coordinates or result.questions != 1:
                raise AssertionError("ambiguous support was not withheld")
            start = time.perf_counter()
            left = make_answer(original, reference, candidate, [mask], key=TEST_KEY)
            right = make_answer(path, reference, candidate, [mask], key=TEST_KEY)
            resolved = compare_receipts(reference, candidate, answers=(left, right))
            if resolved.coordinates != expected or resolved.status != "fail":
                raise AssertionError(f"incorrect answer resolution for {name}")
            follow_up = {
                "both_sides_seconds": round(time.perf_counter() - start, 4),
                "answer_bytes": [len(left), len(right)],
                "coordinates": resolved.coordinates,
            }
            if export:
                (export / f"{name}-left.pma").write_bytes(left)
                (export / f"{name}-right.pma").write_bytes(right)
        elif result.coordinates != expected or result.status != ("fail" if indices else "pass"):
            raise AssertionError(f"incorrect localization for {name}")
        results[name] = {
            "source_changes": len(indices),
            "receipt_sha256": hashlib.sha256(candidate).hexdigest(),
            "encode_seconds": seconds,
            "median_decode_ms": round(statistics.median(durations), 3),
            "result": asdict(result),
            "follow_up": follow_up,
        }
    return {
        "python": platform.python_version(),
        "pillow": PIL.__version__,
        "platform": platform.system(),
        "bytes_per_receipt": RECEIPT_SIZE,
        "reference_sha256": hashlib.sha256(reference).hexdigest(),
        "reference_encode_seconds": baseline_seconds,
        "cases": results,
    }


def bundle_lab(folder, ultra_folder=None, *, destination=None):
    """Package only the synthetic challenge outputs and the independent browser reader."""
    source = Path(__file__).resolve().parent
    html = (source / "receipt-lab.html").read_text(encoding="utf-8")
    codec = (source / "receipt-codec.js").read_text(encoding="utf-8")
    files = [folder / f"{case}.pmc" for case in ["baseline", *CASES]]
    if ultra_folder:
        files.extend(ultra_folder / f"{case}_16k.pmc" for case in ("baseline", "four"))
    for case in ("ambiguous", "ambiguous_plus_origin"):
        files.extend(folder / f"{case}-{side}.pma" for side in ("left", "right"))
    samples = {path.stem: base64.b64encode(path.read_bytes()).decode("ascii") for path in files}
    html = html.replace('<script src="receipt-codec.js"></script>', f"<script>{codec}</script>")
    html = html.replace(
        'type="application/json">{}</script>',
        'type="application/json">' + json.dumps(samples) + "</script>",
    )
    output = destination or folder / "receipt-lab.html"
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(html)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, help="new directory for public demo receipts")
    parser.add_argument(
        "--ultra",
        action="store_true",
        help="16K four-corner case, several GiB of free memory required",
    )
    parser.add_argument(
        "--include-ultra",
        action="store_true",
        help="include the 16K case in the exported 8K lab",
    )
    args = parser.parse_args()
    if args.include_ultra and (args.ultra or not args.export):
        parser.error("--include-ultra requires --export and the normal 8K mode")
    if args.export:
        args.export.mkdir()
    with tempfile.TemporaryDirectory() as temp:
        results = run(Path(temp), args.export, ultra=args.ultra)
    if args.include_ultra:
        with tempfile.TemporaryDirectory() as temp:
            results["ultra"] = run(Path(temp), args.export, ultra=True)
    if args.export and not args.ultra:
        bundle_lab(args.export, args.export if args.include_ultra else None)
    print(json.dumps(results, indent=2))
