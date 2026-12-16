# pngmaskcheck

[한국어](README.ko.md) · [Experiments](VALIDATION.md) · [Wire format and math](PROTOCOL.md) · [2028 challenge](CHALLENGE.md) · [MIT](LICENSE)

**Can a reviewer find a one-bit edit without receiving either image?**

An illustrator authorizes a change to a caption. An editing agent returns the
new artwork. A separate reviewer needs to know if anything outside the caption
moved, including RGB hidden under transparent pixels. Each holder can keep their
PNG and send a **7,880-byte receipt**. The reviewer can compare the two offline.

[Download the offline experiment](https://github.com/gmltjd000062-hue/pngmaskcheck/releases/download/v0.2.0/pngmaskcheck-lab-0.2.0.zip)
and open **receipt-lab.html** in a current browser. Choose **16K corners**
to inspect four single-bit changes among 99,532,800 protected pixels.
Then try **Five changes** and **Six changes**. Their first-round bucket maps
are identical. Comparing two 92-byte answers resolves the extra pixel at (0, 0).
The examples use synthetic records generated from actual PNG files.

| What you have | What to run | What you learn |
| --- | --- | --- |
| Both PNGs locally | `pngmaskcheck` | Exact counts, first change, bounds and error magnitude |
| One PNG at each endpoint | `pngmaskcheck-receipt make` | A fixed-size record for the agreed region |
| Two records | `pngmaskcheck-receipt compare` | Coordinates for up to four changed pixels, plus optional expanded review |
| Several editing stages | `pngmaskcheck-receipt trace` | Whether an intermediate edit crossed the boundary, even if later restored |

Receipt checks assume honest producers and collision-free tag comparisons.
Receipts reveal comparison patterns. Origin and identity require independent
verification. [Trust model and recovery limits](PROTOCOL.md#trust-model)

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

## Review a change without transferring the artwork

Use `python -m pip install ".[fast]"` for optional NumPy acceleration. The
normal and accelerated encoders use the same wire format.

1. Agree on the mask and original before editing. Generate one fresh key per
   job inside an access-restricted folder. Windows inherits folder permissions.
   Share this key privately between the producers. Keep it out of the review bundle.

   ```sh
   pngmaskcheck-receipt keygen --out job.key
   ```

2. The original holder runs the first command. The editor runs the second
   with the same mask and key. The two images can stay on different machines.

   ```sh
   pngmaskcheck-receipt make original.png -m allowed.png --key-file job.key --out a.pmc
   pngmaskcheck-receipt make edited.png -m allowed.png --key-file job.key --out b.pmc
   ```

3. Send only the two receipts to the reviewer. Open them in Receipt Lab or run

   ```sh
   pngmaskcheck-receipt compare a.pmc b.pmc --expand --json
   ```

   An unchanged protected region returns exit 0. Both a located difference
   (`fail`) and an unresolved difference (`overflow`) return 1. Invalid or
   incompatible records return 2. A fully masked image returns 3.
   The browser enables expanded review automatically.

4. When `reason` is `ambiguous`, each holder can use the ordered pair to
   answer the remaining questions. Each command rechecks the local input
   against its receipt. The reviewer supplies both answers in the same order.

   ```sh
   pngmaskcheck-receipt answer original.png a.pmc b.pmc -m allowed.png --key-file job.key --out a.pma
   pngmaskcheck-receipt answer edited.png a.pmc b.pmc -m allowed.png --key-file job.key --out b.pma
   pngmaskcheck-receipt compare a.pmc b.pmc --answers a.pma b.pma --json
   ```

For a sequence of agent edits, capture one receipt at each stage under the
same authorized region and job key. Supply them in order. A restored endpoint
still returns exit 1 when an intermediate protected sample changed.

```sh
pngmaskcheck-receipt trace a.pmc intermediate.pmc final.pmc --expand --json
```

The [8K and 16K challenge](VALIDATION.md) includes a successful edit, four
scattered pixels, a narrow scratch, a structured 48-point pattern and a
counterexample. Four is the general sparse bound. Larger recoveries depend
on the arrangement. Dense edits can exhaust the search budget.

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
