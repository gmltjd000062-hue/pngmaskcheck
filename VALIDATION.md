# Checking pngmaskcheck 0.1.1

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
