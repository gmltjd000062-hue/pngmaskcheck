"""Measure support recovery on reproducible sparse patterns in the 8K domain.

This experiment exercises the group decoder only. See challenge.py for PNG I/O,
actual keyed tags, the second exchange and timed end-to-end examples.
"""

import argparse
import json
import random
from collections import Counter

from pngmaskcheck_receipt import _locate

SIZE = 7680 * 4320
COUNTS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 16, 32)


def signature(index):
    """Generate evaluations by finite differences independently of the encoder."""
    path = []
    for _ in range(6):
        index, digit = divmod(index, 23)
        path.append(digit)
    for _ in range(15):
        a, b, c, d, e, f = path[-6:]
        path.append((6 * f - 15 * e + 20 * d - 15 * c + 6 * b - a) % 23)
    return path


def trial(changed):
    hits = [set() for _ in range(21)]
    for index in changed:
        for row, bucket in enumerate(signature(index)):
            hits[row].add(bucket)
    plan = _locate(hits, SIZE, expand=True)
    if not set(plan.forced).issubset(changed):
        raise AssertionError("decoder invented a position")
    if len(changed) <= 4 and plan.reason:
        raise AssertionError("bounded case was not resolved")
    if plan.reason is None and set(plan.forced) != changed:
        raise AssertionError("incomplete exact result")
    if plan.unknown and not changed.issubset(set(plan.forced).union(plan.unknown)):
        raise AssertionError("second exchange would omit a change")
    return plan.reason or "exact"


def sweep(trials):
    results = {}
    for count in COUNTS:
        totals = Counter()
        for run in range(trials):
            rng = random.Random(f"pmcr1-8k/{count}/{run}")
            changed = set(rng.sample(range(SIZE), count))
            totals[trial(changed)] += 1
        results[count] = dict(totals)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=64, help="patterns per change count")
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("--trials must be positive")
    print(json.dumps(sweep(args.trials), indent=2))
