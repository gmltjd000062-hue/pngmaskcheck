"""Regression tests for the public wire format, ambiguous supports and the CLI."""

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from pngmaskcheck import InputError
from pngmaskcheck_receipt import (
    BLOCK,
    WEIGHTS,
    _locate,
    _offset,
    _row_groups,
    compare_receipts,
    make_answer,
    make_receipt,
)
from pngmaskcheck_review import main


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.key = bytes(range(32))

    def samples(self, name, values, mode="L", size=(25, 1)):
        path = self.folder / name
        with Image.frombytes(mode, size, bytes(values)) as image:
            image.save(path, format="PNG")
        return path

    def cli(self, expected, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([str(a) for a in args])
        self.assertEqual(code, expected, (out.getvalue(), err.getvalue()))
        return err.getvalue() if code == 2 else out.getvalue()

    def test_reference_vector(self):
        original, edited = bytearray(), bytearray()
        flips = {1: 0, 23: 1, 460: 2, 549: 3}
        for i in range(551):
            pixel = bytearray((i % 256, (17 * i + 3) % 256, i // 7, 0 if i % 5 == 0 else 255))
            original.extend(pixel)
            if i % 11 == 0:
                pixel[:] = b"\xff" * 4
            if i in flips:
                pixel[flips[i]] ^= 1
            edited.extend(pixel)
        mask = self.samples("mask.png", [int(i % 11 == 0) for i in range(551)], "L", (29, 19))
        receipts = []
        for name, data, expected in (
            ("a", original, "aedfd02c317beb223074efee81afdee9ac3b460e9dde50acc2c8c143b92c9a37"),
            ("b", edited, "14158e68899b4e3b00d15c0c32d8c449b350ab86ea685ba0d1dd91987fc48067"),
        ):
            path = self.samples(name, data, "RGBA", (29, 19))
            receipt = make_receipt(path, [mask], key=self.key)
            self.assertEqual(hashlib.sha256(receipt).hexdigest(), expected)
            receipts.append(receipt)
        result = compare_receipts(*receipts)
        self.assertEqual(result.coordinates, ((1, 0), (23, 0), (25, 15), (27, 18)))
        self.assertEqual(sum(result.changed_buckets), 68)

    def test_receipts_survive_removal_of_source_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = [Path(temp) / f"{i}.png" for i in (0, 1)]
            for i, path in enumerate(paths):
                with Image.new("L", (1, 1), i) as image:
                    image.save(path)
            records = [make_receipt(path, key=self.key) for path in paths]
        self.assertEqual(compare_receipts(*records).coordinates, ((0, 0),))

    def test_optional_follow_up_rechecks_local_inputs(self):
        a = self.samples("original", bytes(25))
        b = self.samples("candidate", [1] * 24 + [0])
        c = self.samples("other", [1] * 25)
        left, right, other = [make_receipt(path, key=self.key) for path in (a, b, c)]
        self.assertEqual(compare_receipts(left, right).reason, "capacity")
        result = compare_receipts(left, right, expand=True)
        self.assertEqual(
            (result.reason, result.questions, result.coordinates), ("ambiguous", 2, ())
        )
        answers = tuple(make_answer(p, left, right, key=self.key) for p in (a, b))
        result = compare_receipts(left, right, answers=answers)
        self.assertEqual(result.coordinates, tuple((i, 0) for i in range(24)))
        self.assertTrue(result.answered)
        self.assertEqual(result.witnesses.count(None), 1)
        for invalid in (answers[::-1], (answers[0][:-1], answers[1]), (answers[0], answers[0])):
            with self.assertRaises(InputError):
                compare_receipts(left, right, answers=invalid)
        with self.assertRaises(InputError):
            compare_receipts(left, other, answers=answers)
        with self.assertRaises(InputError):
            make_answer(c, left, right, key=self.key)
        with self.assertRaises(InputError):
            make_answer(a, left, left, key=self.key)

    def test_restored_endpoint_does_not_clear_an_intermediate_violation(self):
        a = self.samples("original", bytes(25))
        b = self.samples("candidate", [1] + [0] * 24)
        key = self.folder / "job.key"
        self.cli(0, "keygen", "--out", key)
        saved = key.read_bytes()
        self.assertEqual(len(saved), 32)
        self.cli(2, "keygen", "--out", key)
        self.assertEqual(key.read_bytes(), saved)
        left, right = self.folder / "a.pmc", self.folder / "b.pmc"
        for path, out in ((a, left), (b, right)):
            self.cli(0, "make", path, "--key-file", key, "--out", out)
        self.cli(2, "make", b, "--key-file", key, "--out", left)
        trace = json.loads(self.cli(1, "trace", left, right, left, "--json"))
        self.assertEqual(trace["changed_steps"], [1, 2])
        self.assertTrue(trace["restored_at_end"])
        self.assertEqual(trace["endpoints"]["status"], "pass")
        self.assertEqual(trace["steps"][0]["coordinates"], [[0, 0]])
        self.assertEqual(trace["status"], "fail")
        self.cli(0, "compare", left, left)
        self.cli(2, "trace", left)
        self.cli(2, "compare", left, key)

    def test_budget_limits_are_inconclusive(self):
        plan = _locate([set(range(23)) for _ in range(21)], 7680 * 4320, True)
        self.assertEqual(plan.reason, "search_budget")
        hits = [{_offset(i, row) for i in range(69)} for row in WEIGHTS]
        self.assertEqual(_locate(hits, 69, True).reason, "question_budget")

    def test_cli_answers_are_bound_to_endpoint_order(self):
        key = self.folder / "job.key"
        key.write_bytes(self.key)
        a = self.samples("original", bytes(25))
        b = self.samples("candidate", [1] * 24 + [0])
        left, right = self.folder / "a.pmc", self.folder / "b.pmc"
        answers = (self.folder / "a.pma", self.folder / "b.pma")
        for path, out in ((a, left), (b, right)):
            self.cli(0, "make", path, "--key-file", key, "--out", out)
        for path, out in zip((a, b), answers):
            self.cli(0, "answer", path, left, right, "--key-file", key, "--out", out)
        report = json.loads(
            self.cli(1, "compare", left, right, "--answers", *answers, "--json")
        )
        self.assertTrue(report["answered"])
        self.assertEqual(report["coordinates"], [[x, 0] for x in range(24)])
        self.cli(2, "compare", left, right, "--answers", *reversed(answers))
        self.assertIn(
            "paired answers", self.cli(1, "compare", left, right, "--answers", *answers)
        )

    def test_block_gathers_and_partial_tail_keep_raster_order(self):
        size = 2 * BLOCK + 19
        for channels in (1, 2, 3, 4):
            samples = bytes(range(251)) * (size * channels // 251 + 1)
            pixels = samples[: size * channels]
            for row in (0, 1, 6, 20):
                expected = [bytearray() for _ in range(23)]
                actual = [bytearray() for _ in range(23)]
                for i in range(size):
                    group = _offset(i, WEIGHTS[row])
                    expected[group].extend(pixels[channels * i : channels * (i + 1)])
                for group, payload in _row_groups(pixels, channels, row):
                    actual[group].extend(payload)
                self.assertEqual(actual, expected, (channels, row))

    def test_8k_five_and_six_share_the_same_changed_bucket_map(self):
        indices = (6436343, 5237551, 7228852, 10330601, 12540230)
        hits = [{_offset(i, row) for i in indices} for row in WEIGHTS]
        self.assertTrue(all(0 in buckets for buckets in hits))
        plan = _locate(hits, 7680 * 4320, True)
        self.assertEqual(set(plan.forced), set(indices))
        self.assertEqual(plan.unknown, (0,))

    def test_every_row_can_have_fewer_hits_than_changed_positions(self):
        indices = (961791, 3265839, 3078486, 877616, 6477687)
        hits = [{_offset(i, row) for i in indices} for row in WEIGHTS]
        self.assertEqual(max(map(len, hits)), 4)
        self.assertEqual(_locate(hits, 7680 * 4320, False).reason, "capacity")
        self.assertEqual(set(_locate(hits, 7680 * 4320, True).forced), set(indices))


if __name__ == "__main__":
    unittest.main()
