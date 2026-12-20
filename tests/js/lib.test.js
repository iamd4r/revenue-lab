import { test } from "node:test";
import assert from "node:assert/strict";
import { normCdf, normPpf, sampleSizePerArm, thresholdStats, maePp, niceTicks, fmtPct } from "../../docs/lib.js";

test("normal CDF and inverse match known values", () => {
  assert.ok(Math.abs(normCdf(1.959963984540054) - 0.975) < 1e-10);
  assert.ok(Math.abs(normCdf(0) - 0.5) < 1e-15);
  assert.ok(Math.abs(normPpf(0.975) - 1.959963985) < 1e-8);
  assert.ok(Math.abs(normPpf(0.8) - 0.841621234) < 1e-8);
});

test("sample size matches the Python implementation", () => {
  // python -c "from lab.experiments import sample_size_per_arm as f; print(f(0.06, 0.02))" -> 2554
  assert.equal(sampleSizePerArm(0.06, 0.02, 0.05, 0.8), 2554);
  assert.equal(sampleSizePerArm(0.06, 0, 0.05, 0.8), null);
  assert.equal(sampleSizePerArm(0.99, 0.02, 0.05, 0.8), null);
  assert.ok(sampleSizePerArm(0.06, 0.01) > sampleSizePerArm(0.06, 0.02));
});

test("threshold stats count precision and recall", () => {
  const s = thresholdStats([0.9, 0.8, 0.3, 0.1], [1, 0, 1, 0], 0.5);
  assert.deepEqual(
    { flagged: s.flagged, tp: s.truePositives, p: s.precision, r: s.recall },
    { flagged: 2, tp: 1, p: 0.5, r: 0.5 },
  );
  assert.equal(thresholdStats([0.1], [1], 0.5).precision, null);
});

test("mae and helpers", () => {
  assert.equal(maePp({ a: 0.5, b: 0.5 }, { a: 0.4, b: 0.6 }, ["a", "b"]).toFixed(6), "10.000000");
  assert.deepEqual(niceTicks(0.43, 4), [0, 0.2, 0.4, 0.6]);
  assert.deepEqual(niceTicks(0.5, 5), [0, 0.1, 0.2, 0.3, 0.4, 0.5]);
  assert.equal(fmtPct(0.1234), "12.3%");
});
