import math
import unittest

import numpy as np

from clustering import alpha_mask, generate_samples, k_medoids, pairwise_distances
from fuzzy_numbers import (FuzzyNumber, alpha_cut, calculate, compare,
                           fisher_z_membership, fisher_z_std)


class FuzzyNumbersTest(unittest.TestCase):
    def test_membership_shape(self):
        sech2 = lambda z: 1 / np.cosh(z) ** 2
        np.testing.assert_allclose(fisher_z_membership([-1, 0, 0.5], 2, 2), sech2(np.array([-1, 0, 0.5])))
        self.assertEqual(float(fisher_z_membership(0, 3, 17)), 1.0)
        left, right = fisher_z_membership([-0.3, 0.3], 2, 8)
        self.assertNotAlmostEqual(left, right)
        self.assertTrue(np.all(fisher_z_membership([-50, 50, 1000], 4, 6) < 1e-6))
        with self.assertRaises(ValueError):
            fisher_z_membership(0, 0, 5)

    def test_std_and_alpha_cut(self):
        self.assertAlmostEqual(fisher_z_std(2, 2), math.pi / (2 * math.sqrt(3)), places=9)
        low, high = alpha_cut(2, 2, float(1 / np.cosh(1) ** 2))
        self.assertAlmostEqual(low, -1, places=7)
        self.assertAlmostEqual(high, 1, places=7)
        low, high = alpha_cut(3, 12, 0.6)
        np.testing.assert_allclose(fisher_z_membership([low, high], 3, 12), [0.6, 0.6], rtol=1e-7)
        self.assertEqual(alpha_cut(3, 12, 0), (-math.inf, math.inf))
        self.assertEqual(alpha_cut(3, 12, 1), (0.0, 0.0))

    def test_filter(self):
        intervals = [FuzzyNumber(-0.1, 0.1), FuzzyNumber(0, 2), FuzzyNumber(-3, -1)]
        np.testing.assert_array_equal(alpha_mask(intervals, 2, 2, 0.5), [True, False, False])
        np.testing.assert_array_equal(alpha_mask(intervals, 2, 2, 0), [True, True, True])
        np.testing.assert_array_equal(alpha_mask(intervals, 2, 2, 1), [True, False, False])
        with self.assertRaises(ValueError):
            alpha_mask(intervals, 2, 2, 1.1)

    def test_arithmetic(self):
        a, b = FuzzyNumber(2, 4), FuzzyNumber(1, 2)
        for op, expected in [('+', (3, 6)), ('-', (0, 3)), ('*', (2, 8)), ('/', (1, 4))]:
            with self.subTest(operation=op):
                self.assertEqual(calculate(a, b, op), FuzzyNumber(*expected))
        self.assertEqual(calculate(FuzzyNumber(-4, 2), FuzzyNumber(-2, -1), '/'), FuzzyNumber(-2, 4))
        with self.assertRaisesRegex(ValueError, '0'):
            calculate(a, FuzzyNumber(-1, 0), '/')

    def test_compare(self):
        self.assertEqual(compare(FuzzyNumber(1, 2), FuzzyNumber(3, 4)), '<')
        self.assertEqual(compare(FuzzyNumber(2, 3), FuzzyNumber(0, 2)), '≈')
        self.assertEqual(compare(FuzzyNumber(2, 3), FuzzyNumber(-3, -1)), '>')


class ClusteringTest(unittest.TestCase):
    def test_four_distances(self):
        numbers = [FuzzyNumber(0, 3), FuzzyNumber(1, 6)]
        for metric, distance in enumerate((3, 2, 16, np.sqrt(10))):
            with self.subTest(metric=metric):
                np.testing.assert_allclose(pairwise_distances(numbers, metric), [[0, distance], [distance, 0]])

    def test_k_medoids(self):
        numbers = [FuzzyNumber(x, x + 1) for x in (0, 1, 2, 10, 11, 12)]
        labels, medoids = k_medoids(pairwise_distances(numbers), k=2)
        self.assertEqual(set(medoids), {1, 4})
        self.assertEqual(len(set(labels[:3])), 1)
        self.assertEqual(len(set(labels[3:])), 1)
        self.assertNotEqual(labels[0], labels[3])

    def test_generation(self):
        numbers = generate_samples(300, d1=4, d2=12, seed=123)
        self.assertEqual(numbers, generate_samples(300, d1=4, d2=12, seed=123))
        self.assertEqual(len(numbers), 300)
        self.assertTrue(all(item.left < item.right for item in numbers))
        self.assertTrue(any(item.left < 0 for item in numbers))
        self.assertTrue(any(item.right > 0 for item in numbers))
        limit = 4 * fisher_z_std(4, 12) + 1e-9
        self.assertTrue(all(abs(item.center) <= limit for item in numbers))
        self.assertGreater(sum(alpha_mask(numbers, 4, 12, 0.8)), 0)
        with self.assertRaises(ValueError):
            generate_samples(99)
        with self.assertRaises(ValueError):
            generate_samples(150, d1=-1)


if __name__ == '__main__':
    unittest.main()
