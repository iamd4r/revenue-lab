import unittest

from lab import attribution, generate


class AttributionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con, cls.truth = generate.in_memory(7)

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def test_credit_sums_to_one_per_opportunity(self):
        for m in attribution.METHODS:
            attribution.credits(self.con, m)
            bad = self.con.execute(f"""
                SELECT count(*) FROM (
                    SELECT opportunity_id, sum(credit) AS s
                    FROM ({attribution.sql_text('attribution_' + m).rstrip().rstrip(';')})
                    GROUP BY 1 HAVING abs(s - 1) > 1e-9)""").fetchone()[0]
            self.assertEqual(bad, 0, m)

    def test_every_method_covers_every_opportunity_with_a_path(self):
        self.con.execute(attribution.sql_text("attribution_paths"))
        n_paths = self.con.execute("SELECT count(DISTINCT opportunity_id) FROM opp_paths").fetchone()[0]
        self.assertGreater(n_paths, 0)
        for m in attribution.METHODS:
            rows = attribution.credits(self.con, m)
            self.assertEqual(len(set(rows["opportunity_id"].tolist())), n_paths, m)

    def test_no_credit_for_touches_after_creation(self):
        self.con.execute(attribution.sql_text("attribution_paths"))
        late = self.con.execute("""
            SELECT count(*) FROM opp_paths p JOIN opportunities o USING (opportunity_id)
            WHERE p.touched_at >= o.created_at""").fetchone()[0]
        self.assertEqual(late, 0)

    def test_mae_is_zero_for_truth(self):
        shares = {c: self.truth["channels"][c]["true_incremental_share"] for c in generate.CHANNELS}
        self.assertEqual(attribution.mae_pp(shares, shares), 0.0)

    def test_shares_clip_negative_estimates(self):
        s = attribution.channel_shares({"email": 3, "cold_call": -1, "referral": 1})
        self.assertEqual(s["cold_call"], 0.0)
        self.assertAlmostEqual(s["email"], 0.75)


if __name__ == "__main__":
    unittest.main()
