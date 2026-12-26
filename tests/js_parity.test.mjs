// Run: node --test tests/
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import test from "node:test";
import "../demo/engine.js";

const read = (f) => JSON.parse(readFileSync(new URL(f, import.meta.url)));
const { sha256Hex, bucket, assign, srm, indep, sampleSize, readout } = globalThis.Assign;

test("sha256 matches node crypto, across block boundaries", () => {
  for (let n = 0; n < 200; n++) {
    const s = "é" + "x".repeat(n);
    assert.equal(sha256Hex(s), createHash("sha256").update(s).digest("hex"));
  }
});
test("buckets match the Python engine", () => {
  for (const v of read("vectors.json"))
    if (["sha256", "fnv1a"].includes(v.hasher))
      assert.equal(bucket(v.salt, v.unit_id, v.hasher), v.bucket);
});
test("full decisions match the Python engine", () => {
  const { experiment, decisions } = read("decisions.json");
  for (const d of decisions) {
    const got = assign(experiment, d.unit_id);
    assert.deepEqual([got.variant, got.layerBucket, got.variantBucket],
      [d.variant, d.layer_bucket, d.variant_bucket]);
  }
});
test("p-values match scipy", () => {
  assert.ok(Math.abs(srm(5100, 4900) - 0.04550026) < 1e-6);
  assert.ok(Math.abs(indep([[260, 240], [230, 270]]) - 0.0577296) < 1e-6);
});
test("readouts and sample size match the Python analysis", () => {
  assert.equal(sampleSize(0.1, 0.15), 6693);
  for (const v of read("readouts.json")) {
    const r = readout(v);
    assert.equal(r.decision, v.decision);
    for (const k of ["p", "low", "high"]) assert.ok(Math.abs(r[k] - v[k]) < 1e-6, k);
  }
});
