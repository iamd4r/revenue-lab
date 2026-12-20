import unittest

import numpy as np

from lab import generate, scoring
from lab.db import account_exposure
from lab.stats import auc, expected_rate_in_top


class ScoringTests(unittest.TestCase):
    def test_auc_known_cases(self):
        self.assertEqual(auc([0.1, 0.2, 0.3, 0.4], [0, 0, 1, 1]), 1.0)
        self.assertEqual(auc([0.4, 0.3, 0.2, 0.1], [0, 0, 1, 1]), 0.0)
        # Positives 0.35, 0.8; negatives 0.1, 0.4. Pairs won: (0.35>0.1), (0.8>0.1), (0.8>0.4) = 3 of 4.
        self.assertEqual(auc([0.1, 0.4, 0.35, 0.8], [0, 0, 1, 1]), 0.75)
        self.assertEqual(auc([1, 1, 1, 1], [0, 1, 0, 1]), 0.5)   # ties count half

    def test_top_fraction_splits_ties(self):
        # Top 25% of 4 rows = 1 row, but two rows tie at the top: expect their mean.
        self.assertEqual(expected_rate_in_top([2, 2, 1, 1], [1, 0, 0, 0], 0.25), 0.5)

    def test_no_account_in_both_splits(self):
        con, _ = generate.in_memory(7)
        exp = account_exposure(con)
        con.close()
        train, test = scoring.split_accounts(exp["account_id"])
        train_ids = set(exp["account_id"][train].tolist())
        test_ids = set(exp["account_id"][test].tolist())
        self.assertFalse(train_ids & test_ids)
        self.assertEqual(len(train_ids) + len(test_ids), len(exp["account_id"]))
        self.assertEqual(len(set(exp["account_id"].tolist())), len(exp["account_id"]))
        # Split does not depend on row order.
        rev = exp["account_id"][::-1]
        _, test_rev = scoring.split_accounts(rev)
        self.assertEqual(set(rev[test_rev].tolist()), test_ids)

    def test_logistic_recovers_coefficients_on_large_sample(self):
        rng = np.random.default_rng(0)
        X = np.column_stack([np.ones(50000), rng.normal(size=50000), rng.integers(0, 2, 50000)])
        beta = np.array([-1.0, 0.8, 0.5])
        y = (rng.random(50000) < 1 / (1 + np.exp(-X @ beta))).astype(float)
        est, se = scoring.fit_logistic(X, y)
        np.testing.assert_allclose(est, beta, atol=4 * se.max())


if __name__ == "__main__":
    unittest.main()
