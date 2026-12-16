"""Optional NumPy acceleration for PMCR1 bucket assembly."""

from collections.abc import Iterator

import numpy as np

_FIELD = 23
_GROUPS_PER_CHUNK = _FIELD**3


def _digit_sum(index: int, weights: tuple[int, ...]) -> int:
    total = 0
    for weight in weights:
        index, digit = divmod(index, _FIELD)
        total += digit * weight
    return total


def fast_groups(
    pixels: bytes, channels: int, weights: tuple[int, ...]
) -> Iterator[tuple[int, bytes]]:
    """Yield each bucket's pixel bytes in raster order for a nonzero first weight."""
    samples = np.frombuffer(pixels, dtype=f"V{channels}")
    complete, tail = divmod(len(samples), _FIELD)
    inverse = pow(weights[0], -1, _FIELD)
    bucket_steps = [bucket * inverse for bucket in range(_FIELD)]

    if complete:
        # Index = group * FIELD + digit. Each full group supplies exactly
        # one digit to each bucket. The lowest three digits of the group
        # repeat each chunk, and its higher digits stay constant in a chunk.
        groups = np.arange(min(complete, _GROUPS_PER_CHUNK), dtype=np.int32)
        base = groups * _FIELD
        low = np.zeros_like(groups)
        for weight in weights[1:4]:
            low += weight * (groups % _FIELD)
            groups //= _FIELD
        first_digits = (-low * inverse) % _FIELD
        wrap = np.arange(2 * _FIELD, dtype=np.int32) % _FIELD

        for start in range(0, complete, _GROUPS_PER_CHUNK):
            stop = min(start + _GROUPS_PER_CHUNK, complete)
            size = stop - start
            chunk = samples[start * _FIELD : stop * _FIELD]
            high = _digit_sum(start // _GROUPS_PER_CHUNK, weights[4:])
            for bucket, step in enumerate(bucket_steps):
                shift = (step - high * inverse) % _FIELD
                indices = base[:size] + wrap[first_digits[:size] + shift]
                yield bucket, chunk[indices].tobytes()

    contribution = _digit_sum(complete, weights[1:])
    for digit in range(tail):
        bucket = (contribution + digit * weights[0]) % _FIELD
        offset = (complete * _FIELD + digit) * channels
        yield bucket, pixels[offset : offset + channels]
