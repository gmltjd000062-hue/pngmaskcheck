// Run with Node 20+ and the directory produced by challenge.py --export.
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { compare } = require("./receipt-codec.js");

const folder = process.argv[2];
if (!folder) throw new Error("Usage: node verify-lab.cjs <challenge-directory>");
const read = name => new Uint8Array(fs.readFileSync(path.join(folder, name)));
const original = read("baseline.pmc");
const asIndex = ([x, y]) => y * 7680 + x;

async function verify() {
  assert.deepEqual(read("allowed.pmc"), original);
  assert.equal((await compare(original, read("allowed.pmc"))).status, "pass");

  const four = await compare(original, read("four.pmc"));
  assert.equal(four.status, "fail");
  assert.deepEqual(four.coordinates, [[19, 27], [6131, 888], [1176, 3167], [7575, 4205]]);
  assert.deepEqual(four.changed_channels, ["R", "G", "B", "A"]);

  const scratch = await compare(original, read("scratch.pmc"));
  assert.deepEqual(scratch.coordinates, Array.from({length: 24}, (_, i) => [1000 + i, 1000]));

  const grid = await compare(original, read("grid.pmc"));
  const expected = [];
  for (const d of [0, 2, 4]) {
    for (const c of [0, 8]) {
      for (const b of [0, 10]) {
        for (const a of [0, 7, 14, 21]) {
          expected.push(a + 529 * b + 12167 * c + 279841 * d);
        }
      }
    }
  }
  assert.deepEqual(grid.coordinates.map(asIndex), expected);
  assert.equal(new Set(grid.witnesses.map(pair => pair.join(","))).size, 48);

  const known = [5237551, 6436343, 7228852, 10330601, 12540230];
  let previous;
  for (const name of ["ambiguous", "ambiguous_plus_origin"]) {
    const other = read(name + ".pmc");
    const initial = await compare(original, other);
    assert.equal(initial.reason, "ambiguous");
    assert.equal(initial.questions, 1);
    assert.deepEqual(initial.coordinates, []);
    if (previous) assert.deepEqual(initial.hits, previous);
    previous = initial.hits;
    const answers = [read(name + "-left.pma"), read(name + "-right.pma")];
    const final = await compare(original, other, answers);
    const indices = name === "ambiguous" ? known : [0, ...known];
    assert.deepEqual(final.coordinates.map(asIndex), indices);
    await assert.rejects(compare(original, other, answers.reverse()), /wrong answer/);
  }

  const damaged = read("four.pmc");
  damaged[72] ^= 1;
  await assert.rejects(compare(original, damaged), /checksum/);
  if (fs.existsSync(path.join(folder, "baseline_16k.pmc"))) {
    const base = read("baseline_16k.pmc");
    const large = await compare(base, read("four_16k.pmc"));
    assert.deepEqual(large.coordinates, [[0, 0], [15359, 0], [0, 8639], [15359, 8639]]);
    await assert.rejects(compare(original, base), /different job/);
    console.log("16K corner case verified.");
  }
  console.log("All six 8K cases verified, including the two follow-up exchanges.");
}

verify().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
