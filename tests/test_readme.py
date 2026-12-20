"""README numbers must match reports/results.json."""

import json
import unittest

from lab import generate

ROOT = generate.ROOT


class ReadmeNumbersTests(unittest.TestCase):
    def test_key_numbers_appear_in_readme(self):
        r = json.loads((ROOT / "reports" / "results.json").read_text())
        readme = (ROOT / "README.md").read_text()
        a, e, s = r["attribution"], r["experiment"], r["lead_score"]
        expected = [f"{a['methods'][m]['mae_pp']:.1f}" for m in a["methods"]]
        expected += [f"{v:.1f}" for v in a["robustness"]["mean_mae_pp"].values()]
        expected += [f"{e['lift_pp']:+.2f} pp", f"{e['p_value']:.4f}", f"{e['power_plan']['required_per_arm']:,}",
                     f"{100 * e['aa_simulation']['fpr_daily_peeking']:.1f}%",
                     f"{100 * e['aa_simulation']['fpr_fixed_horizon']:.1f}%"]
        expected += [f"{m['auc']:.3f}" for m in s["models"].values()]
        expected += [f"{m['top_decile_lift']:.2f}x" for m in s["models"].values()]
        expected += [f"{r['illustrative_business_impact']['budget_misallocation_by_method']['last_touch']['usd_misallocated']:,}"]
        missing = [x for x in expected if x not in readme]
        self.assertEqual(missing, [], "README is out of date with reports/results.json")


if __name__ == "__main__":
    unittest.main()
