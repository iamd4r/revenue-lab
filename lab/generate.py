"""Seeded generator for the simulated GTM dataset.

Every causal effect in the data is planted here and written to
data/ground_truth.json, so each analysis method can be scored against the
truth. docs/data.md explains every assumption in plain words.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "revenue_lab.duckdb"
TRUTH_PATH = ROOT / "data" / "ground_truth.json"

DEFAULT_SEED = 7
N_ACCOUNTS = 3000
WINDOW_START = dt.datetime(2026, 1, 5)
WINDOW_DAYS = 182          # touches and opportunities fall inside this window
TOUCH_DAYS = 150           # outbound activity is scheduled in the first 150 days

CHANNELS = ["email", "cold_call", "linkedin", "event", "paid_ad", "referral"]
TIERS = ["A", "B", "C"]

INDUSTRIES = ["Logistics", "Manufacturing", "Healthcare", "Retail",
              "Hospitality", "Construction", "Professional services", "Education"]
INDUSTRY_P = [0.14, 0.14, 0.12, 0.14, 0.12, 0.12, 0.12, 0.10]
TARGET_INDUSTRIES = {"Logistics", "Manufacturing", "Healthcare"}
STATES = ["AL", "FL", "GA", "MS", "LA", "TN", "TX", "NC", "SC", "AR"]
STATE_P = [0.16, 0.14, 0.13, 0.08, 0.09, 0.10, 0.14, 0.08, 0.04, 0.04]
TITLES = ["HR Director", "Operations Manager", "VP People", "Payroll Manager",
          "COO", "Office Manager", "Talent Lead"]

# Fit tier. Reps see the tier, not the latent score.
FIT_SCORE = {"log_employees": 0.55, "target_industry": 0.70, "noise_sd": 0.45}
TIER_SHARES = {"A": 0.15, "B": 0.35, "C": 0.50}

# Who gets touched. Exposure depends on fit tier only: reps work high-fit
# accounts harder. This is the planted confounder.
EXPOSURE_P = {            # P(account receives >= 1 touch of channel) by tier A, B, C
    "email":     (0.85, 0.80, 0.70),
    "cold_call": (0.85, 0.45, 0.15),
    "linkedin":  (0.70, 0.40, 0.20),
    "event":     (0.15, 0.10, 0.05),
    "paid_ad":   (0.40, 0.40, 0.40),
    "referral":  (0.06, 0.04, 0.02),
}
EXTRA_TOUCHES = {          # touches per exposed account = 1 + Poisson(lambda) by tier
    "cold_call": (4.0, 1.5, 0.5),
    "linkedin":  (3.0, 1.0, 0.3),
    "event":     (0.0, 0.0, 0.0),
    "paid_ad":   (1.5, 1.5, 1.5),
    "referral":  (0.0, 0.0, 0.0),
}
SEQUENCE_STEP_DAYS = (0, 3, 7, 12)   # email sequence: 4 steps per enrolled contact

# Opportunity creation: logistic model. These are the planted lead-score
# coefficients and the channel effects (on the log-odds scale).
OPP_MODEL = {
    "intercept": -3.00,
    "log_employees": 0.55,     # per unit of ln(employees / 150)
    "target_industry": 0.70,
    "email": 0.35,
    "cold_call": 0.10,
    "linkedin": 0.08,
    "event": 0.70,
    "paid_ad": 0.05,
    "referral": 1.40,
}
EMPLOYEES_CENTER = 150.0

# Email A/B test: contact-level randomisation, outcome = positive reply within
# 14 days. Additive model, so the planted lift is the same in every tier.
REPLY_RATE = {"A": 0.060, "B": 0.080}
REPLY_TIER_SHIFT = {"A": 0.020, "B": 0.000, "C": -0.010}


def _sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


def log_employees(employees):
    """Feature used by both the generator and the lead-score model."""
    return np.log(np.asarray(employees, dtype=float) / EMPLOYEES_CENTER)


def _ts(days: float) -> dt.datetime:
    return WINDOW_START + dt.timedelta(days=float(days))


def simulate(seed: int = DEFAULT_SEED) -> tuple[dict, dict]:
    """Return (tables, truth). Tables are dicts of numpy-friendly columns."""
    rng = np.random.default_rng(seed)
    n = N_ACCOUNTS

    # --- accounts -------------------------------------------------------
    employees = np.clip(np.round(np.exp(rng.normal(math.log(EMPLOYEES_CENTER), 1.0, n))), 5, 20000).astype(int)
    industry = rng.choice(INDUSTRIES, size=n, p=INDUSTRY_P)
    state = rng.choice(STATES, size=n, p=STATE_P)
    x_emp = log_employees(employees)
    target = np.isin(industry, list(TARGET_INDUSTRIES)).astype(int)
    fit_score = (FIT_SCORE["log_employees"] * x_emp + FIT_SCORE["target_industry"] * target
                 + rng.normal(0, FIT_SCORE["noise_sd"], n))
    order = np.argsort(-fit_score, kind="stable")
    tier = np.empty(n, dtype=object)
    n_a = int(round(TIER_SHARES["A"] * n))
    n_b = int(round(TIER_SHARES["B"] * n))
    tier[order[:n_a]] = "A"
    tier[order[n_a:n_a + n_b]] = "B"
    tier[order[n_a + n_b:]] = "C"
    tier_idx = np.array([TIERS.index(t) for t in tier])
    account_ids = np.array([f"ACC{i + 1:05d}" for i in range(n)])

    # --- contacts -------------------------------------------------------
    n_contacts = np.minimum(1 + rng.poisson(1.6, n), 5)
    c_account, c_ids, c_titles = [], [], []
    contacts_of = []
    k = 0
    for i in range(n):
        ids = []
        for _ in range(n_contacts[i]):
            k += 1
            cid = f"CON{k:06d}"
            ids.append(cid)
            c_ids.append(cid)
            c_account.append(account_ids[i])
            c_titles.append(TITLES[rng.integers(len(TITLES))])
        contacts_of.append(ids)

    # --- exposure (the confounded treatment) ----------------------------
    exposed = {c: (rng.random(n) < np.array(EXPOSURE_P[c])[tier_idx]).astype(int) for c in CHANNELS}

    touches = []        # (account_idx, contact_id, channel, variant, day)
    enrollments = []    # (contact_id, account_idx, variant, enrolled_day, replied, replied_day)
    for i in range(n):
        if exposed["email"][i]:
            start = rng.uniform(0, TOUCH_DAYS - max(SEQUENCE_STEP_DAYS))
            for cid in contacts_of[i]:
                variant = "A" if rng.random() < 0.5 else "B"
                p_reply = REPLY_RATE[variant] + REPLY_TIER_SHIFT[tier[i]]
                replied = rng.random() < p_reply
                reply_day = start + rng.uniform(0.5, 14.0) if replied else None
                enrollments.append((cid, i, variant, start, int(replied), reply_day))
                for step in SEQUENCE_STEP_DAYS:
                    day = start + step + rng.uniform(0, 0.4)
                    if replied and day > reply_day:
                        break      # sequences stop when the contact replies
                    touches.append((i, cid, "email", variant, day))
        for c in CHANNELS[1:]:
            if not exposed[c][i]:
                continue
            count = 1 + rng.poisson(EXTRA_TOUCHES[c][tier_idx[i]])
            for _ in range(count):
                cid = None if c == "paid_ad" else contacts_of[i][rng.integers(len(contacts_of[i]))]
                touches.append((i, cid, c, None, rng.uniform(0, TOUCH_DAYS)))

    # --- opportunities --------------------------------------------------
    m = OPP_MODEL
    logit = m["intercept"] + m["log_employees"] * x_emp + m["target_industry"] * target
    for c in CHANNELS:
        logit = logit + m[c] * exposed[c]
    p_opp = _sigmoid(logit)
    has_opp = rng.random(n) < p_opp

    last_touch = np.full(n, -1.0)
    for i, _, _, _, day in touches:
        last_touch[i] = max(last_touch[i], day)

    opps = []
    follow_ups = []
    for i in np.flatnonzero(has_opp):
        if last_touch[i] >= 0:
            created = min(last_touch[i] + rng.uniform(1, 21), WINDOW_DAYS - 0.5)
        else:
            created = rng.uniform(0, WINDOW_DAYS - 0.5)      # inbound, no outbound touch
        amount = float(np.clip(round(math.exp(rng.normal(math.log(9000) + 0.35 * x_emp[i], 0.5)), -2), 2000, 250000))
        p_win = float(_sigmoid(-1.1 + 0.4 * target[i] + 0.2 * x_emp[i]))
        u = rng.random()
        if u < p_win:
            stage = "Closed Won"
        else:
            stage = rng.choice(["Closed Lost", "Discovery", "Evaluation", "Proposal"], p=[0.45, 0.2, 0.2, 0.15])
        opps.append((i, created, stage, amount))
        # Reps keep calling after an opportunity opens. These touches have no
        # causal effect and must be excluded by any attribution query.
        for _ in range(rng.integers(0, 3)):
            day = created + rng.uniform(1, 20)
            if day < WINDOW_DAYS:
                cid = contacts_of[i][rng.integers(len(contacts_of[i]))]
                follow_ups.append((i, cid, "cold_call", None, day))

    all_touches = sorted(touches + follow_ups, key=lambda t: (t[4], t[0]))

    tables = {
        "accounts": {
            "account_id": account_ids,
            "employees": employees,
            "industry": industry.astype(str),
            "state": state.astype(str),
            "fit_tier": tier.astype(str),
        },
        "contacts": {
            "contact_id": np.array(c_ids),
            "account_id": np.array(c_account),
            "title": np.array(c_titles),
        },
        "touches": {
            "touch_id": np.array([f"T{j + 1:07d}" for j in range(len(all_touches))]),
            "account_id": np.array([account_ids[t[0]] for t in all_touches]),
            "contact_id": np.array([t[1] or "" for t in all_touches]),
            "channel": np.array([t[2] for t in all_touches]),
            "variant": np.array([t[3] or "" for t in all_touches]),
            "touched_at": np.array([_ts(t[4]) for t in all_touches], dtype="datetime64[s]"),
        },
        "opportunities": {
            "opportunity_id": np.array([f"OPP{j + 1:05d}" for j in range(len(opps))]),
            "account_id": np.array([account_ids[o[0]] for o in opps]),
            "created_at": np.array([_ts(o[1]) for o in opps], dtype="datetime64[s]"),
            "stage": np.array([o[2] for o in opps]),
            "amount": np.array([o[3] for o in opps]),
            "closed_won": np.array([o[2] == "Closed Won" for o in opps]),
        },
        "sequence_enrollments": {
            "contact_id": np.array([e[0] for e in enrollments]),
            "account_id": np.array([account_ids[e[1]] for e in enrollments]),
            "variant": np.array([e[2] for e in enrollments]),
            "enrolled_at": np.array([_ts(e[3]) for e in enrollments], dtype="datetime64[s]"),
            "positive_reply": np.array([bool(e[4]) for e in enrollments]),
            "replied_at": np.array([_ts(e[5]) if e[5] is not None else None for e in enrollments], dtype="datetime64[s]"),
        },
    }

    # --- planted truth --------------------------------------------------
    channel_truth = {}
    total_incr = 0.0
    for c in CHANNELS:
        on = exposed[c] == 1
        lift = _sigmoid(logit[on]) - _sigmoid(logit[on] - m[c])
        incr = float(lift.sum())
        total_incr += incr
        channel_truth[c] = {
            "log_odds_effect": m[c],
            "exposed_accounts": int(on.sum()),
            "avg_effect_on_exposed_pp": round(100 * float(lift.mean()), 4),
            "expected_incremental_opps": round(incr, 4),
        }
    for c in CHANNELS:
        channel_truth[c]["true_incremental_share"] = round(channel_truth[c]["expected_incremental_opps"] / total_incr, 6)

    enrolled_tiers = np.array([tier[e[1]] for e in enrollments])
    shift = float(np.mean([REPLY_TIER_SHIFT[t] for t in enrolled_tiers]))
    truth = {
        "seed": seed,
        "description": "Planted causal effects. Written by lab/generate.py; see docs/data.md.",
        "channels": channel_truth,
        "expected_opps_total": round(float(p_opp.sum()), 4),
        "expected_incremental_opps_total": round(total_incr, 4),
        "ab_test": {
            "unit": "contact",
            "outcome": "positive reply within 14 days of enrolment",
            "reply_rate_A": round(REPLY_RATE["A"] + shift, 6),
            "reply_rate_B": round(REPLY_RATE["B"] + shift, 6),
            "true_lift_pp": round(100 * (REPLY_RATE["B"] - REPLY_RATE["A"]), 6),
        },
        "lead_score": {
            "link": "logit",
            "features": {
                "log_employees": "ln(employees / 150)",
                "target_industry": "industry in " + ", ".join(sorted(TARGET_INDUSTRIES)),
                "channel flags": "1 if the account received at least one touch of that channel before the opportunity (or ever, if no opportunity)",
            },
            "coefficients": dict(OPP_MODEL),
        },
    }
    return tables, truth


SCHEMA = {
    "accounts": "account_id VARCHAR PRIMARY KEY, employees INTEGER, industry VARCHAR, state VARCHAR, fit_tier VARCHAR",
    "contacts": "contact_id VARCHAR PRIMARY KEY, account_id VARCHAR, title VARCHAR",
    "touches": "touch_id VARCHAR PRIMARY KEY, account_id VARCHAR, contact_id VARCHAR, channel VARCHAR, variant VARCHAR, touched_at TIMESTAMP",
    "opportunities": "opportunity_id VARCHAR PRIMARY KEY, account_id VARCHAR, created_at TIMESTAMP, stage VARCHAR, amount DOUBLE, closed_won BOOLEAN",
    "sequence_enrollments": "contact_id VARCHAR PRIMARY KEY, account_id VARCHAR, variant VARCHAR, enrolled_at TIMESTAMP, positive_reply BOOLEAN, replied_at TIMESTAMP",
}
NULLABLE_TEXT = {("touches", "contact_id"), ("touches", "variant")}


def load_tables(con, tables: dict) -> None:
    """Create the five tables on an open DuckDB connection and fill them."""
    for name, cols in tables.items():
        con.execute(f"CREATE TABLE {name} ({SCHEMA[name]})")
        # DuckDB reads the dict of numpy arrays through a replacement scan.
        src = {k: (v.astype(str) if v.dtype.kind in "OUS" else v) for k, v in cols.items()}  # noqa: F841
        select = ", ".join(
            f"NULLIF(CAST({k} AS VARCHAR), '')" if (name, k) in NULLABLE_TEXT
            else f"CAST({k} AS VARCHAR)" if v.dtype.kind in "OUS" else k
            for k, v in cols.items())
        con.execute(f"INSERT INTO {name} SELECT {select} FROM src")


def write(db_path: Path = DB_PATH, truth_path: Path = TRUTH_PATH, seed: int = DEFAULT_SEED) -> dict:
    """Simulate and write the DuckDB file and the ground-truth JSON."""
    tables, truth = simulate(seed)
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    con = duckdb.connect(str(db_path))
    try:
        load_tables(con, tables)
    finally:
        con.close()
    truth_path = Path(truth_path)
    truth_path.parent.mkdir(parents=True, exist_ok=True)
    truth_path.write_text(json.dumps(truth, indent=2) + "\n")
    return truth


def in_memory(seed: int = DEFAULT_SEED):
    """Return (connection, truth) for an in-memory copy of the dataset."""
    tables, truth = simulate(seed)
    con = duckdb.connect()
    load_tables(con, tables)
    return con, truth


if __name__ == "__main__":
    t = write()
    print(json.dumps(t["channels"], indent=2))
