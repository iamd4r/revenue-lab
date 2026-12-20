import tempfile
import unittest
from pathlib import Path

from lab import generate, report


class ReportTests(unittest.TestCase):
    def test_report_is_reproducible(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            outputs = []
            for run in ("a", "b"):
                generate.write(d / run / "db.duckdb", d / run / "truth.json", seed=7)
                report.build(d / run / "db.duckdb", d / run / "truth.json", d / run / "reports",
                             demo_dir=None, n_sims=200, n_boot=50, seeds=[1, 2])
                outputs.append((d / run / "reports" / "results.json").read_bytes())
            self.assertEqual(outputs[0], outputs[1])
            self.assertIn(b'"attribution"', outputs[0])

    def test_committed_results_match_a_fresh_run(self):
        """README numbers come from reports/results.json; it must match the code."""
        committed = generate.ROOT / "reports" / "results.json"
        if not committed.exists():
            self.skipTest("reports/results.json not built yet")
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            generate.write(d / "db.duckdb", d / "truth.json", seed=7)
            report.build(d / "db.duckdb", d / "truth.json", d / "reports", demo_dir=None)
            self.assertEqual((d / "reports" / "results.json").read_text(), committed.read_text())


if __name__ == "__main__":
    unittest.main()
