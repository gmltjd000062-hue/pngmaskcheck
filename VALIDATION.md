# Reproducing the image boundary experiments

## 0.2.0 · Two producers and one offline reviewer

The experiment changes a rectangular area in the center of a synthetic PNG.
The approved area covers one quarter of the image. Each additional change
flips **one bit in one channel** of a protected pixel. The baseline comparison
uses both decoded PNGs and counts the changes. The receipt comparison sees
two records, without access to the raster or job key. Every record is 7,880
bytes. The initial pair is 15,760 bytes for either image size.

| Synthetic case | Protected pixels | Extra positions | First expanded result | After follow-up |
| --- | ---: | ---: | --- | --- |
| 8K, allowed edit only | 24,883,200 | 0 | Match | — |
| 8K, scattered | 24,883,200 | 4 | All 4 located | — |
| 8K, horizontal scratch | 24,883,200 | 24 | All 24 located | — |
| 8K, structured array | 24,883,200 | 48 | All 48 located | — |
| 8K, ambiguous A | 24,883,200 | 5 | At least 5, positions withheld | All 5 located |
| 8K, ambiguous B | 24,883,200 | 6 | At least 5, positions withheld | All 6 located |
| 16K, four corners | 99,532,800 | 4 | All 4 located | — |

The four-corner positions on the 15,360 × 8,640 raster are (0, 0), (15359, 0),
(0, 8639) and (15359, 8639). The two 8K counterexamples produce identical sets
of changed buckets in all 21 rows. The actual tag values can differ.
The decoder identifies one unresolved position at (0, 0). One 92-byte answer
from each holder resolves it. In the structured 48-position case, every
candidate has a distinct sole-owner witness. These arrangements were chosen
to exercise the algorithm's strengths and failure modes.

### Run the experiment

Use a fresh directory for the output. Python 3.10+ runs the experiment
and Node 20+ runs the independent JavaScript verifier. Neither requires
network access once dependencies are installed.

```sh
python -m pip install ".[fast]"
python -m unittest -v
python challenge.py --export records --include-ultra
node verify-lab.cjs records
python sweep.py
```

Open `records/receipt-lab.html` to inspect the signals. The bundled viewer
includes only the synthetic records. The source version beside
`receipt-codec.js` can also open your own files. For an 8K-only run, omit
`--include-ultra`. Use `python challenge.py --ultra` for the 16K case alone.
The 16K run needs several GiB of available RAM. Pillow's default large-image
warning is expected for this locally generated 132,710,400-pixel fixture.
The code leaves Pillow's safeguards in place.

The key in the challenge is public for reproducibility. Use a fresh secret
key for your own comparisons. Fixture PNGs live in a temporary directory.
You can audit an intermediate change after they are gone.

```sh
pngmaskcheck-receipt trace records/baseline.pmc records/four.pmc records/allowed.pmc --json
```

Expected output includes `"changed_steps": [1, 2]`, `"restored_at_end": true`
and a failing sequence with exit 1. The endpoint-only comparison passes.

### Timings from one Windows machine

CPython 3.14.7, Pillow 13.0.0 and optional NumPy 2.5.5. The 8K columns below
report the median time for one image over seven encodings. The 16K row
reports the two individual times. Encoding includes reading the PNG and mask,
validation and hashing. It excludes fixture creation, network transfer and
the direct reference check. Review times are medians of eleven in-memory
expanded comparisons of the four-point case.

| Encoding path | Seconds per image | Four-point review |
| --- | ---: | ---: |
| 8K, Python + Pillow | 31.699 | 2.756 ms |
| 8K, optional NumPy | 13.360 | 1.621 ms |
| 16K, optional NumPy | 54.533 and 53.615 | 1.531 ms |

Both 8K encoders produced byte-identical results for all seven receipts and
four answers. NumPy accelerates encoding. Both rows use the same reviewer,
so timing differences at review time reflect run-to-run variation.
Generating both follow-up answers sequentially took 26.4–26.9 seconds for
the accelerated 8K cases because the producers recheck their inputs.

