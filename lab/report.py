"""Run every analysis and write reports/results.json and reports/results.md.

README and demo numbers come from these files. results.json holds no
timestamps, so the same seed always produces a byte-identical file.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from . import attribution, experiments, generate, scoring
from .db import open_db

REPORTS_DIR = generate.ROOT / "reports"
DEMO_DATA_DIR = generate.ROOT / "docs" / "data"
ROBUSTNESS_SEEDS = list(range(1, 21))

# Illustrative-estimate assumptions. These are not measured; see README.
ILLUSTRATIVE = {
    "annual_outbound_budget_usd": 500_000,
    "sequence_tests_per_year": 12,
}


def dataset_summary(con, truth: dict) -> dict:
    count = lambda t: int(con.execute(f"SELECT count(*) FROM {t}").fetchone()[0])  # noqa: E731
    tiers = con.execute("""
        SELECT a.fit_tier, count(*), count(o.opportunity_id)
        FROM accounts a LEFT JOIN opportunities o USING (account_id)
        GROUP BY 1 ORDER BY 1""").fetchall()
    touches = con.execute("SELECT channel, count(*) FROM touches GROUP BY 1").fetchall()
    return {
        "seed": truth["seed"],
        "rows": {t: count(t) for t in ["accounts", "contacts", "touches", "opportunities", "sequence_enrollments"]},
        "touches_by_channel": {c: n for c, n in sorted(touches, key=lambda r: generate.CHANNELS.index(r[0]))},
        "opportunity_rate_by_tier": {t: round(o / n, 4) for t, n, o in tiers},
        "expected_incremental_opps_total": truth["expected_incremental_opps_total"],
    }


def illustrative(results: dict) -> dict:
    budget = ILLUSTRATIVE["annual_outbound_budget_usd"]
    misallocated = {}
    for m, v in results["attribution"]["methods"].items():
        tvd = 0.5 * sum(abs(v["share"][c] - results["attribution"]["truth"][c]["share"])
                        for c in generate.CHANNELS)
        misallocated[m] = {"share_of_budget_misallocated": round(tvd, 4),
                           "usd_misallocated": int(round(tvd * budget, -3))}
    sim = results["experiment"]["aa_simulation"]
    n = ILLUSTRATIVE["sequence_tests_per_year"]
    return {
        "label": "illustrative estimate, not a measured result",
        "assumptions": {
            **ILLUSTRATIVE,
            "budget_follows_credit": "spend is split across channels in proportion to each method's credit share",
            "planted_world_is_real": "the simulated channel effects stand in for a real team's effects",
            "tests_have_no_true_effect": "for the false-winner count, every test is A/A",
        },
        "budget_misallocation_by_method": misallocated,
        "false_winners_per_year": {
            "fixed_horizon": round(n * sim["fpr_fixed_horizon"], 1),
            "weekly_peeking": round(n * sim["fpr_weekly_peeking"], 1),
            "daily_peeking": round(n * sim["fpr_daily_peeking"], 1),
        },
    }


def build(db_path: Path = generate.DB_PATH, truth_path: Path = generate.TRUTH_PATH,
          reports_dir: Path = REPORTS_DIR, demo_dir: Path | None = DEMO_DATA_DIR,
          n_sims: int = 2000, n_boot: int = 1000, seeds=ROBUSTNESS_SEEDS) -> dict:
    db_path, truth_path = Path(db_path), Path(truth_path)
    if not db_path.exists() or not truth_path.exists():
        generate.write(db_path, truth_path)
    truth = json.loads(truth_path.read_text())
    con = open_db(db_path)
    try:
        lead = scoring.run(con, truth)
        heldout = lead.pop("heldout_scores")
        results = {
            "note": "Simulated data with planted ground truth. Produced by `python -m lab report`.",
            "dataset": dataset_summary(con, truth),
            "attribution": attribution.run(con, truth, n_boot=n_boot),
            "experiment": experiments.run(con, truth, n_sims=n_sims),
            "lead_score": lead,
        }
    finally:
        con.close()
    results["attribution"]["robustness"] = attribution.multi_seed(seeds)
    results["illustrative_business_impact"] = illustrative(results)

    reports_dir = Path(reports_dir)
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    (reports_dir / "results.md").write_text(to_markdown(results))
    if demo_dir is not None:
        demo_dir = Path(demo_dir)
        demo_dir.mkdir(parents=True, exist_ok=True)
        (demo_dir / "results.json").write_text(json.dumps(results, separators=(",", ":")) + "\n")
        (demo_dir / "heldout_scores.json").write_text(json.dumps(heldout, separators=(",", ":")) + "\n")
        (demo_dir / "meta.json").write_text(json.dumps(
            {"snapshot_date": dt.date.today().isoformat(), "seed": truth["seed"]}) + "\n")
    return results


def _pct(v: float, digits: int = 1) -> str:
    return f"{100 * v:.{digits}f}%"


def to_markdown(r: dict) -> str:
    a, e, s, d = r["attribution"], r["experiment"], r["lead_score"], r["dataset"]
    ch = generate.CHANNELS
    lines = [
        "# Revenue Lab results",
        "",
        "Simulated data, planted ground truth. Regenerate with `python -m lab generate && python -m lab report`.",
        "",
        f"Seed {d['seed']}: {d['rows']['accounts']:,} accounts, {d['rows']['contacts']:,} contacts, "
        f"{d['rows']['touches']:,} touches, {d['rows']['opportunities']:,} opportunities, "
        f"{d['rows']['sequence_enrollments']:,} sequence enrolments.",
        "",
        "## Attribution vs planted incremental effect",
        "",
        "Credit share per channel. Error is the mean absolute error of share against the true incremental share, "
        "in percentage points (lower is better).",
        "",
        "| Method | " + " | ".join(ch) + " | Error (pp) |",
        "| --- | " + " | ".join("---:" for _ in ch) + " | ---: |",
        "| **Truth** | " + " | ".join(_pct(a["truth"][c]["share"]) for c in ch) + " | 0.0 |",
    ]
    for m in a["ranking_by_mae"]:
        v = a["methods"][m]
        lines.append(f"| {v['label']} | " + " | ".join(_pct(v["share"][c]) for c in ch) + f" | {v['mae_pp']:.1f} |")
    inc = a["methods"]["incremental"]
    lines += [
        "",
        "Incremental opportunities per channel (stratified by fit tier, 95% bootstrap CI) vs truth:",
        "",
        "| Channel | Estimate | 95% CI | Truth |",
        "| --- | ---: | ---: | ---: |",
    ]
    for c in ch:
        lo, hi = inc["ci95"][c]
        lines.append(f"| {c} | {inc['credited_opps'][c]:.1f} | {lo:.1f} to {hi:.1f} | "
                     f"{a['truth'][c]['incremental_opps']:.1f} |")
    rob = a["robustness"]
    lines += [
        "",
        f"Truth inside the 95% CI for {inc['truth_inside_ci95']} of {len(ch)} channels.",
        "",
        f"Across seeds {rob['seeds'][0]} to {rob['seeds'][-1]} (fresh datasets, no bootstrap), mean error in pp: "
        + ", ".join(f"{a['methods'][m]['label']} {rob['mean_mae_pp'][m]:.1f}" for m in a["ranking_by_mae"])
        + f". The incremental estimate beat every rule-based method on "
        f"{rob['incremental_beats_every_rule_based_method']} of {len(rob['seeds'])} seeds.",
        "",
        "## Email sequence A/B test",
        "",
        f"| Arm | Contacts | Replies | Reply rate |",
        "| --- | ---: | ---: | ---: |",
        f"| A | {e['arms']['A']['n']:,} | {e['arms']['A']['replies']} | {_pct(e['rate_a'], 2)} |",
        f"| B | {e['arms']['B']['n']:,} | {e['arms']['B']['replies']} | {_pct(e['rate_b'], 2)} |",
        "",
        f"Lift B - A: {e['lift_pp']:+.2f} pp (95% CI {e['ci95_pp'][0]:+.2f} to {e['ci95_pp'][1]:+.2f}), "
        f"z = {e['z']:.2f}, p = {e['p_value']:.4f}. Planted lift: {e['true_lift_pp']:+.2f} pp, "
        f"{'inside' if e['true_lift_inside_ci'] else 'outside'} the CI. Sample ratio check p = {e['srm_p_value']:.3f}.",
        "",
        f"Plan: {e['power_plan']['required_per_arm']:,} contacts per arm to detect "
        f"{e['power_plan']['mde_pp']:.1f} pp on a {_pct(e['power_plan']['baseline'], 0)} baseline "
        f"(alpha 0.05, power 0.80). Smallest arm: {e['power_plan']['actual_min_arm']:,}.",
        "",
        f"A/A simulation ({e['aa_simulation']['n_sims']:,} tests, {e['aa_simulation']['days']} days): "
        f"false-positive rate {_pct(e['aa_simulation']['fpr_fixed_horizon'])} looking once, "
        f"{_pct(e['aa_simulation']['fpr_weekly_peeking'])} peeking weekly, "
        f"{_pct(e['aa_simulation']['fpr_daily_peeking'])} peeking daily.",
        "",
        "## Lead score (held-out accounts)",
        "",
        f"Split: {s['split']['train_accounts']:,} train / {s['split']['test_accounts']:,} test accounts "
        f"({s['split']['test_positives']} test positives, base rate {_pct(s['test_base_rate'])}).",
        "",
        "| Model | AUC | Top-decile rate | Top-decile lift |",
        "| --- | ---: | ---: | ---: |",
    ]
    for v in s["models"].values():
        lines.append(f"| {v['label']} | {v['auc']:.3f} | {_pct(v['top_decile_rate'])} | {v['top_decile_lift']:.2f}x |")
    lines += ["", "| Coefficient | Planted | Learned | 95% CI |", "| --- | ---: | ---: | ---: |"]
    for c in s["coefficients"]:
        flag = "" if c["planted_inside_ci"] else " (planted outside CI)"
        lines.append(f"| {c['feature']} | {c['planted']:.2f} | {c['learned']:.2f} | "
                     f"{c['ci95'][0]:.2f} to {c['ci95'][1]:.2f}{flag} |")
    imp = r["illustrative_business_impact"]
    lines += [
        "",
        "## Illustrative estimate (not measured)",
        "",
        f"Assumes a ${imp['assumptions']['annual_outbound_budget_usd']:,} budget split in proportion to credit: "
        + ", ".join(f"{a['methods'][m]['label']} misplaces ${imp['budget_misallocation_by_method'][m]['usd_misallocated']:,}"
                    for m in a["ranking_by_mae"]) + ".",
        "",
        f"With {imp['assumptions']['sequence_tests_per_year']} A/A tests a year: "
        f"{imp['false_winners_per_year']['fixed_horizon']} false winners looking once, "
        f"{imp['false_winners_per_year']['daily_peeking']} peeking daily.",
        "",
    ]
    return "\n".join(lines)
