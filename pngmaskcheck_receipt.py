"""Fixed-size, mask-aware receipts for comparing two separately held PNGs."""

from __future__ import annotations

import hashlib
import hmac
import itertools
import math
import struct
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import ImageChops

from pngmaskcheck import InputError, _protected_pixels, _read_png

FIELD = 23
DIGITS = 6
LIMIT = 4
ROWS = LIMIT * (DIGITS - 1) + 1
MODES = ("L", "LA", "RGB", "RGBA")
MAGIC = b"PMCR1\r\n\x1a"
HEADER = struct.Struct(">8sIIIB3s")
TAG = 16
CONTEXT_SIZE = 32
CHECKSUM_SIZE = 32
PREFIX_SIZE = HEADER.size + CONTEXT_SIZE
RECEIPT_SIZE = PREFIX_SIZE + (4 + ROWS * FIELD) * TAG + CHECKSUM_SIZE
SEARCH_LIMIT = 120_000
QUESTION_LIMIT = 64
ANSWER_HEADER = struct.Struct(">8sBB2s32s")
ANSWER_MAGIC = b"PMCA1\r\n\x1a"
MAX_ANSWER_SIZE = ANSWER_HEADER.size + QUESTION_LIMIT * TAG + CHECKSUM_SIZE


@dataclass(frozen=True)
class ReceiptResult:
    status: str
    width: int
    height: int
    mode: str
    outside_pixels: int
    changed_channels: tuple[str, ...]
    coordinates: tuple[tuple[int, int], ...]
    lower_bound: int
    changed_buckets: tuple[int, ...]
    witnesses: tuple[tuple[int, int] | None, ...]
    reason: str | None
    questions: int
    answered: bool


def _weights(t: int, points: tuple[int, ...]) -> tuple[int, ...]:
    """Lagrange basis at t for six distinct evaluation points."""
    weights = []
    for i in points:
        others = [j for j in points if i != j]
        top = math.prod(t - j for j in others)
        bottom = math.prod(i - j for j in others)
        weights.append(top * pow(bottom, -1, FIELD) % FIELD)
    return tuple(weights)


SYSTEMATIC = tuple(range(DIGITS))
WEIGHTS = tuple(_weights(t, SYSTEMATIC) for t in range(ROWS))


def _dot(values: tuple[int, ...], weights: tuple[int, ...]) -> int:
    return sum(a * b for a, b in zip(values, weights)) % FIELD


@dataclass(frozen=True)
class _Plan:
    forced: dict[int, tuple[int, int]]
    unknown: tuple[int, ...] = ()
    reason: str | None = None


def _locate(hits: list[set[int]], size: int, expand: bool) -> _Plan:
    """Separate uniquely witnessed positions from those needing another comparison."""
    if len(hits) != ROWS or not all(hits):
        raise InputError("inconsistent bucket rows")
    if not expand and max(map(len, hits)) > LIMIT:
        return _Plan({}, reason="capacity")

    # Any six evaluations determine the polynomial. The six narrowest rows
    # minimize the Cartesian product without omitting a possible position.
    order = sorted(range(ROWS), key=lambda t: len(hits[t]))
    basis = tuple(order[:DIGITS])
    if math.prod(len(hits[t]) for t in basis) > SEARCH_LIMIT:
        return _Plan({}, reason="search_budget")
    weights = [_weights(t, basis) for t in range(ROWS)]
    owners: dict[tuple[int, int], int | None] = {}
    candidates = []
    for values in itertools.product(*(sorted(hits[t]) for t in basis)):
        if any(_dot(values, weights[t]) not in hits[t] for t in order[DIGITS:]):
            continue
        signature = [_dot(values, row) for row in weights]
        index = sum(signature[i] * FIELD**i for i in SYSTEMATIC)
        if index >= size:
            continue
        candidates.append(index)
        if not expand and len(candidates) > LIMIT:
            return _Plan({}, reason="capacity")
        for slot in enumerate(signature):
            owners[slot] = None if slot in owners else index

    if len(owners) != sum(map(len, hits)):
        raise InputError("changed buckets are inconsistent with the image bounds")
    # A position is forced only when a changed bucket has no other possible
    # owner. If even one candidate lacks a witness, withhold all coordinates.
    forced = {}
    for slot, owner in owners.items():
        if owner is not None:
            forced.setdefault(owner, slot)
    unknown = tuple(sorted(i for i in candidates if i not in forced))
    if len(unknown) > QUESTION_LIMIT:
        return _Plan(forced, reason="question_budget")
    return _Plan(forced, unknown, "ambiguous" if unknown else None)


BLOCK = FIELD**3


def _offset(number: int, weights: tuple[int, ...]) -> int:
    value = 0
    for weight in weights:
        number, digit = divmod(number, FIELD)
        value += digit * weight
    return value % FIELD


