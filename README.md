# pngmaskcheck

[한국어 사용법](README.ko.md) · [Runnable example](example.py) · [Test results](VALIDATION.md) · [MIT license](LICENSE)

Did a small retouch change anything outside the selection? Compare the original
PNG with the exported version and locate the first unexpected pixel. The check
runs locally, reads every channel, and leaves the input files untouched.

A change from alpha 0 to 1 can be hard to see. An exporter can also change RGB
values underneath fully transparent pixels. Both count as changes here.

## Try it in a minute

Use Python 3.10 or newer in a virtual environment. You can download the
[latest source ZIP](https://github.com/gmltjd000062-hue/pngmaskcheck/releases/latest),
extract it and run the last two commands in the extracted folder. With Git, run

```sh
git clone https://github.com/gmltjd000062-hue/pngmaskcheck.git
cd pngmaskcheck
python -m pip install .
python example.py
```

The example creates two tiny test cases in a temporary directory. Each edit
changes the same two permitted pixels. The second export also changes the
alpha of the bottom-right pixel by one level.

```text
clean: pass  inside=2  outside=0/6  first=None  max_delta=0
leak: fail  inside=2  outside=1/6  first=(3, 1)  max_delta=1
```

## Check an export

```sh
pngmaskcheck master.png edited.png --mask selection.png
```

Use a grayscale mask at the original dimensions. **Black protects a pixel.
Every nonzero value permits edits**, including the faint edge of a feathered
selection. Without a mask, every pixel is protected.

For a series of edits, keep the same original and include all approved masks.
Overlaps are counted once. Add `--json` to save a report for a build or review.

```sh
pngmaskcheck master.png final.png -m title.png -m logo.png --json > report.json
```

To catch a mix-up between originals, use `--master-sha256` followed by the
64-character digest recorded when you approved the original. A different file,
even a lossless re-encoding, fails this optional identity check. The pixel
comparison itself ignores PNG compression and metadata.

| Exit | Status | Meaning |
| ---: | --- | --- |
| 0 | `pass` | Every protected pixel matches. |
| 1 | `fail` | At least one protected pixel changed. |
| 2 | `error` | Check the inputs, dimensions, modes, or original digest. |
| 3 | `no_coverage` | The masks cover everything. There are no protected pixels to check. |

A pass only covers preservation. Use `inside_changed` to spot an empty edit
and review the intended change separately.

## Read the report

- `first_difference` is the first changed protected pixel, scanning left to
  right and then top to bottom. Coordinates start at `(0, 0)` in the upper left.
- `outside_bbox` uses `[left, top, right, bottom]` with exclusive right and bottom
  edges. Both location fields are null if there is no violation.
- `outside_changed` and `inside_changed` count pixels once, even if several
  channels changed. `outside_pixels` is the number of protected pixels.
- `outside_mae` sums absolute channel differences and divides by the protected
  pixel count times the channel count. `max_delta` is the largest protected
  channel difference. Both are null for zero coverage.
- The report includes dimensions, mode and SHA-256 digests of the files.
  Successful comparisons, violations and coverage results go to stdout.
  Input errors go to stderr and may include local paths.

## Python API

```python
from pathlib import Path
from pngmaskcheck import compare

result = compare(Path("master.png"), Path("edited.png"), [Path("selection.png")])
if result.status != "pass":
    print(result.status, result.first_difference, result.outside_bbox)
```

`compare` returns a frozen `Report` and raises `InputError` for invalid inputs.
Use `dataclasses.asdict(result)` to serialize it.

## Supported inputs

- Original and export must be single-frame, 8-bit PNGs of the same size and
  mode. Supported modes are grayscale, grayscale with alpha, RGB and RGBA.
- Masks are 1-bit or 8-bit grayscale PNGs of the same size, without alpha.
- Palette images, color-key transparency, animated PNGs and 16-bit samples
  are rejected. Coordinates refer to the stored raster, before any display
  rotation or color management. All comparisons use decoded sample values.

## Testing and contributing

Run `python -m unittest -v` from the checkout. The [test notes](VALIDATION.md)
explain how to repeat the 200 comparisons with direct per-channel arithmetic.

For a discrepancy, [open an issue](https://github.com/gmltjd000062-hue/pngmaskcheck/issues)
with your Python and Pillow versions, the command, expected result and actual
exit code. A minimal example using numeric samples like [example.py](example.py)
lets others reproduce a problem while keeping your artwork private.

For a change to the comparison logic, include a test that demonstrates the
problem and run the full suite. Document any changes to the JSON fields,
coordinate conventions or exit codes in both guides.
