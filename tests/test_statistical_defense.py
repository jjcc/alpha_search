import unittest

import numpy as np

from alpha_research.statistical_defense import cscv_pbo, hac_mean


class StatisticalDefenseTests(unittest.TestCase):
    def test_hac_mean_of_constant_series_has_zero_uncertainty(self) -> None:
        result = hac_mean(np.array([0.02] * 20), lag=4)
        self.assertAlmostEqual(result["mean"], 0.02)
        self.assertAlmostEqual(result["hac_se"], 0.0)
        self.assertEqual(result["n"], 20)

    def test_cscv_stable_winner_is_not_overfit(self) -> None:
        matrix = np.column_stack([
            np.full(16, 0.03),
            np.full(16, 0.01),
            np.full(16, -0.01),
        ])
        result = cscv_pbo(matrix, blocks=4)
        self.assertEqual(result["splits"], 6)
        self.assertEqual(result["distinct_is_winners"], 1)
        self.assertEqual(result["pbo"], 0.0)
        self.assertEqual(result["median_oos_percentile"], 1.0)


if __name__ == "__main__":
    unittest.main()
