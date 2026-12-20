"""Statistics helpers written with the standard library and numpy only."""

from __future__ import annotations

import math

import numpy as np


def norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def norm_ppf(p: float) -> float:
    """Inverse standard normal CDF by bisection (accurate to ~1e-12)."""
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0, 1)")
    lo, hi = -40.0, 40.0
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if norm_cdf(mid) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def auc(scores, labels) -> float:
    """Area under the ROC curve via the rank-sum formula; ties get mid-ranks."""
    scores = np.asarray(scores, dtype=float)
    labels = np.asarray(labels).astype(bool)
    n_pos = int(labels.sum())
    n_neg = len(labels) - n_pos
    if n_pos == 0 or n_neg == 0:
        raise ValueError("AUC needs at least one positive and one negative")
    order = np.argsort(scores, kind="mergesort")
    ranks = np.empty(len(scores), dtype=float)
    sorted_scores = scores[order]
    i = 0
    while i < len(scores):
        j = i
        while j + 1 < len(scores) and sorted_scores[j + 1] == sorted_scores[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return float((ranks[labels].sum() - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg))


def expected_rate_in_top(scores, labels, fraction: float) -> float:
    """Outcome rate among the top `fraction` of rows by score.

    Rows tied at the cut-off are taken in proportion, which is the expected
    result of breaking ties at random. This keeps a coarse score (such as a
    3-level tier) from getting credit for a lucky tie-break.
    """
    scores = np.asarray(scores, dtype=float)
    labels = np.asarray(labels, dtype=float)
    k = fraction * len(scores)
    total, taken = 0.0, 0.0
    for s in np.unique(scores)[::-1]:
        mask = scores == s
        n = mask.sum()
        take = min(n, k - taken)
        total += take * labels[mask].mean()
        taken += take
        if taken >= k:
            break
    return float(total / k)
