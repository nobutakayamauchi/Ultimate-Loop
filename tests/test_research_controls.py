"""Synthetic controls only. Neither experiment selects a strategy."""

from importlib.util import find_spec
import unittest


class ResearchControls(unittest.TestCase):
    @unittest.skipUnless(find_spec("pypfopt"), "optional PyPortfolioOpt")
    def test_minimum_variance_uses_training_only(self):
        import pandas as pd
        from pypfopt import EfficientFrontier

        # Orthogonal train columns with a 1:4 variance ratio.
        train = pd.DataFrame({"A": [.01, -.01, .01, -.01] * 2,
                              "B": [.02, .02, -.02, -.02] * 2})
        validation = pd.DataFrame({"A": [.08, -.08], "B": [.01, -.01]})

        def allocate(frame, stop):
            cov = frame.iloc[:stop].cov() * 252
            return pd.Series(EfficientFrontier(None, cov).min_volatility())

        panel = pd.concat([train, validation], ignore_index=True)
        frozen = allocate(panel, len(train))
        self.assertAlmostEqual(frozen["A"], .8)
        self.assertAlmostEqual(frozen["B"], .2)
        self.assertAlmostEqual(allocate(pd.concat([train, 2 * validation]), len(train))["A"], .8)
        self.assertLess(allocate(panel, len(panel))["A"], .5)
        # Lower estimated training risk need not carry over.
        self.assertGreater((validation @ frozen).std(), validation.mean(axis=1).std())

    @unittest.skipUnless(find_spec("qlib"), "optional Qlib")
    def test_label_leakage_positive_and_negative_controls(self):
        import numpy as np
        import pandas as pd
        from qlib.data.dataset import DatasetH
        from qlib.data.dataset.handler import DataHandlerLP
        from qlib.contrib.model.linear import LinearModel

        days = pd.bdate_range("2025-04-01", periods=10)
        index = pd.MultiIndex.from_product([days, ["SIM"]], names=["datetime", "instrument"])
        columns = pd.MultiIndex.from_tuples([("feature", "x"), ("label", "y")])

        def forecast(labels, include_valid):
            frame = pd.DataFrame(list(zip(range(1, 11), labels, strict=True)),
                                 index=index, columns=columns)
            ds = DatasetH(DataHandlerLP.from_df(frame), segments={
                "train": (days[0], days[5]), "valid": (days[6], days[7]),
                "test": (days[8], days[9])})
            model = LinearModel(estimator="ols", include_valid=include_valid)
            return model.fit(ds).predict(ds).to_numpy()

        original = forecast(range(2, 21, 2), False)
        altered = [2, 4, 6, 8, 10, 12] + [999] * 4
        np.testing.assert_allclose(original, [18, 20])
        np.testing.assert_allclose(forecast(altered, False), original)
        self.assertFalse(np.allclose(forecast(altered, True), original))
