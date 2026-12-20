"""Email sequence A/B test: power, the z-test, and the cost of peeking."""

from __future__ import annotations

import math

import numpy as np

from .stats import norm_cdf, norm_ppf


def sample_size_per_arm(p_control: float, mde_abs: float, alpha: float = 0.05, power: float = 0.80) -> int:
    """Contacts per arm for a two-sided two-proportion z-test.

    Uses the standard formula with the pooled variance under H0 and the
    unpooled variance under H1.
    """
    p1, p2 = p_control, p_control + mde_abs
    if not (0 < p1 < 1 and 0 < p2 < 1) or mde_abs == 0:
        raise ValueError("rates must be in (0, 1) and the effect non-zero")
    p_bar = (p1 + p2) / 2.0
    z_a = norm_ppf(1 - alpha / 2.0)
    z_b = norm_ppf(power)
    num = z_a * math.sqrt(2 * p_bar * (1 - p_bar)) + z_b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))
    return int(math.ceil(num ** 2 / mde_abs ** 2))


def two_proportion_test(x_a: int, n_a: int, x_b: int, n_b: int, alpha: float = 0.05) -> dict:
    """Pooled z-test for B - A, plus an unpooled (Wald) CI for the difference."""
    p_a, p_b = x_a / n_a, x_b / n_b
    p_pool = (x_a + x_b) / (n_a + n_b)
    se_pool = math.sqrt(p_pool * (1 - p_pool) * (1 / n_a + 1 / n_b))
    z = (p_b - p_a) / se_pool
    p_value = 2 * (1 - norm_cdf(abs(z)))
    se = math.sqrt(p_a * (1 - p_a) / n_a + p_b * (1 - p_b) / n_b)
    z_crit = norm_ppf(1 - alpha / 2)
    diff = p_b - p_a
    return {"rate_a": p_a, "rate_b": p_b, "diff": diff, "z": z, "p_value": p_value,
            "ci": [diff - z_crit * se, diff + z_crit * se]}


def srm_p_value(n_a: int, n_b: int) -> float:
    """Sample ratio mismatch check against a 50/50 split (chi-square, 1 df)."""
    expected = (n_a + n_b) / 2.0
    chi2 = (n_a - expected) ** 2 / expected + (n_b - expected) ** 2 / expected
    return 2 * (1 - norm_cdf(math.sqrt(chi2)))


def aa_peeking(rate: float, daily_per_arm: float, days: int, n_sims: int = 2000,
               alpha: float = 0.05, seed: int = 2024) -> dict:
    """Simulate A/A tests (no true difference) and count false positives.

    'fixed' looks once, on the last day. 'weekly' and 'daily' stop at the
    first look with p < alpha, which is what a team checking a dashboard
    and calling the winner early does.
    """
    rng = np.random.default_rng(seed)
    n = rng.poisson(daily_per_arm, size=(2, n_sims, days))
    x = rng.binomial(n, rate)
    cn, cx = n.cumsum(axis=2), x.cumsum(axis=2)
    pa, pb = cx[0] / np.maximum(cn[0], 1), cx[1] / np.maximum(cn[1], 1)
    pool = (cx[0] + cx[1]) / np.maximum(cn[0] + cn[1], 1)
    se = np.sqrt(pool * (1 - pool) * (1 / np.maximum(cn[0], 1) + 1 / np.maximum(cn[1], 1)))
    with np.errstate(divide="ignore", invalid="ignore"):
        z = np.where(se > 0, (pb - pa) / se, 0.0)
    sig = np.abs(z) > norm_ppf(1 - alpha / 2)
    daily_hit = np.cumsum(sig, axis=1) > 0                        # stopped by day d
    weekly_days = np.arange(6, days, 7)
    if weekly_days[-1] != days - 1:
        weekly_days = np.append(weekly_days, days - 1)
    weekly_sig = np.zeros_like(sig)
    weekly_sig[:, weekly_days] = sig[:, weekly_days]
    weekly_hit = np.cumsum(weekly_sig, axis=1) > 0
    return {
        "n_sims": n_sims, "days": days, "rate": rate, "daily_per_arm": daily_per_arm, "alpha": alpha,
        "fpr_fixed_horizon": float(sig[:, -1].mean()),
        "fpr_weekly_peeking": float(weekly_hit[:, -1].mean()),
        "fpr_daily_peeking": float(daily_hit[:, -1].mean()),
        "curve": {"day": list(range(1, days + 1)),
                  "daily": [round(float(v), 4) for v in daily_hit.mean(axis=0)],
                  "weekly": [round(float(v), 4) for v in weekly_hit.mean(axis=0)]},
    }


def run(con, truth: dict, n_sims: int = 2000, planned_baseline: float = 0.06,
        planned_mde: float = 0.02) -> dict:
    rows = con.execute("""
        SELECT variant, count(*) AS n, sum(positive_reply::INTEGER) AS x,
               min(enrolled_at) AS first_day, max(enrolled_at) AS last_day
        FROM sequence_enrollments GROUP BY variant ORDER BY variant""").fetchall()
    arms = {r[0]: {"n": int(r[1]), "replies": int(r[2])} for r in rows}
    first = min(r[3] for r in rows)
    last = max(r[4] for r in rows)
    days = (last.date() - first.date()).days + 1
    a, b = arms["A"], arms["B"]
    test = two_proportion_test(a["replies"], a["n"], b["replies"], b["n"])
    true_lift = truth["ab_test"]["true_lift_pp"] / 100
    required = sample_size_per_arm(planned_baseline, planned_mde)
    pooled_rate = (a["replies"] + b["replies"]) / (a["n"] + b["n"])
    sim = aa_peeking(pooled_rate, (a["n"] + b["n"]) / 2 / days, days, n_sims=n_sims)
    r4 = lambda v: round(v, 4)  # noqa: E731
    return {
        "unit": "contact (randomised 50/50 at enrolment)",
        "outcome": truth["ab_test"]["outcome"],
        "arms": arms,
        "enrolment_days": days,
        "rate_a": r4(test["rate_a"]), "rate_b": r4(test["rate_b"]),
        "lift_pp": round(100 * test["diff"], 2),
        "ci95_pp": [round(100 * v, 2) for v in test["ci"]],
        "z": round(test["z"], 3), "p_value": r4(test["p_value"]),
        "significant_at_0_05": bool(test["p_value"] < 0.05),
        "srm_p_value": r4(srm_p_value(a["n"], b["n"])),
        "true_lift_pp": round(100 * true_lift, 2),
        "true_lift_inside_ci": bool(test["ci"][0] <= true_lift <= test["ci"][1]),
        "power_plan": {"baseline": planned_baseline, "mde_pp": round(100 * planned_mde, 2),
                       "alpha": 0.05, "power": 0.80, "required_per_arm": required,
                       "actual_min_arm": min(a["n"], b["n"]),
                       "adequately_powered": min(a["n"], b["n"]) >= required},
        "aa_simulation": sim,
    }
