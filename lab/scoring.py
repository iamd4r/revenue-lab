"""Lead score: numpy logistic regression vs a fit-tier rule, on a held-out
set of accounts, with the learned coefficients compared to the planted ones."""

from __future__ import annotations

import numpy as np

from . import generate
from .db import account_exposure
from .stats import auc, expected_rate_in_top

FEATURES = ["log_employees", "target_industry"] + generate.CHANNELS
FIRMOGRAPHIC = ["log_employees", "target_industry"]
TEST_FRACTION = 0.30
SPLIT_SEED = 20260105          # fixed; chosen before any model was fitted
RULE_POINTS = {"A": 3, "B": 2, "C": 1}


def design(exp: dict, features=FEATURES) -> np.ndarray:
    cols = {
        "log_employees": generate.log_employees(exp["employees"]),
        "target_industry": np.isin(exp["industry"], list(generate.TARGET_INDUSTRIES)).astype(float),
        **{c: exp[c].astype(float) for c in generate.CHANNELS},
    }
    return np.column_stack([np.ones(len(exp["account_id"]))] + [cols[f] for f in features])


def split_accounts(account_ids, test_fraction: float = TEST_FRACTION, seed: int = SPLIT_SEED):
    """Deterministic account-level split. Each account is one row, so an
    account can only ever land on one side."""
    ids = np.sort(np.asarray(account_ids))
    perm = np.random.default_rng(seed).permutation(len(ids))
    n_test = int(round(test_fraction * len(ids)))
    test_ids = set(ids[perm[:n_test]].tolist())
    is_test = np.array([a in test_ids for a in account_ids])
    return ~is_test, is_test


def fit_logistic(X: np.ndarray, y: np.ndarray, max_iter: int = 50, tol: float = 1e-10):
    """Unregularised logistic regression by Newton-Raphson (IRLS).

    Returns (coefficients, standard errors from the inverse Hessian)."""
    beta = np.zeros(X.shape[1])
    for _ in range(max_iter):
        p = 1 / (1 + np.exp(-X @ beta))
        grad = X.T @ (y - p)
        H = X.T @ (X * (p * (1 - p))[:, None])
        step = np.linalg.solve(H, grad)
        beta = beta + step
        if np.max(np.abs(step)) < tol:
            break
    p = 1 / (1 + np.exp(-X @ beta))
    H = X.T @ (X * (p * (1 - p))[:, None])
    se = np.sqrt(np.diag(np.linalg.inv(H)))
    return beta, se


def predict(X: np.ndarray, beta: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-X @ beta))


def calibration_by_decile(p: np.ndarray, y: np.ndarray) -> list[dict]:
    order = np.argsort(-p, kind="stable")
    out = []
    for d, idx in enumerate(np.array_split(order, 10), start=1):
        out.append({"decile": d, "n": int(len(idx)),
                    "mean_predicted": round(float(p[idx].mean()), 4),
                    "observed_rate": round(float(y[idx].mean()), 4)})
    return out


def run(con, truth: dict) -> dict:
    exp = account_exposure(con)
    y = exp["has_opp"].astype(float)
    train, test = split_accounts(exp["account_id"])
    X = design(exp)
    beta, se = fit_logistic(X[train], y[train])
    p_test = predict(X[test], beta)
    Xf = design(exp, FIRMOGRAPHIC)
    beta_f, _ = fit_logistic(Xf[train], y[train])
    p_firmo = predict(Xf[test], beta_f)
    rules = np.array([RULE_POINTS[t] for t in exp["fit_tier"][test]], dtype=float)
    y_test = y[test]
    base = float(y_test.mean())

    planted = truth["lead_score"]["coefficients"]
    names = ["intercept"] + FEATURES
    coefs = []
    for name, b, s in zip(names, beta, se):
        lo, hi = b - 1.96 * s, b + 1.96 * s
        coefs.append({"feature": name, "planted": planted[name], "learned": round(float(b), 3),
                      "se": round(float(s), 3), "ci95": [round(float(lo), 3), round(float(hi), 3)],
                      "planted_inside_ci": bool(lo <= planted[name] <= hi)})

    def summary(scores):
        top = expected_rate_in_top(scores, y_test, 0.10)
        return {"auc": round(auc(scores, y_test), 4),
                "top_decile_rate": round(top, 4),
                "top_decile_lift": round(top / base, 2)}

    planted_beta = np.array([truth["lead_score"]["coefficients"][n] for n in ["intercept"] + FEATURES])
    p_oracle = predict(X[test], planted_beta)
    order = np.argsort(-p_test, kind="stable")
    return {
        "unit": "account",
        "label": "account opened an opportunity in the 182-day window",
        "split": {"method": "account-level random split, fixed seed, set before fitting",
                  "seed": SPLIT_SEED, "train_accounts": int(train.sum()), "test_accounts": int(test.sum()),
                  "train_positives": int(y[train].sum()), "test_positives": int(y_test.sum())},
        "test_base_rate": round(base, 4),
        "models": {
            "logistic_full": {"label": "Logistic regression (firmographics + channel flags)", **summary(p_test)},
            "logistic_firmographic": {"label": "Logistic regression (firmographics only)", **summary(p_firmo)},
            "rules_fit_tier": {"label": "Rules: fit tier A=3, B=2, C=1", **summary(rules)},
            "oracle_planted": {"label": "Planted model (ceiling, not learnable in practice)", **summary(p_oracle)},
        },
        "calibration": calibration_by_decile(p_test, y_test),
        "coefficients": coefs,
        "planted_inside_ci": sum(c["planted_inside_ci"] for c in coefs),
        "heldout_scores": {"score": [round(float(v), 4) for v in p_test[order]],
                           "label": [int(v) for v in y_test[order]]},
    }