@lru_cache(maxsize=16)
def _gather_patterns(row: int, channels: int) -> tuple[struct.Struct, ...]:
    """Compile the low three digits once. Upper digits only rotate the buckets."""
    patterns: list[list[str]] = [[] for _ in range(FIELD)]
    cursors = [0] * FIELD
    low = WEIGHTS[row][:3]
    for index in range(BLOCK):
        b = _offset(index, low)
        skip = (index - cursors[b]) * channels
        patterns[b].append(f"{skip}x{channels}s")
        cursors[b] = index + 1
    return tuple(struct.Struct("".join(pattern)) for pattern in patterns)


def _row_groups(pixels: bytes, channels: int, row: int) -> Iterator[tuple[int, bytes]]:
    """Yield (bucket, payload) segments in raster order within each bucket."""
    if 0 < row < DIGITS:
        run = FIELD**row * channels
        for offset in range(0, len(pixels), run):
            yield (offset // run) % FIELD, pixels[offset : offset + run]
        return

    if len(pixels) >= BLOCK * channels:
        try:
            from pngmaskcheck_fast import fast_groups
        except ModuleNotFoundError as exc:
            if exc.name != "numpy":
                raise
        else:
            yield from fast_groups(pixels, channels, WEIGHTS[row])
            return

    block_bytes = BLOCK * channels
    blocks, tail = divmod(len(pixels), block_bytes)
    weights = WEIGHTS[row]
    if blocks:
        patterns = _gather_patterns(row, channels)
        for block in range(blocks):
            shift = _offset(block, weights[3:])
            for bucket, pattern in enumerate(patterns):
                segment = b"".join(pattern.unpack_from(pixels, block * block_bytes))
                yield (bucket + shift) % FIELD, segment
    for start in range(len(pixels) - tail, len(pixels), channels):
        yield _offset(start // channels, weights), pixels[start : start + channels]


def make_receipt(image: Path, masks: Iterable[Path] = (), *, key: bytes) -> bytes:
    """Encode one side of a comparison. Use a new shared 32-byte key for each job."""
    return _encode(image, masks, key)[0]


def _encode(image: Path, masks: Iterable[Path], key: bytes) -> tuple[bytes, bytes]:
    if not isinstance(key, bytes) or len(key) != 32:
        raise InputError("a 32-byte job key is required")
    source, _ = _read_png(Path(image))
    size = source.width * source.height
    if size > FIELD**DIGITS:
        raise InputError("image exceeds the PMCR1 position space")
    protected, _ = _protected_pixels(source.size, masks)
    count = protected.histogram()[255]
    channels = len(source.getbands())
    header = HEADER.pack(MAGIC, source.width, source.height, count, channels, bytes(3))
    context = hashlib.blake2b(header + protected.tobytes(), key=key, digest_size=32).digest()
    secret = hashlib.blake2b(b"K" + context, key=key, digest_size=32).digest()

    # Zero only the permitted samples in the in-memory comparison stream.
    # A raw channel operation preserves RGB underneath a zero alpha sample.
    source.paste(0, mask=ImageChops.invert(protected))
    pixels = source.tobytes()
    del source, protected
    body = bytearray(header + context)
    for channel in range(channels):
        digest = hashlib.blake2b(b"C" + bytes([channel]), key=secret, digest_size=TAG)
        digest.update(pixels[channel::channels])
        body.extend(digest.digest())
    body.extend(bytes((4 - channels) * TAG))

    for t in range(ROWS):
        groups = [
            hashlib.blake2b(b"B" + bytes([t, b]), key=secret, digest_size=TAG)
            for b in range(FIELD)
        ]
        for bucket, segment in _row_groups(pixels, channels, t):
            groups[bucket].update(segment)
        for digest in groups:
            body.extend(digest.digest())
    return bytes(body) + hashlib.sha256(body).digest(), pixels


def _validate(data: bytes) -> tuple[int, int, int, str]:
    if len(data) != RECEIPT_SIZE:
        raise InputError(f"expected a {RECEIPT_SIZE}-byte PMCR1 receipt")
    body, checksum = data[:-CHECKSUM_SIZE], data[-CHECKSUM_SIZE:]
    if not hmac.compare_digest(hashlib.sha256(body).digest(), checksum):
        raise InputError("receipt checksum mismatch")
    magic, width, height, count, channels, reserved = HEADER.unpack_from(data)
    if magic != MAGIC or reserved != bytes(3) or channels not in (1, 2, 3, 4):
        raise InputError("unknown receipt format or mode")
    if not 0 < width * height <= FIELD**DIGITS or count > width * height:
        raise InputError("invalid dimensions or protected pixel count")
    if any(data[PREFIX_SIZE + channels * TAG : PREFIX_SIZE + 4 * TAG]):
        raise InputError("invalid unused channel padding")
    return width, height, count, MODES[channels - 1]


@dataclass(frozen=True)
class _Review:
    width: int
    height: int
    count: int
    mode: str
    changed: tuple[str, ...]
    hits: list[set[int]]
    plan: _Plan


def _inspect(reference: bytes, candidate: bytes, expand: bool) -> _Review:
    width, height, count, mode = _validate(reference)
    _validate(candidate)
    if not hmac.compare_digest(reference[:PREFIX_SIZE], candidate[:PREFIX_SIZE]):
        raise InputError("different job keys, protected regions, dimensions or modes")

    def differs(index: int) -> bool:
        start = PREFIX_SIZE + index * TAG
        return reference[start : start + TAG] != candidate[start : start + TAG]

    changed = tuple(name for i, name in enumerate(mode) if differs(i))
    hits = [{b for b in range(FIELD) if differs(4 + t * FIELD + b)} for t in range(ROWS)]
    if bool(changed) != any(hits) or (not count and changed):
        raise InputError("inconsistent channel or coverage data")

    plan = _locate(hits, width * height, expand) if changed else _Plan({})
    if max(len(plan.forced), max(map(len, hits))) > count:
        raise InputError("more changes than protected pixels")
    if plan.reason and count <= LIMIT:
        raise InputError("overflow with too few protected pixels")
    return _Review(width, height, count, mode, changed, hits, plan)


def make_answer(
    image: Path, reference: bytes, candidate: bytes, masks: Iterable[Path] = (), *, key: bytes
) -> bytes:
    """Answer only the unresolved positions derived from this ordered pair."""
    review = _inspect(reference, candidate, True)
    questions = review.plan.unknown
    if not questions:
        raise InputError("this pair has no eligible follow-up questions")
    local, pixels = _encode(image, masks, key)
    if local not in (reference, candidate):
        raise InputError("local protected samples do not match either receipt")
    pair = hashlib.sha256(reference + candidate).digest()
    side = int(local == candidate)
    header = ANSWER_HEADER.pack(ANSWER_MAGIC, side, len(questions), bytes(2), pair)
    body = bytearray(header)
    for index in questions:
        start = index * len(review.mode)
        sample = pixels[start : start + len(review.mode)]
        payload = b"Q" + pair + index.to_bytes(4, "big") + sample
        body.extend(hashlib.blake2b(payload, key=key, digest_size=TAG).digest())
    return bytes(body) + hashlib.sha256(body).digest()


def _resolve(
    review: _Review, reference: bytes, candidate: bytes, answers: tuple[bytes, bytes]
) -> list[int]:
    questions = review.plan.unknown
    if not questions or len(answers) != 2:
        raise InputError("expected two answers for an ambiguous receipt pair")
    pair = hashlib.sha256(reference + candidate).digest()
    size = ANSWER_HEADER.size + len(questions) * TAG + CHECKSUM_SIZE
    for side, data in enumerate(answers):
        expected = ANSWER_HEADER.pack(ANSWER_MAGIC, side, len(questions), bytes(2), pair)
        if len(data) != size or not data.startswith(expected):
            raise InputError("wrong answer pair, size or order")
        if hashlib.sha256(data[:-CHECKSUM_SIZE]).digest() != data[-CHECKSUM_SIZE:]:
            raise InputError("answer checksum mismatch")
    indices = list(review.plan.forced)
    for position, index in enumerate(questions):
        start = ANSWER_HEADER.size + position * TAG
        if answers[0][start : start + TAG] != answers[1][start : start + TAG]:
            indices.append(index)
    # Every changed bucket must still be explained after the follow-up.
    expected_hits = [{_offset(i, weights) for i in indices} for weights in WEIGHTS]
    if expected_hits != review.hits or len(indices) > review.count:
        raise InputError("answers contradict the receipt evidence")
    return sorted(indices)


def compare_receipts(
    reference: bytes,
    candidate: bytes,
    *,
    expand: bool = False,
    answers: tuple[bytes, bytes] | None = None,
) -> ReceiptResult:
    """Review a pair without the PNGs, masks or job key."""
    review = _inspect(reference, candidate, expand or answers is not None)
    plan = review.plan
    reason = plan.reason
    indices = []
    if answers is not None:
        indices = _resolve(review, reference, candidate, answers)
        reason = None
    elif not reason:
        indices = sorted(plan.forced)

    status = "pass" if review.count else "no_coverage"
    lower_bound = len(indices)
    if reason:
        status = "overflow"
        lower_bound = max(LIMIT + 1, len(plan.forced), max(map(len, review.hits)))
    elif indices:
        status = "fail"
    return ReceiptResult(
        status=status,
        width=review.width,
        height=review.height,
        mode=review.mode,
        outside_pixels=review.count,
        changed_channels=review.changed,
        coordinates=tuple((i % review.width, i // review.width) for i in indices),
        lower_bound=lower_bound,
        changed_buckets=tuple(map(len, review.hits)),
        witnesses=tuple(plan.forced.get(i) for i in indices),
        reason=reason,
        questions=len(plan.unknown),
        answered=answers is not None,
    )
