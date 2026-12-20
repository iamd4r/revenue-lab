// Pure functions used by the demo. No DOM access here, so node --test can run them.

const SQRT2PI = Math.sqrt(2 * Math.PI);

/** Standard normal CDF. Taylor series for erf, accurate to ~1e-12 for |z| < 6. */
export function normCdf(z) {
  if (z <= -8) return 0;
  if (z >= 8) return 1;
  if (Math.abs(z) > 6) {
    // Mills-ratio tail approximation, more than accurate enough out here.
    const tail = Math.exp(-z * z / 2) / (Math.abs(z) * SQRT2PI);
    return z > 0 ? 1 - tail : tail;
  }
  const x = z / Math.SQRT2;
  let term = x;
  let sum = x;
  for (let n = 1; n < 200; n += 1) {
    term *= (-x * x) / n;
    const add = term / (2 * n + 1);
    sum += add;
    if (Math.abs(add) < 1e-17) break;
  }
  return 0.5 * (1 + (2 / Math.sqrt(Math.PI)) * sum);
}

/** Inverse standard normal CDF by bisection on normCdf (matches lab/stats.py). */
export function normPpf(p) {
  if (!(p > 0 && p < 1)) throw new RangeError("p must be in (0, 1)");
  let lo = -8;
  let hi = 8;
  for (let i = 0; i < 100; i += 1) {
    const mid = (lo + hi) / 2;
    if (normCdf(mid) < p) lo = mid; else hi = mid;
  }
  return (lo + hi) / 2;
}

/**
 * Contacts per arm for a two-sided two-proportion z-test
 * (same formula as lab/experiments.py sample_size_per_arm).
 */
export function sampleSizePerArm(pControl, mdeAbs, alpha = 0.05, power = 0.8) {
  const p1 = pControl;
  const p2 = pControl + mdeAbs;
  if (!(p1 > 0 && p1 < 1 && p2 > 0 && p2 < 1) || mdeAbs === 0) return null;
  if (!(alpha > 0 && alpha < 1 && power > 0 && power < 1)) return null;
  const pBar = (p1 + p2) / 2;
  const zA = normPpf(1 - alpha / 2);
  const zB = normPpf(power);
  const num = zA * Math.sqrt(2 * pBar * (1 - pBar)) + zB * Math.sqrt(p1 * (1 - p1) + p2 * (1 - p2));
  return Math.ceil((num * num) / (mdeAbs * mdeAbs) - 1e-9);
}

/** Precision and recall when every account scoring >= threshold is flagged. */
export function thresholdStats(scores, labels, threshold) {
  let flagged = 0;
  let tp = 0;
  let positives = 0;
  for (let i = 0; i < scores.length; i += 1) {
    if (labels[i]) positives += 1;
    if (scores[i] >= threshold) {
      flagged += 1;
      if (labels[i]) tp += 1;
    }
  }
  return {
    flagged,
    truePositives: tp,
    positives,
    total: scores.length,
    precision: flagged ? tp / flagged : null,
    recall: positives ? tp / positives : null,
  };
}

/** Mean absolute error between two share maps, in percentage points. */
export function maePp(shares, truth, keys) {
  const total = keys.reduce((acc, k) => acc + Math.abs(shares[k] - truth[k]), 0);
  return (100 * total) / keys.length;
}

/** Round "nice" tick values from 0 to at least max. */
export function niceTicks(max, target = 5) {
  if (!(max > 0)) return [0, 1];
  const raw = max / target;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw);
  const ticks = [];
  for (let v = 0; v <= max + step * 1e-9; v += step) ticks.push(Number(v.toFixed(10)));
  if (ticks[ticks.length - 1] < max) ticks.push(Number((ticks[ticks.length - 1] + step).toFixed(10)));
  return ticks;
}

export function fmtPct(v, digits = 1) {
  return v === null || v === undefined || Number.isNaN(v) ? "n/a" : `${(100 * v).toFixed(digits)}%`;
}

export function fmtInt(v) {
  return Math.round(v).toLocaleString("en-US");
}
