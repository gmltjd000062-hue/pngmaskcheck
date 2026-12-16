# The 2028 challenge · Auditing edits across organizations

A studio keeps the master. A separate editing service makes an authorized
change. A reviewer needs an answer before release, but policy may prevent
the reviewer from receiving either image. We want a review process that works
on an offline laptop, locates a one-bit change, exposes its own uncertainty
and keeps enough evidence to reproduce a decision after the job ends.

The current implementation covers PNG files, one common edit boundary and
trusted producers. The open research question is how far that model can go
under a fixed evidence budget.

## A single score

**K is the largest number of changed protected pixel positions that a method
can always locate in one round under the model below.** A method claiming K
must recover every valid support of sizes zero through K. A single reproducible
counterexample at or below K defeats the claim.

| Condition | Proposed common rule |
| --- | --- |
| Image | 15,360 × 8,640, 8-bit RGBA, straight alpha |
| Edit scope | Same approved binary mask at both producers. At least one pixel is protected. Any change is allowed inside the mask. |
| Violation | One or more stored channels differ at a protected position. Multiple channel changes count as one position. |
| Evidence | At most 8,192 bytes per producer, including headers, digests and per-job public information |
| Setup | Fixed public algorithm and one fresh 32-byte shared key independent of both inputs. No image-dependent setup or lookup service. |
| Reviewer | Offline process given only the two records and the public algorithm. No callback or reference raster. |
| Correctness | Exact coordinates for 1…K, a match for zero, and a violation or explicit overflow beyond K. A wrong coordinate list fails. |
| Assumptions | Honest local extraction. State any probabilistic assumptions and bounds. For PMCR1, condition on no tag collisions. |

PMCR1 currently establishes **K = 4** in this model. The receipts use 7,880
bytes each. The constructed five-versus-six ambiguity also fits the larger
raster because the same row-major indices are in range. The 48-point example
demonstrates a favorable layout outside the general bound. The answer round
is a separate engineering experiment and contributes nothing to K.

## What an independent replication should preserve

1. Pin the encoder, verifier, environment and public format before generating
   test inputs. Run two producers separately. Keep the reviewer offline.
2. Choose fresh inputs after the code is frozen. Include transparent RGB,
   an alpha-only change, all four corners, clustered positions, mask edges,
   repeated colors, changed pixels with opposite signs and near-full masks.
3. Commit to the cases before reviewing the output. Keep ground truth with
   an independent evaluator. Compare against a direct per-channel reference.
4. Record every byte sent to the reviewer, each stage's wall time, memory,
   unresolved results, rejected records and all failures. Separate encoder
   cost from reviewer cost. Publish the seeds and a replay bundle after testing.
5. Require a recovery argument covering all placements as well as experiments.
   Publish negative results, including the first counterexample above the bound.

The [current benchmark](VALIDATION.md) is a single-machine development run.
Independent blind replication and a third-party assessment remain open.

## Research milestones

- **2027 · Interoperability.** Obtain two independently written encoders,
  cross-platform reference vectors and independent reproductions. Measure
  how mask density and clustered edits affect overflow and follow-up cost.
- **2027 · Origin binding.** Evaluate an authenticated producer and a way to
  verify that the approved mask was selected before the edit. Report what a
  dishonest producer can still substitute. Compare information leakage against
  a baseline that releases only a match bit.
- **2028 · Capacity.** Target K ≥ 16 within the same first-round budget.
  Publish a construction, proof and independent implementation, or a lower
  bound explaining why the proposed construction falls short.
- **2028 · Deployment.** Evaluate the method with consenting external maintainers
  on real edit pipelines. Report actual usage and failure rates separately from
  synthetic trials. A low verification time is useful only if the full workflow
  fits the production latency and privacy requirements.

## How to contribute

A small counterexample is as valuable as an optimization. Include the
algorithm version, dimensions, allowed coordinates, changed indices, expected
support and observed result. Prefer generated numeric fixtures. The public
test key is suitable only for those fixtures. Keep private artwork and
production keys out of issues and pull requests.
