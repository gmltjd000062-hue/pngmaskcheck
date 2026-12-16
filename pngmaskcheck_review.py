"""Make compact edit receipts, compare them, or audit a sequence of editing stages."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from dataclasses import asdict
from pathlib import Path

from pngmaskcheck import InputError
from pngmaskcheck_receipt import (
    MAX_ANSWER_SIZE,
    RECEIPT_SIZE,
    ReceiptResult,
    compare_receipts,
    make_answer,
    make_receipt,
)


def _read_record(path: Path, size: int) -> bytes:
    with path.open("rb") as stream:
        record = stream.read(size + 1)
    if len(record) != size:
        raise InputError(f"{path}: expected {size} bytes")
    return record


def _create(path: Path, data: bytes) -> None:
    """Create exclusively so a typo cannot overwrite a key, input or previous receipt."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags, 0o600), "wb") as stream:
        stream.write(data)


def _answer_bytes(path: Path) -> bytes:
    with path.open("rb") as stream:
        return stream.read(MAX_ANSWER_SIZE + 1)


def _format(result: ReceiptResult) -> str:
    lines = [
        f"{result.status.upper()}  {result.width}x{result.height} {result.mode}  "
        f"protected={result.outside_pixels}"
    ]
    if result.changed_channels:
        lines.append("Changed channels across the image: " + ", ".join(result.changed_channels))
    if result.status == "no_coverage":
        lines.append("The mask covers the entire image.")
    if result.status == "overflow":
        lines.append(
            f"At least {result.lower_bound} changes. Coordinates withheld ({result.reason})."
        )
    if result.questions and not result.answered:
        lines.append(
            f"Eligible follow-up positions: {result.questions}. Use the answer command on each side."
        )
    for (x, y), witness in zip(result.coordinates, result.witnesses):
        label = (
            "paired answers"
            if witness is None
            else f"witness row={witness[0]} bucket={witness[1]}"
        )
        lines.append(f"  ({x}, {y})  {label}")
    return "\n".join(lines)


def _exit(status: str) -> int:
    return {"pass": 0, "fail": 1, "overflow": 1, "no_coverage": 3}[status]


def _review(args: argparse.Namespace) -> int:
    records = [_read_record(path, RECEIPT_SIZE) for path in args.receipts]
    answers = None
    if args.command == "compare" and args.answers:
        answers = (_answer_bytes(args.answers[0]), _answer_bytes(args.answers[1]))
    final = compare_receipts(records[0], records[-1], expand=args.expand, answers=answers)
    if args.command == "compare":
        print(json.dumps(asdict(final), indent=2) if args.json else _format(final))
        return _exit(final.status)

    steps = [
        compare_receipts(before, after, expand=args.expand)
        for before, after in zip(records, records[1:])
    ]
    changed = [i for i, step in enumerate(steps, 1) if step.changed_channels]
    status = "fail" if changed else final.status
    restored = bool(changed) and final.status == "pass"
    if args.json:
        print(
            json.dumps(
                {
                    "status": status,
                    "changed_steps": changed,
                    "restored_at_end": restored,
                    "endpoints": asdict(final),
                    "steps": [asdict(step) for step in steps],
                },
                indent=2,
            )
        )
    else:
        for index, step in enumerate(steps, 1):
            print(f"Stage {index - 1} -> {index}  {_format(step)}")
        print(f"Endpoints  {_format(final)}")
        if restored:
            print("Protected pixels changed during the sequence and matched again at the end.")
        print(f"Sequence: {status.upper()}")
    return _exit(status)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    keygen = commands.add_parser("keygen", help="create a fresh key for the two image holders")
    keygen.add_argument(
        "--out",
        type=Path,
        required=True,
        help="new key in a private folder (Windows inherits folder permissions)",
    )
    for command, description in (
        ("make", "encode one PNG locally"),
        ("answer", "answer the ambiguous positions for one side of an ordered pair"),
    ):
        make = commands.add_parser(command, help=description)
        make.add_argument("image", type=Path)
        if command == "answer":
            make.add_argument("reference", type=Path, help="original receipt")
            make.add_argument("candidate", type=Path, help="edited receipt")
        make.add_argument(
            "-m",
            "--mask",
            type=Path,
            action="append",
            default=[],
            help="allow changes on nonzero samples, repeat to combine",
        )
        make.add_argument("--key-file", type=Path, required=True)
        make.add_argument("--out", type=Path, required=True, help="new output file")
    for command, description in (
        ("compare", "check two receipts"),
        ("trace", "check every adjacent pair and both endpoints, in the supplied order"),
    ):
        review = commands.add_parser(command, help=description)
        review.add_argument("receipts", type=Path, nargs=2 if command == "compare" else "+")
        if command == "compare":
            review.add_argument(
                "--answers",
                type=Path,
                nargs=2,
                metavar=("LEFT", "RIGHT"),
                help="compare paired .pma responses in receipt order",
            )
        review.add_argument(
            "--expand",
            action="store_true",
            help="try to certify larger sets using unique bucket witnesses",
        )
        review.add_argument("--json", action="store_true", help="emit structured results")
    args = parser.parse_args(argv)
    try:
        if args.command == "keygen":
            _create(args.out, secrets.token_bytes(32))
        elif args.command == "make":
            key = _read_record(args.key_file, 32)
            _create(args.out, make_receipt(args.image, args.mask, key=key))
        elif args.command == "answer":
            reference = _read_record(args.reference, RECEIPT_SIZE)
            candidate = _read_record(args.candidate, RECEIPT_SIZE)
            key = _read_record(args.key_file, 32)
            _create(args.out, make_answer(args.image, reference, candidate, args.mask, key=key))
        else:
            if len(args.receipts) < 2:
                raise InputError("trace needs at least two receipts in stage order")
            return _review(args)
    except (InputError, OSError) as exc:
        if getattr(args, "json", False):
            print(json.dumps({"status": "error", "error": str(exc)}), file=sys.stderr)
        else:
            print(f"pngmaskcheck-receipt: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
