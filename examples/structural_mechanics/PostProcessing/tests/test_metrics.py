"""Run with: python -m unittest discover -s PostProcessing/tests -v"""
import unittest

import numpy as np

from PostProcessing.metrics.relative_l2 import relative_l2


class RelativeL2Tests(unittest.TestCase):
    def test_identical_vector(self):
        self.assertEqual(relative_l2([[1, 2, 3]], [[1, 2, 3]]), 0.0)

    def test_vector_direction_sensitive(self):
        self.assertAlmostEqual(relative_l2([[-1, 0, 0]], [[1, 0, 0]]), 200.0)

    def test_scalar_percentage(self):
        self.assertAlmostEqual(relative_l2([10, 20], [10, 10]), 100 * np.sqrt(100 / 200))

    def test_zero_reference_is_undefined(self):
        self.assertTrue(np.isnan(relative_l2([0, 1], [0, 0])))

    def test_bad_shapes_fail(self):
        with self.assertRaises(ValueError):
            relative_l2([1, 2], [1])

    def test_nonfinite_fails(self):
        with self.assertRaises(ValueError):
            relative_l2([1, np.nan], [1, 2])


if __name__ == "__main__":
    unittest.main()
