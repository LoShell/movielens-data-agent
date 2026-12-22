import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import numpy as np

from iteration4 import nearest, sample_indices, silhouette, pca_analysis


class RuleTests(unittest.TestCase):
    def test_sampling_includes_endpoints_without_duplicates(self):
        for n in (0, 1, 2, 31, 32, 33, 851):
            indices = sample_indices(n)
            self.assertEqual(len(indices), min(n, 32))
            self.assertEqual(len(set(indices)), len(indices))
            if n:
                self.assertEqual(indices[0], 0)
                self.assertEqual(indices[-1], n-1)

    def test_equal_distance_nearest_ties_use_user_id(self):
        ids = np.arange(20, 0, -1)
        actual = nearest(np.zeros((1, 18)), np.zeros((20, 18)), ids)
        np.testing.assert_array_equal(actual[0], np.arange(1, 11))

    def test_silhouette_rejects_single_represented_cluster(self):
        with self.assertRaises(ValueError):
            silhouette(np.zeros((3, 18)), np.zeros(3))

    def test_failed_validation_falls_back_to_identity(self):
        rng = np.random.RandomState(7)
        xs = [rng.random_sample((n, 18)) for n in (10, 7, 9)]
        ids = [np.arange(n) for n in (10, 7, 9)]
        def failed_validation(original, reduced):
            return np.zeros(len(original)) if len(original) == 7 else np.ones(len(original))
        with tempfile.TemporaryDirectory() as directory, patch('iteration4.retention', side_effect=failed_validation):
            result = pca_analysis(xs, ids, Path(directory))
        self.assertEqual(result['dimension'], 18)
        self.assertEqual(result['testRetention'], 1)
        self.assertEqual(result['testRMSE'], 0)


if __name__ == '__main__':
    unittest.main()
