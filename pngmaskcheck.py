"""Check that a PNG edit changed only pixels allowed by its masks."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import zlib
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from PIL import Image, ImageChops


class InputError(ValueError):
    """The inputs cannot be compared without losing information."""


@dataclass(frozen=True)
class Report:
    status: str
    width: int
    height: int
    mode: str
    master_sha256: str
    candidate_sha256: str
    mask_sha256: tuple[str, ...]
    outside_pixels: int
    outside_changed: int
    inside_changed: int
    outside_mae: float | None
    max_delta: int | None
    outside_bbox: tuple[int, int, int, int] | None
    first_difference: tuple[int, int] | None


def _has_final_iend(data: bytes) -> bool:
    """Follow chunk lengths so a marker inside a payload cannot end the file."""
    offset = 8  # Skip the PNG signature checked by Pillow.
    while offset + 12 <= len(data):
        length = int.from_bytes(data[offset : offset + 4], "big")
        if data[offset + 4 : offset + 8] == b"IEND":
            return (
                length == 0
                and offset + 12 == len(data)
                and data[offset + 8 :] == b"\xaeB\x60\x82"
            )
        offset += length + 12  # Length, type, payload and CRC.
    return False


def _read_png(path: Path, *, mask: bool = False) -> tuple[Image.Image, str]:
    """Verify and decode the same snapshot that we hash."""
    try:
        data = path.read_bytes()
        with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
            if image.get_format_mimetype() == "image/apng" or image.n_frames != 1:
                raise InputError(f"{path}: animated PNG is unsupported")
            if "transparency" in image.info:
                raise InputError(f"{path}: color-key transparency is unsupported")
            # Pillow can expose a 16-bit RGB PNG as 8-bit RGB. Read the IHDR
            # bit depth before decoding so small differences cannot disappear.
            depth = data[24]
            if mask:
                if image.mode not in ("1", "L") or depth not in (1, 8):
                    raise InputError(f"{path}: expected a 1-bit or 8-bit grayscale mask")
            elif depth != 8 or image.mode not in ("L", "LA", "RGB", "RGBA"):
                raise InputError(f"{path}: expected an 8-bit L, LA, RGB or RGBA PNG")
            image.verify()

        # Pillow verifies up to the first IEND header, even with another PNG after it.
        if not _has_final_iend(data):
            raise InputError(f"{path}: invalid PNG end marker or trailing bytes")
        with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
            image.load()
            return image.copy(), hashlib.sha256(data).hexdigest()
    except InputError:
        raise
    except (
        OSError,
        SyntaxError,
        ValueError,
        EOFError,
        zlib.error,
        Image.DecompressionBombError,
    ) as exc:
        raise InputError(f"{path}: cannot read PNG ({exc})") from exc


def _protected_pixels(
    size: tuple[int, int], masks: Iterable[Path]
) -> tuple[Image.Image, tuple[str, ...]]:
    protected = Image.new("L", size, 255)
    hashes = []
    for path in masks:
        mask, digest = _read_png(Path(path), mask=True)
        if mask.size != size:
            raise InputError(f"{path}: expected mask size {size}, got {mask.size}")
        allowed = mask.convert("L").point([0] + [255] * 255)
        protected.paste(0, mask=allowed)
        hashes.append(digest)
    return protected, tuple(hashes)


def compare(
    master: Path,
    candidate: Path,
    masks: Iterable[Path] = (),
    *,
    master_sha256: str | None = None,
) -> Report:
    """Compare decoded samples. Each nonzero mask pixel permits a change."""
    original, original_hash = _read_png(Path(master))
    if master_sha256 is not None and original_hash != master_sha256.lower():
        raise InputError("master SHA-256 mismatch")
    edited, edited_hash = _read_png(Path(candidate))
    if original.size != edited.size or original.mode != edited.mode:
        raise InputError(
            f"expected {original.size} {original.mode}, got {edited.size} {edited.mode}"
        )

    protected, mask_hashes = _protected_pixels(original.size, masks)
    outside_pixels = protected.histogram()[255]
    channel_count = len(original.getbands())
    largest_change = Image.new("L", original.size)
    absolute_error = 0
    # Reduce channels explicitly. Treating alpha as a visibility mask would
    # hide RGB changes on transparent pixels and some unchanged-alpha edits.
    for channel in original.getbands():
        delta = ImageChops.difference(original.getchannel(channel), edited.getchannel(channel))
        histogram = delta.histogram(mask=protected)
        absolute_error += sum(value * count for value, count in enumerate(histogram))
        largest_change = ImageChops.lighter(largest_change, delta)

    pixel_count = original.width * original.height
    total_changed = pixel_count - largest_change.histogram()[0]
    outside_delta = ImageChops.multiply(largest_change, protected)
    outside_changed = pixel_count - outside_delta.histogram()[0]
    bounds = outside_delta.getbbox()
    first = None
    if bounds:
        left, top, right, _ = bounds
        first_row = outside_delta.crop((left, top, right, top + 1))
        first = (left + first_row.getbbox()[0], top)

    status = "fail" if outside_changed else "pass"
    if outside_pixels == 0:
        status = "no_coverage"
    return Report(
        status=status,
        width=original.width,
        height=original.height,
        mode=original.mode,
        master_sha256=original_hash,
        candidate_sha256=edited_hash,
        mask_sha256=mask_hashes,
        outside_pixels=outside_pixels,
        outside_changed=outside_changed,
        inside_changed=total_changed - outside_changed,
        outside_mae=absolute_error / (outside_pixels * channel_count)
        if outside_pixels
        else None,
        max_delta=outside_delta.getextrema()[1] if outside_pixels else None,
        outside_bbox=bounds,
        first_difference=first,
    )


def _summary(report: Report) -> str:
    lines = [
        f"{report.status.upper()}  {report.width}x{report.height} {report.mode}",
        f"Changed inside masks: {report.inside_changed}",
    ]
    if report.outside_pixels:
        lines.append(
            f"Changed outside masks: {report.outside_changed}/{report.outside_pixels}"
            f"  MAE: {report.outside_mae:.8g}  Max delta: {report.max_delta}"
        )
        if report.first_difference:
            lines.append(
                f"First change: {report.first_difference}  Bounds: {report.outside_bbox}"
            )
    else:
        lines.append("No protected pixels. The masks cover the entire image.")
    lines.append(f"Master SHA-256: {report.master_sha256}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("master", type=Path, help="original PNG")
    parser.add_argument("candidate", type=Path, help="PNG to check against the original")
    parser.add_argument(
        "-m",
        "--mask",
        action="append",
        default=[],
        type=Path,
        help="grayscale PNG (nonzero permits edits). Repeat to combine masks",
    )
    parser.add_argument("--master-sha256", help="require this exact original file digest")
    parser.add_argument("--json", action="store_true", help="print a machine-readable report")
    args = parser.parse_args(argv)
    try:
        report = compare(
            args.master, args.candidate, args.mask, master_sha256=args.master_sha256
        )
    except InputError as exc:
        if args.json:
            print(json.dumps({"status": "error", "error": str(exc)}), file=sys.stderr)
        else:
            print(f"pngmaskcheck: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(asdict(report), indent=2) if args.json else _summary(report))
    return {"pass": 0, "fail": 1, "no_coverage": 3}[report.status]


if __name__ == "__main__":
    sys.exit(main())
