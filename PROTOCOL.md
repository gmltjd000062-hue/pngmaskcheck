# PMCR1 · A reviewer who holds neither image

An image owner and an editor agree on an edit boundary. Each can run a local
encoder. A reviewer can then answer three questions from two small records.

1. Did any protected channel change?
2. Which pixel positions must have changed?
3. If the first exchange leaves an ambiguity, which comparisons are still needed?

The records encode comparison evidence. They contain no thumbnails or raw pixel
fields. The reviewer learns dimensions, mode, protected count, matching patterns,
the set of affected channels and potentially exact locations. Share records
only with parties authorized to see these facts.

## Trust model

Assume honest encoders, a common approved binary mask and a fresh secret job
key shared between the two producers. The reviewer needs neither the key nor
the images. For each job, keep the original record before accepting subsequent
exports. Deliver records through an authenticated channel.

The verifier trusts each producer to supply a record for the claimed image.
A producer could substitute an input or replay a receipt. A checksum detects
accidental damage. Anyone can recompute it. Equality patterns can link reused
keys and reveal locations even when the UI withholds ambiguous coordinates.
Key holders may be able to test guesses about small or predictable regions.
This protocol offers neither zero knowledge nor proof of image provenance.
Use direct comparison when a trusted reviewer already has both files.

## Encoding