### How typical is a 48-position recovery?

[The position sweep](sweep.py) samples 64 sets per count over the entire
8K index range. It calculates the positive buckets by finite differences
and asks the expanded decoder to recover each set. It isolates the math
from PNG decoding and hash generation. All 832 sets are synthetic. The
generating seed is `pmcr1-8k/{count}/{run}`, with runs numbered from zero.

| Changed positions | Located in one round | Follow-up possible | Search limit |
| ---: | ---: | ---: | ---: |
| 1 through 8, each | 64 / 64 | 0 | 0 |
| 9 | 62 / 64 | 2 | 0 |
| 10 | 57 / 64 | 0 | 7 |
| 12 | 8 / 64 | 1 | 55 |
| 16 | 0 / 64 | 0 | 64 |
| 32 | 0 / 64 | 0 | 64 |

The random sweep misses the deliberately constructed ambiguity at five.
The [bounded argument](PROTOCOL.md#why-four-positions-can-be-located) covers
four. Larger supports need their own evidence. The 48-point array is a
special case. Search limits are part of the result.

### Compatibility

The 28 test methods passed on Windows under Python 3.10.22 and Pillow 11.3.0
with NumPy 1.24.4, Python 3.12.14 and Pillow 11.3.0 without NumPy, and Python
3.14.7 and Pillow 13.0.0 both with and without NumPy 2.5.5. The browser reader
was checked in desktop Chrome, including a narrow viewport and file selection.
The [JavaScript replay](verify-lab.cjs) checks the positions, the identical
ambiguous map, the paired answers, malformed data and incompatible dimensions.

## 0.1.1 · Direct comparison baseline

The checks below cover decoded channel values and the declared edit boundary.
An editor still needs to inspect what changed inside the mask.

## Reproduce the public checks

From the extracted source directory, use a fresh Python environment.

```sh
python -m pip install .
python example.py
python -m unittest -v
```

The example has six protected pixels. The second case changes a single alpha
sample by one, so its mean absolute error is `1 / (6 × 4)`. The expected
coordinate is `(3, 1)` and the maximum channel difference is `1`.

| Windows test environment | Pillow | Test methods passed |
| --- | --- | ---: |
| CPython 3.10.22 | 11.3.0 | 12 of 12 |
| CPython 3.12.14 | 11.3.0 | 12 of 12 |
| CPython 3.14.7 | 13.0.0 | 12 of 12 |

[CLI tests](test_pngmaskcheck.py) cover transparent RGB, alpha, changes under
overlapping masks, input hashes, unsupported modes and invalid files. One
regression test joins two valid PNG files. Version 0.1.0 accepted this as a
match. Version 0.1.1 checks that the first end chunk finishes the file and
returns input error 2. A second test embeds the same bytes inside a legal
ancillary chunk to guard against rejecting valid files.

[Reference tests](test_reference.py) run 200 cases from seeds 0 through 199.
They calculate the expected result from the raw numeric samples before PNG
encoding. The reference implementation loops over pixels and channels, while
the packaged comparator uses Pillow image operations. The test covers four
color modes and zero to three masks, checking counts, location, bounds,
mean absolute error, maximum delta and status. A failing subtest names its seed.

## Local export checks

A separate local check used 61 existing PNG export and mask pairs from one
editing workflow. A NumPy calculation on the decoded samples agreed with the
comparator for all 61 pairs. Input file hashes matched before and after the run.

| Mode | Protected pixels matched | Full mask, no coverage |
| --- | ---: | ---: |
| RGB | 36 cases | 13 cases |
| RGBA | 9 cases | 3 cases |

The 45 checks with coverage compared 44,756,546 protected pixels in total.
The other 16 masks covered the entire image and returned exit code 3.
The local images are private. The public tests above use synthetic data so
anyone can repeat them.

One export used a different approved original than its neighbors. Comparing
it to the default original reported 1,188,452 unexpected changes. Checking
the recorded SHA-256 identified the intended original. With that file all
1,188,990 protected pixels matched. This is why the CLI accepts a pinned
original digest for repeated checks.
