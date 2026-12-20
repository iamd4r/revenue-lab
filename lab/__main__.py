"""Command line: python -m lab generate | report | all."""

from __future__ import annotations

import argparse
import json

from . import generate, report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m lab", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="rebuild data/revenue_lab.duckdb and data/ground_truth.json")
    g.add_argument("--seed", type=int, default=generate.DEFAULT_SEED)
    sub.add_parser("report", help="run every analysis and write reports/ and docs/data/")
    a = sub.add_parser("all", help="generate, then report")
    a.add_argument("--seed", type=int, default=generate.DEFAULT_SEED)
    args = parser.parse_args(argv)

    if args.cmd in ("generate", "all"):
        truth = generate.write(seed=args.seed)
        print(f"wrote {generate.DB_PATH.relative_to(generate.ROOT)} and "
              f"{generate.TRUTH_PATH.relative_to(generate.ROOT)} (seed {truth['seed']})")
    if args.cmd in ("report", "all"):
        r = report.build()
        a_, e, s = r["attribution"], r["experiment"], r["lead_score"]
        print(json.dumps({
            "attribution_error_pp": {m: a_["methods"][m]["mae_pp"] for m in a_["ranking_by_mae"]},
            "ab_lift_pp": e["lift_pp"], "ab_ci95_pp": e["ci95_pp"], "ab_true_lift_pp": e["true_lift_pp"],
            "aa_fpr_daily_peeking": e["aa_simulation"]["fpr_daily_peeking"],
            "lead_score_auc": {k: v["auc"] for k, v in s["models"].items()},
        }, indent=2))
        print("wrote reports/results.json, reports/results.md, docs/data/*.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
