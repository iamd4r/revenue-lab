"""Rule-based attribution in SQL, an incremental estimate, and scoring
against the channel effects planted by the generator."""

from __future__ import annotations

import numpy as np

from . import generate
from .db import account_exposure, query_columns, sql_text

CHANNELS = generate.CHANNELS
TIERS = generate.TIERS
METHODS = ["first_touch", "last_touch", "linear", "time_decay", "position_based"]
METHOD_LABELS = {
    "first_touch": "First touch",
    "last_touch": "Last touch",
    "linear": "Linear",
    "time_decay": "Time decay (7-day half-life)",
    "position_based": "Position based (40/20/40)",
    "naive_incremental": "Exposed vs unexposed (no adjustment)",
    "incremental": "Incremental, stratified by fit tier",
}


def credits(con, method: str) -> dict[str, np.ndarray]:
    """Per-touch credit rows (opportunity_id, touch_id, channel, credit)."""
    con.execute(sql_text("attribution_paths"))
    return query_columns(con, sql_text(f"attribution_{method}"))


def channel_shares(credit_by_channel: dict[str, float]) -> dict[str, float]:
    clipped = {c: max(0.0, float(credit_by_channel.get(c, 0.0))) for c in CHANNELS}
    total = sum(clipped.values())
    return {c: (clipped[c] / total if total else 0.0) for c in CHANNELS}


def mae_pp(shares: dict[str, float], truth_shares: dict[str, float]) -> float:
    """Mean absolute error of channel credit share, in percentage points."""
    return float(np.mean([abs(shares[c] - truth_shares[c]) for c in CHANNELS]) * 100)


def _tier_effects(exp: dict, channel: str, idx=None):
    """Sum over tiers of n_exposed * (rate_exposed - rate_unexposed)."""
    tier, y, x = exp["fit_tier"], exp["has_opp"], exp[channel]
    if idx is not None:
        tier, y, x = tier[idx], y[idx], x[idx]
    total = 0.0
    for t in TIERS:
        m = tier == t
        on, off = m & (x == 1), m & (x == 0)
        if on.sum() == 0 or off.sum() == 0:
            continue
        total += on.sum() * (y[on].mean() - y[off].mean())
    return float(total)


def incremental_estimate(exp: dict, n_boot: int = 1000, seed: int = 11) -> dict:
    """Stratified (fit-tier) estimate of extra opportunities per channel.

    Within a tier the generator assigns channels independently of company
    size and industry, so comparing exposed and unexposed accounts inside a
    tier removes the confounding. This equals a regression with tier dummies
    and a channel-by-tier interaction. CIs come from a bootstrap that
    resamples accounts within each tier.
    """
    rng = np.random.default_rng(seed)
    tier = exp["fit_tier"]
    tier_idx = [np.flatnonzero(tier == t) for t in TIERS]
    boots = np.empty((n_boot, len(CHANNELS)))
    for b in range(n_boot):
        idx = np.concatenate([rng.choice(ix, size=len(ix), replace=True) for ix in tier_idx])
        boots[b] = [_tier_effects(exp, c, idx) for c in CHANNELS]
    out = {}
    for j, c in enumerate(CHANNELS):
        lo, hi = np.percentile(boots[:, j], [2.5, 97.5])
        out[c] = {"incremental_opps": round(_tier_effects(exp, c), 2),
                  "ci95": [round(float(lo), 2), round(float(hi), 2)]}
    return out


def naive_estimate(exp: dict) -> dict:
    """Exposed minus unexposed opportunity rate, ignoring fit tier."""
    y = exp["has_opp"]
    out = {}
    for c in CHANNELS:
        on = exp[c] == 1
        out[c] = round(float(on.sum() * (y[on].mean() - y[~on].mean())), 2)
    return out


def run(con, truth: dict, n_boot: int = 1000) -> dict:
    truth_shares = {c: truth["channels"][c]["true_incremental_share"] for c in CHANNELS}
    methods = {}
    for m in METHODS:
        rows = credits(con, m)
        by_channel = {c: float(rows["credit"][rows["channel"] == c].sum()) for c in CHANNELS}
        shares = channel_shares(by_channel)
        methods[m] = {"label": METHOD_LABELS[m],
                      "credited_opps": {c: round(v, 2) for c, v in by_channel.items()},
                      "share": {c: round(v, 4) for c, v in shares.items()},
                      "mae_pp": round(mae_pp(shares, truth_shares), 2)}

    exp = account_exposure(con)
    naive = naive_estimate(exp)
    shares = channel_shares(naive)
    methods["naive_incremental"] = {"label": METHOD_LABELS["naive_incremental"],
                                    "credited_opps": naive,
                                    "share": {c: round(v, 4) for c, v in shares.items()},
                                    "mae_pp": round(mae_pp(shares, truth_shares), 2)}
    inc = incremental_estimate(exp, n_boot=n_boot) if n_boot else {
        c: {"incremental_opps": round(_tier_effects(exp, c), 2), "ci95": None} for c in CHANNELS}
    shares = channel_shares({c: inc[c]["incremental_opps"] for c in CHANNELS})
    methods["incremental"] = {"label": METHOD_LABELS["incremental"],
                              "credited_opps": {c: inc[c]["incremental_opps"] for c in CHANNELS},
                              "ci95": {c: inc[c]["ci95"] for c in CHANNELS},
                              "share": {c: round(v, 4) for c, v in shares.items()},
                              "mae_pp": round(mae_pp(shares, truth_shares), 2)}
    if n_boot:
        methods["incremental"]["truth_inside_ci95"] = sum(
            inc[c]["ci95"][0] <= truth["channels"][c]["expected_incremental_opps"] <= inc[c]["ci95"][1]
            for c in CHANNELS)
    n_opps = int(con.execute("SELECT count(*) FROM opportunities").fetchone()[0])
    n_with_path = int(con.execute("SELECT count(DISTINCT opportunity_id) FROM opp_paths").fetchone()[0])
    return {
        "opportunities": n_opps,
        "opportunities_with_touch_path": n_with_path,
        "truth": {c: {"share": truth_shares[c],
                      "incremental_opps": truth["channels"][c]["expected_incremental_opps"]} for c in CHANNELS},
        "methods": methods,
        "ranking_by_mae": sorted(methods, key=lambda m: methods[m]["mae_pp"]),
    }


def multi_seed(seeds) -> dict:
    """Re-run every method on fresh datasets to see how stable the ranking is."""
    maes = {m: [] for m in METHODS + ["naive_incremental", "incremental"]}
    for s in seeds:
        con, truth = generate.in_memory(int(s))
        res = run(con, truth, n_boot=0)
        con.close()
        for m in maes:
            maes[m].append(res["methods"][m]["mae_pp"])
    best_rule = np.min([maes[m] for m in METHODS], axis=0)
    return {
        "seeds": [int(s) for s in seeds],
        "mean_mae_pp": {m: round(float(np.mean(v)), 2) for m, v in maes.items()},
        "max_mae_pp": {m: round(float(np.max(v)), 2) for m, v in maes.items()},
        "incremental_beats_every_rule_based_method": int(np.sum(np.array(maes["incremental"]) < best_rule)),
    }
