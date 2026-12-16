const ReceiptCodec = (() => {
  "use strict";

  const FIELD = 23;
  const DIGITS = 6;
  const LIMIT = 4;
  const ROWS = LIMIT * (DIGITS - 1) + 1;
  const SEARCH_LIMIT = 120_000;
  const QUESTION_LIMIT = 64;
  const TAG = 16;
  const CHECKSUM = 32;
  const PREFIX = 56;
  const ANSWER_HEADER = 44;
  const RECEIPT_SIZE = PREFIX + (4 + ROWS * FIELD) * TAG + CHECKSUM;
  const MODES = ["L", "LA", "RGB", "RGBA"];
  const encoder = new TextEncoder();
  const receiptMagic = encoder.encode("PMCR1\r\n\x1a");
  const answerMagic = encoder.encode("PMCA1\r\n\x1a");
  const rows = Array.from({ length: ROWS }, (_, row) => row);
  const digits = rows.slice(0, DIGITS);
  const systematicWeights = rows.map((row) => weightsAt(row, digits));

  function same(left, right, start = 0, end = left.length) {
    for (let i = start; i < end; i++) {
      if (left[i] !== right[i]) return false;
    }
    return true;
  }

  async function sha256(bytes) {
    if (!globalThis.crypto?.subtle) throw new Error("Web Crypto SHA-256 is unavailable");
    return new Uint8Array(await globalThis.crypto.subtle.digest("SHA-256", bytes));
  }

  async function checkChecksum(data, label) {
    const checksumStart = data.length - CHECKSUM;
    const digest = await sha256(data.subarray(0, checksumStart));
    if (!same(digest, data.subarray(checksumStart))) throw new Error(label + " checksum mismatch");
  }

  function snapshot(data, size, message) {
    if (!(data instanceof Uint8Array) || data.length !== size) throw new Error(message);
    return new Uint8Array(data);
  }

  async function validateReceipt(data) {
    await checkChecksum(data, "receipt");
    const header = new DataView(data.buffer, data.byteOffset, data.byteLength);
    const width = header.getUint32(8);
    const height = header.getUint32(12);
    const count = header.getUint32(16);
    const mode = MODES[data[20] - 1];
    if (!same(receiptMagic, data) || !mode || data.subarray(21, 24).some(Boolean)) {
      throw new Error("unknown receipt format or mode");
    }
    const size = width * height;
    if (!size || size > FIELD ** DIGITS || count > size) {
      throw new Error("invalid dimensions or protected pixel count");
    }
    if (data.subarray(PREFIX + mode.length * TAG, PREFIX + 4 * TAG).some(Boolean)) {
      throw new Error("invalid unused channel padding");
    }
    return { width, height, count, mode };
  }

  function mod(number) {
    return ((number % FIELD) + FIELD) % FIELD;
  }

  function weightsAt(row, basis) {
    return basis.map((point) => {
      let top = 1;
      let bottom = 1;
      for (const other of basis) {
        if (other === point) continue;
        top *= row - other;
        bottom *= point - other;
      }
      let inverse = 1;
      while (mod(bottom * inverse) !== 1) inverse++;
      return mod(top * inverse);
    });
  }

  function evaluate(values, weights) {
    let sum = 0;
    for (let i = 0; i < DIGITS; i++) sum += values[i] * weights[i];
    return sum % FIELD;
  }

  function locate(hits, size) {
    if (hits.some((row) => !row.length)) throw new Error("inconsistent bucket rows");
    // Six evaluations determine the polynomial. Start with the six narrowest rows.
    const order = rows.slice().sort((a, b) => hits[a].length - hits[b].length || a - b);
    const basis = order.slice(0, DIGITS);
    if (basis.reduce((product, row) => product * hits[row].length, 1) > SEARCH_LIMIT) {
      return { forced: new Map(), unknown: [], reason: "search_budget" };
    }
    const weights = rows.map((row) => weightsAt(row, basis));
    const remaining = order.slice(DIGITS);
    const allowed = hits.map((row) => new Set(row));
    const owners = new Map();
    const candidates = [];
    const values = [];

    function search(depth) {
      if (depth < DIGITS) {
        for (const bucket of hits[basis[depth]]) {
          values[depth] = bucket;
          search(depth + 1);
        }
        return;
      }
      if (remaining.some((row) => !allowed[row].has(evaluate(values, weights[row])))) return;
      const signature = weights.map((rowWeights) => evaluate(values, rowWeights));
      const index = digits.reduce((sum, digit) => sum + signature[digit] * FIELD ** digit, 0);
      if (index >= size) return;
      candidates.push(index);
      // Preserve row and candidate traversal order when selecting the first witness.
      for (const row of rows) {
        const slot = row * FIELD + signature[row];
        owners.set(slot, owners.has(slot) ? null : index);
      }
    }
    search(0);

    if (owners.size !== hits.reduce((total, row) => total + row.length, 0)) {
      throw new Error("changed buckets are inconsistent with the image bounds");
    }
    const forced = new Map();
    for (const [slot, index] of owners) {
      if (index !== null && !forced.has(index)) {
        forced.set(index, [Math.floor(slot / FIELD), slot % FIELD]);
      }
    }
    const unknown = candidates.filter((index) => !forced.has(index)).sort((a, b) => a - b);
    if (unknown.length > QUESTION_LIMIT) return { forced, unknown: [], reason: "question_budget" };
    return { forced, unknown, reason: unknown.length ? "ambiguous" : null };
  }

  async function resolve(answers, left, right, review, hits, resultPlan) {
    const { forced, unknown } = resultPlan;
    if (!unknown.length) throw new Error("expected two answers for an ambiguous receipt pair");
    const expectedSize = ANSWER_HEADER + unknown.length * TAG + CHECKSUM;
    const pair = new Uint8Array(left.length + right.length);
    pair.set(left);
    pair.set(right, left.length);
    const pairHash = await sha256(pair);
    await Promise.all(answers.map(async (data, side) => {
      if (data.length !== expectedSize || !same(answerMagic, data) ||
          data[8] !== side || data[9] !== unknown.length ||
          data[10] || data[11] || !same(pairHash, data.subarray(12, ANSWER_HEADER))) {
        throw new Error("wrong answer pair, size or order");
      }
      await checkChecksum(data, "answer");
    }));

    const indices = [...forced.keys()];
    for (const [position, index] of unknown.entries()) {
      const start = ANSWER_HEADER + position * TAG;
      if (!same(answers[0], answers[1], start, start + TAG)) indices.push(index);
    }
    const values = indices.map((index) =>
      digits.map((digit) => Math.floor(index / FIELD ** digit) % FIELD));
    const consistent = rows.every((row) => {
      const expected = new Set(values.map((sample) => evaluate(sample, systematicWeights[row])));
      return expected.size === hits[row].length && hits[row].every((bucket) => expected.has(bucket));
    });
    if (!consistent || indices.length > review.count) {
      throw new Error("answers contradict the receipt evidence");
    }
    return indices.sort((a, b) => a - b);
  }

  async function compare(left, right, answers = null) {
    const receiptError = "expected a " + RECEIPT_SIZE + "-byte PMCR1 receipt";
    left = snapshot(left, RECEIPT_SIZE, receiptError);
    right = snapshot(right, RECEIPT_SIZE, receiptError);
    if (answers !== null) {
      if (!Array.isArray(answers) || answers.length !== 2) {
        throw new Error("expected two answers for an ambiguous receipt pair");
      }
      answers = Array.from(answers, (data) => {
        const size = data?.length;
        if (size < ANSWER_HEADER + TAG + CHECKSUM ||
            size > ANSWER_HEADER + TAG * QUESTION_LIMIT + CHECKSUM) {
          throw new Error("wrong answer pair, size or order");
        }
        return snapshot(data, size, "wrong answer pair, size or order");
      });
    }
    const [review] = await Promise.all([validateReceipt(left), validateReceipt(right)]);
    if (!same(left, right, 0, PREFIX)) {
      throw new Error("different job keys, protected regions, dimensions or modes");
    }
    const { width, height, count, mode } = review;
    function differs(index) {
      const offset = PREFIX + index * TAG;
      return !same(left, right, offset, offset + TAG);
    }
    const changed = [...mode].filter((_, channel) => differs(channel));
    const buckets = Array.from({ length: FIELD }, (_, bucket) => bucket);
    const hits = rows.map((row) => buckets.filter((bucket) => differs(4 + row * FIELD + bucket)));
    const changedBuckets = hits.map((row) => row.length);
    const widest = Math.max(...changedBuckets);
    if (Boolean(changed.length) !== Boolean(widest) || (!count && changed.length)) {
      throw new Error("inconsistent channel or coverage data");
    }

    const resultPlan = changed.length
      ? locate(hits, width * height)
      : { forced: new Map(), unknown: [], reason: null };
    const { forced, unknown } = resultPlan;
    const answered = answers !== null;
    if (Math.max(forced.size, widest) > count) throw new Error("more changes than protected pixels");
    if (resultPlan.reason && count <= LIMIT) throw new Error("overflow with too few protected pixels");
    const reason = answered ? null : resultPlan.reason;
    const indices = answered
      ? await resolve(answers, left, right, review, hits, resultPlan)
      : reason ? [] : [...forced.keys()].sort((a, b) => a - b);
    let status = count ? "pass" : "no_coverage";
    if (reason) status = "overflow";
    else if (indices.length) status = "fail";
    return {
      status, width, height, mode,
      outside_pixels: count,
      changed_channels: changed,
      coordinates: indices.map((index) => [index % width, Math.floor(index / width)]),
      lower_bound: reason ? Math.max(LIMIT + 1, forced.size, widest) : indices.length,
      changed_buckets: changedBuckets,
      witnesses: indices.map((index) => forced.get(index) ?? null),
      reason,
      questions: unknown.length,
      answered,
      hits,
    };
  }

  return { compare };
})();

if (typeof module !== "undefined" && module.exports) {
  module.exports = ReceiptCodec;
}
