import unittest

try:
    import numpy as np
except ImportError:
    np = None
else:
    from scripts.paired_blocks import paired_blocks


@unittest.skipIf(np is None, "optional NumPy helper")
class BlockTests(unittest.TestCase):
    def test_matches_explicit_wrap_truncate_and_joint_draws(self):
        x = np.array([[1., 3.], [2., -4.], [0., 3.], [-6., 0.], [5., 2.]])
        r = paired_blocks(x, length=2, draws=113, seed=432)
        mu = x.mean(0)
        starts = np.random.default_rng(432).integers(0, len(x), (113, 3))
        idx = (starts[:, :, None] + [0, 1]).reshape(113, -1)[:, :5] % len(x)
        null = (x[idx] - mu).mean(axis=1)
        np.testing.assert_allclose(r["mean"], mu)
        np.testing.assert_allclose(r["p"], (1 + (null >= mu - 1e-12).sum(0)) / 114)
        np.testing.assert_allclose(r["lo"], mu - np.quantile(null, .975, axis=0))
        np.testing.assert_allclose(r["hi"], mu - np.quantile(null, .025, axis=0))
        self.assertEqual(r["p_max"], (1 + (null.max(1) >= mu.max() - 1e-12).sum()) / 114)

    def test_refuses_bad_or_degenerate_designs(self):
        for x in ([], [1, 2], [[0], [1]], [[1]] * 6,
                  [[0], [1]] * 4, [[0], [2], [3], [np.nan]]):
            with self.assertRaises(ValueError):
                paired_blocks(x, length=2, draws=30, seed=1)

    def test_duplicate_columns_share_times(self):
        x = np.tile(np.arange(40.)[:, None], (1, 3))
        r = paired_blocks(x, length=5, draws=199, seed=1)
        np.testing.assert_array_equal(r["p"], [r["p_max"]] * 3)
        self.assertGreater(r["p_max"], 0)
