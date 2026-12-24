import unittest

try:
    import numpy as np
except ImportError:
    np = None
else:
    from scripts.drawdown import drawdown_episode, paired_drawdown


def moves(seq):
    return {f"2024-03-{i:02}": v for i, v in enumerate(seq, 1)}


def brute(seq):
    nav = peak = 1.
    loss = 0.
    for r in seq:
        nav *= 1 + r
        peak = max(peak, nav)
        loss = max(loss, 1 - nav / peak)
    return loss


@unittest.skipIf(np is None, "optional NumPy helper")
class DrawdownTests(unittest.TestCase):
    def setUp(self):
        self.ref = moves([-.1, -.1, .2, .2, 0])
        self.other = moves([-.1, .2, -.1, .2, 0])
        self.opt = dict(length=2, draws=101, seed=45, stationary=True)

    def test_initial_peak_same_mean_different_order_and_ties(self):
        a, b = self.ref, self.other
        out = paired_drawdown(a, a, {"x": b, "copy": a}, **self.opt)
        x, copy = out["x"], out["copy"]
        self.assertAlmostEqual(x["benchmark"], .19)
        self.assertAlmostEqual(x["candidate"], .1)
        self.assertAlmostEqual(x["delta"], .09)
        self.assertEqual(copy["improved"], 0.)
        self.assertEqual(copy["tied"], 1.)
        self.assertEqual(copy["q025"], 0.)
        self.assertEqual(copy["q975"], 0.)
        self.assertNotIn("p", x)
        rev = paired_drawdown(a, b, {"x": a}, **self.opt)["x"]
        self.assertAlmostEqual(rev["delta"], -x["delta"])
        self.assertAlmostEqual(rev["q025"], -x["q975"])
        self.assertAlmostEqual(x["improved"] + rev["improved"] + x["tied"], 1.)

    def test_both_methods_match_scalar_wealth_paths_at_batch_boundary(self):
        a, b = self.ref, self.other
        for stationary in (False, True):
            opts = dict(self.opt, stationary=stationary, draws=2051)
            out = paired_drawdown(a, a, {"x": b}, **opts)["x"]
            start, reset = [np.random.default_rng(s) for s in np.random.SeedSequence(45).spawn(2)]
            sample = []
            for _ in range(opts["draws"]):
                if stationary:
                    heads = start.integers(5, size=5)
                    idx = [heads[0]]
                    for h in heads[1:]:
                        idx.append(h if reset.random() < .5 else (idx[-1] + 1) % 5)
                else:
                    idx = [i % 5 for h in start.integers(5, size=3)
                           for i in (h, h + 1)][:5]
                def loss(path):
                    return brute(list(path.values())[k] for k in idx)
                sample.append(loss(a) - loss(b))
            np.testing.assert_allclose([out["q025"], out["median"], out["q975"]],
                                       np.quantile(sample, [.025, .5, .975]), atol=1e-14)
            self.assertEqual(out["improved"], np.mean(np.array(sample) > 1e-12))
            self.assertEqual(out["tied"], np.mean(np.abs(sample) <= 1e-12))
            self.assertEqual(out, paired_drawdown(a, a, {"x": b}, **opts)["x"])

    def test_missing_reordered_or_bad_observations_fail(self):
        a = self.ref
        for invalid in (True, -1, -1.1, "0", float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                paired_drawdown(a, a, {"x": dict(a, **{min(a): invalid})}, **self.opt)
        for c in ({}, {"x": {}}, {"x": dict(reversed(list(a.items())))}, {" ": a}):
            with self.assertRaises(ValueError):
                paired_drawdown(a, a, c, **self.opt)
        for days in ([], sorted(a)[:-1], [*a, max(a)], sorted(a, reverse=True)):
            with self.assertRaises(ValueError):
                paired_drawdown(days, a, {"x": a}, **self.opt)
        for bad in (dict(length=0), dict(length=3), dict(draws=True), dict(seed=-1),
                    dict(stationary="false")):
            with self.assertRaises(ValueError):
                paired_drawdown(a, a, {"x": a}, **dict(self.opt, **bad))

    def test_first_trough_last_equal_peak_and_recovery(self):
        def episode(*levels):
            path = moves(levels)
            return drawdown_episode(path, path, initial=100)

        self.assertAlmostEqual(episode(90, 81, 89.1, 98.01)["loss"], .19)
        self.assertAlmostEqual(episode(110, 99, 108.9, 98.01)["loss"], .109)
        self.assertAlmostEqual(episode(90)["loss"], .1)
        self.assertEqual(episode(80, 100)["observed_sessions"], 2)
        self.assertIsNone(episode(80, 100)["peak"])
        self.assertEqual(episode(80, 99)["observed_sessions"], 2)
        self.assertTrue(episode(80, 99)["censored"])
        self.assertIsNone(episode(80, 99)["recovery"])
        self.assertEqual(episode(100, 101), dict(loss=0., peak=None, trough=None,
                         recovery=None, observed_sessions=0, censored=False))
        result = episode(120, 120, 60, 60, 119, 120, 60, 120)
        self.assertEqual(result, dict(loss=.5, peak="2024-03-02", trough="2024-03-03",
                                      recovery="2024-03-06", observed_sessions=4, censored=False))
        for bad in (0, -1, True, float("nan")):
            with self.assertRaises(ValueError):
                episode(100, bad)
            with self.assertRaises(ValueError):
                drawdown_episode(self.ref, moves([1] * 5), initial=bad)
        with self.assertRaises(ValueError):
            drawdown_episode(self.ref, moves([100]), initial=100)

    def test_fixed_edges_only_resample_interior_and_preserve_peak(self):
        a = moves([-.2, 0, 0, 0, 0, -.25])
        b = moves([0, 0, 0, 0, 0, 0])
        for scheme in (True, False):
            opt = dict(self.opt, stationary=scheme, fixed_edges=True)
            r = paired_drawdown(a, a, {"b": b, "copy": a}, **opt)
            for key in ("q025", "q05", "median", "q95", "q975", "delta"):
                self.assertAlmostEqual(r["b"][key], .4)
                self.assertEqual(r["copy"][key], 0.)
            self.assertEqual(r["b"]["improved"], 1.)
            self.assertEqual(r["copy"]["tied"], 1.)
            with self.assertRaises(ValueError):
                paired_drawdown(self.ref, self.ref, {"b": self.other}, **opt)
        with self.assertRaises(ValueError):
            paired_drawdown(a, a, {"b": b}, fixed_edges=1, **self.opt)

    def test_fixed_edges_match_scalar_paths_for_both_schemes(self):
        a = moves([.3, -.1, .2, -.3, .15, -.15, -.04])
        b = moves([-.2, .05, -.1, .05, .04, -.03, .01])
        for scheme in (False, True):
            opts = dict(self.opt, stationary=scheme, fixed_edges=True)
            x = paired_drawdown(a, a, {"b": b}, **opts)["b"]
            start, reset = [np.random.default_rng(s) for s in np.random.SeedSequence(45).spawn(2)]
            sample = []
            for _ in range(opts["draws"]):
                if scheme:
                    seq = list(start.integers(1, 6, size=5))
                    for i in range(1, 5):
                        if reset.random() >= .5:
                            seq[i] = seq[i-1] % 5 + 1
                else:
                    seq = [j for k in start.integers(1, 6, size=3)
                           for j in (k, k % 5 + 1)][:5]
                def loss(series):
                    return brute(list(series.values())[i] for i in (0, *seq, 6))
                sample.append(loss(a) - loss(b))
            np.testing.assert_allclose([x["q05"], x["median"], x["q95"]],
                                       np.quantile(sample, [.05, .5, .95]), atol=1e-14)
