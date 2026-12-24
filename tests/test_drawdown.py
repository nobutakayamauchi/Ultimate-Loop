import unittest

try:
    import numpy as np
except ImportError:
    np = None
else:
    from scripts.drawdown import paired_drawdown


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
