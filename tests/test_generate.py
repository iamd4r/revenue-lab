import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from lab import generate


class GeneratorTests(unittest.TestCase):
    def test_same_seed_same_data(self):
        t1, truth1 = generate.simulate(7)
        t2, truth2 = generate.simulate(7)
        self.assertEqual(truth1, truth2)
        for name in t1:
            for col in t1[name]:
                np.testing.assert_array_equal(t1[name][col], t2[name][col], err_msg=f"{name}.{col}")

    def test_different_seed_different_data(self):
        _, a = generate.simulate(7)
        _, b = generate.simulate(8)
        self.assertNotEqual(a["channels"], b["channels"])

    def test_written_database_matches_simulation(self):
        with tempfile.TemporaryDirectory() as d:
            truth = generate.write(Path(d) / "x.duckdb", Path(d) / "t.json", seed=7)
            self.assertEqual(json.loads((Path(d) / "t.json").read_text()), truth)
            tables, _ = generate.simulate(7)
            import duckdb
            con = duckdb.connect(str(Path(d) / "x.duckdb"), read_only=True)
            for name, cols in tables.items():
                n = con.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
                self.assertEqual(n, len(next(iter(cols.values()))), name)
            con.close()

    def test_truth_shares_sum_to_one(self):
        _, truth = generate.simulate(7)
        total = sum(v["true_incremental_share"] for v in truth["channels"].values())
        self.assertAlmostEqual(total, 1.0, places=4)

    def test_confounding_is_planted(self):
        """High-fit accounts get more cold calls: the trap naive methods fall into."""
        con, _ = generate.in_memory(7)
        rows = dict(con.execute("""
            SELECT a.fit_tier, count(t.touch_id) / count(DISTINCT a.account_id)
            FROM accounts a LEFT JOIN touches t ON t.account_id = a.account_id AND t.channel = 'cold_call'
            GROUP BY 1""").fetchall())
        con.close()
        self.assertGreater(rows["A"], 3 * rows["C"])


if __name__ == "__main__":
    unittest.main()
