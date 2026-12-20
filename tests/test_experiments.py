import math
import unittest

from lab import experiments
from lab.stats import norm_cdf, norm_ppf


class ExperimentTests(unittest.TestCase):
    def test_z_test_hand_computed(self):
        # A: 100/1000 = 0.10, B: 130/1000 = 0.13.
        # pooled p = 230/2000 = 0.115; SE = sqrt(0.115*0.885*(2/1000)) = 0.014267...
        # z = 0.03 / 0.0142670 = 2.10275; two-sided p = 0.03549
        r = experiments.two_proportion_test(100, 1000, 130, 1000)
        se = math.sqrt(0.115 * 0.885 * 0.002)
        self.assertAlmostEqual(r["z"], 0.03 / se, places=9)
        self.assertAlmostEqual(r["z"], 2.10275, places=4)
        self.assertAlmostEqual(r["p_value"], 0.03549, places=4)
        # Unpooled CI: 0.03 +/- 1.959964 * sqrt(0.09/1000 + 0.1131/1000)
        half = 1.959964 * math.sqrt(0.09 / 1000 + 0.1131 / 1000)
        self.assertAlmostEqual(r["ci"][0], 0.03 - half, places=5)
        self.assertAlmostEqual(r["ci"][1], 0.03 + half, places=5)

    def test_normal_functions(self):
        self.assertAlmostEqual(norm_ppf(0.975), 1.959963985, places=8)
        self.assertAlmostEqual(norm_cdf(norm_ppf(0.2)), 0.2, places=10)

    def test_sample_size_textbook_case(self):
        # 6% -> 8%, alpha 0.05 two-sided, power 0.80: 2,554 per arm.
        self.assertEqual(experiments.sample_size_per_arm(0.06, 0.02), 2554)
        self.assertGreater(experiments.sample_size_per_arm(0.06, 0.01), 4 * 2554 * 0.9)

    def test_aa_peeking_inflates_false_positives(self):
        sim = experiments.aa_peeking(0.07, 20, 60, n_sims=1000, seed=1)
        self.assertLess(abs(sim["fpr_fixed_horizon"] - 0.05), 0.025)
        self.assertGreater(sim["fpr_daily_peeking"], 2 * sim["fpr_fixed_horizon"])
        self.assertGreaterEqual(sim["fpr_daily_peeking"], sim["fpr_weekly_peeking"])

    def test_srm_balanced(self):
        self.assertAlmostEqual(experiments.srm_p_value(500, 500), 1.0)


if __name__ == "__main__":
    unittest.main()