PMCR1 uses big-endian integers and zero-based coordinates. The PNG decoder,
supported modes and binary mask union follow [the direct checker](README.md#supported-inputs).
The format addresses up to 23⁶ = 148,035,889 pixels. Local decoding and memory
limits still apply.

| Offset | Bytes | Contents |
| ---: | ---: | --- |
| 0 | 8 | Magic, hex `50 4d 43 52 31 0d 0a 1a` |
| 8 | 12 | Width, height and protected count, each uint32 |
| 20 | 4 | Channels 1/2/3/4 = L/LA/RGB/RGBA, then three zero bytes |
| 24 | 32 | Keyed mask context |
| 56 | 64 | Four 16-byte channel tags, unused slots zero-filled |
| 120 | 7,728 | 21 rows × 23 buckets × 16 bytes, row major |
| 7,848 | 32 | SHA-256 of all previous bytes |

Let `H(n, key, data)` be keyed BLAKE2b with digest length n **bytes**, with
no personalization and no separate salt. Use the configured output size
directly. [BLAKE2 specification](https://www.rfc-editor.org/rfc/rfc7693)

- `K` is a fresh 32-byte key. `M` contains one byte per pixel in raster order,
  255 for protected and 0 for allowed. `header` is bytes 0–23.
- `context = H(32, K, header || M)`. Only identical prefixes of 56 bytes are comparable.
- `S = H(32, K, "K" || context)`. Quoted letters are single ASCII bytes.
- Each allowed pixel becomes an all-zero tuple in the comparison stream.
  Protected pixels retain every decoded channel, including RGB at alpha zero.
- Channel c has tag `H(16, S, "C" || byte(c) || stream_c)`, where
  `stream_c` contains one sample per pixel. Channel tags describe the whole
  protected region. They do not assign individual changes to channels.
- Bucket (t,b) has tag `H(16, S, "B" || byte(t) || byte(b) || stream_tb)`.
  Concatenate complete interleaved pixel tuples in raster order where the
  position maps to b at row t. Include zeroed allowed positions.

For position `i = y × width + x`, let d₀ through d₅ be its base-23 digits,
least significant first. Interpolate a polynomial of degree at most 5 over
the field of integers modulo 23 with `pᵢ(j) = dⱼ` for j = 0…5.
A pixel belongs to bucket `pᵢ(t)` at each row t = 0…20.

## Why four positions can be located

For each row t let Bₜ contain the bucket indices with different tags.
Condition on equal tags denoting equal byte streams. The evidence then
corresponds to a Boolean group test on changed positions. Every true change
has its entire path in the positive buckets. Different pixel values cannot
cancel by summation because the stream is ordered and hashed.

Any two distinct pixel polynomials agree in at most five rows. With k ≤ 4
actual changes, a false candidate can be covered in at most 5k ≤ 20 rows.
It fails at least one of the 21 tests. Each true change also has a bucket
that none of the other changed pixels touch. This gives the bounded recovery
argument under the stated assumptions. It is conditional on digest equality,
not an unconditional cryptographic guarantee.

The decoder picks the six rows with the fewest positive buckets, breaking
ties by row number. A tuple of six bucket choices determines a unique
polynomial. Interpolate it, test all remaining rows and reject positions
outside the raster. With at most four changes this requires at most 4⁶ =
4,096 tuples, independent of the number of pixels. A zero protected count
always yields `no_coverage` on consistent input.

## Exact recovery beyond four

Let C be all surviving candidates. The reviewer has no bitmap of the mask,
so C conservatively includes any allowed coordinates that fit the signals.
Check that the union of paths of C is exactly the observed positive map.
A positive bucket covered by just one member of C is a **witness** for it.
Every possible explanation must contain its sole owner. If each candidate
has a witness, the full set is determined. Each result includes a witness
(row, bucket) for each such coordinate.

In normal mode, more than four changes produce `overflow`. With
`--expand`, the implementation enumerates at most 120,000 tuples. Above
that limit it reports `search_budget`. An ambiguity with more than 64
unwitnessed candidates returns `question_budget`. In both cases use a
direct comparison if possible. The supported scope excludes guesses about
dense edits.

## Targeted follow-up · PMCA1

Write U for candidates without a witness. Both producers can independently
derive the same U from the ordered pair of receipts. They sort U by raster
index. Neither accepts a caller-supplied list of pixel queries. Each producer
re-encodes its local input, checks the result against an endpoint and uses
the very same masked sample snapshot to compute the answers.

For each i in U, compute

```text
pair = SHA-256(reference_receipt || candidate_receipt)
tag_i = H(16, K, "Q" || pair || uint32(i) || masked_sample_i)
```

A response starts with the eight bytes `50 4d 43 41 31 0d 0a 1a`, followed
by a side byte (0 reference, 1 candidate), the question count as one byte,
two reserved zero bytes, the 32-byte pair digest, the ordered tags and
a 32-byte SHA-256 checksum over the preceding bytes. Total size is
`76 + 16 × |U|` bytes per side. The two parties need access to the ordered
pair for this round. Transport, key distribution and exchanging that pair
are outside the byte counts for the answers.

Unequal paired tags add the corresponding candidate to the forced set. Check
the resulting paths against the entire positive map again. The reviewer
outputs a null witness for a coordinate established via the second exchange.

**A restricted optimality observation.** Consider only the positive bucket
map, no additional mask information or count constraint, and follow-up tests
that ask whether a subset contains a change. For every u in U, both C and
C minus u reproduce the map. On an input where all of C changed, a test can
distinguish these two explanations only if it contains u and no other member
of C. One such test is needed for each u. Checking U individually attains
this worst-case bound in that model. Richer messages, known masks or other
side information can change the bound. This argument gives no lower bound
on communication bytes across all possible protocols.

## Reproducible vector

[The wire-format test](test_review.py) builds a 29 × 19 RGBA example with
500 protected pixels and test key 00 through 1f. Reference and candidate
receipts have the following SHA-256 values in that order.

```text
aedfd02c317beb223074efee81afdee9ac3b460e9dde50acc2c8c143b92c9a37
14158e68899b4e3b00d15c0c32d8c449b350ab86ea685ba0d1dd91987fc48067
```

The expected positions are (1, 0), (23, 0), (25, 15) and (27, 18).
Exactly 68 of the 483 bucket tags differ.

## Related work and scope

This implementation adapts established techniques to masked raster checks,
with separate producers, an offline reader, coordinate witnesses and an
optional ambiguity round. The literature already covers the underlying ideas.

- Polynomial pooling follows the Kautz–Singleton construction for superimposed
  codes. [Kautz and Singleton, 1964](https://doi.org/10.1109/TIT.1964.1053689)
- The sole-owner rule is related to the Definite Defectives algorithm.
  [Aldridge, Johnson and Scarlett, 2019](https://arxiv.org/abs/1902.06002)
- Signed modification localization already uses combinatorial group testing.
  [Idalino et al., 2015](https://doi.org/10.1016/j.ipl.2015.02.014)
- Sparse image-change localization by hashing has a history in image processing.
  [Hash-based identification of sparse image tampering](https://pubmed.ncbi.nlm.nih.gov/19635704/)
- Hash comparisons for Hamming predicates have been studied through group tests.
  [Minematsu, 2022](https://doi.org/10.4230/LIPIcs.ITC.2022.2)
- Cryptographic proof of permissible image transformations addresses the
  separate problem of proving origin and transformation legality.
  [PhotoProof, 2016](https://cs-people.bu.edu/tromer/photoproof/)
