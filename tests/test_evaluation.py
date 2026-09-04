import unittest

from alpha_research.evaluation import Observation, evaluate_cross_section


class EvaluationTests(unittest.TestCase):
    def test_perfect_rank_has_positive_ic_and_spread(self) -> None:
        rows = [Observation("2025-01-02", f"A{i}", float(i), float(i) / 100) for i in range(10)]
        metrics = evaluate_cross_section(rows)
        self.assertAlmostEqual(metrics.mean_ic or 0, 1.0)
        self.assertGreater(metrics.top_minus_bottom_return or 0, 0)

    def test_missing_observations_reduce_coverage(self) -> None:
        rows = [Observation("2025-01-02", "A", 1.0, 0.01), Observation("2025-01-02", "B", None, 0.02)]
        self.assertEqual(evaluate_cross_section(rows).coverage, 0.5)
