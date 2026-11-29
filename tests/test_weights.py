import numpy as np
import pandas as pd
import pytest

from fpl_engine.models.weights import RecencyWeights, effective_rows


def frame(dates, seasons):
    return pd.DataFrame({"kickoff_time": pd.to_datetime(dates, utc=True), "season": seasons})


def test_unweighted_is_all_ones():
    d = frame(["2025-01-01", "2024-01-01"], ["2024-25", "2023-24"])
    assert np.allclose(RecencyWeights()(d), 1.0)


def test_half_life_halves_weight_and_is_relative_to_newest_row():
    d = frame(["2025-01-01", "2024-01-01", "2023-01-01"], ["2024-25", "2023-24", "2022-23"])
    w = RecencyWeights(half_life_days=365)(d)
    assert w.mean() == pytest.approx(1.0)                      # normalised to mean 1
    assert w[1] / w[0] == pytest.approx(0.5, rel=0.01)          # one year older -> half
    assert w[2] / w[0] == pytest.approx(0.25, rel=0.01)


def test_season_multipliers_reuse_last_value_for_older_seasons():
    d = frame(["2025-01-01"] * 4, ["2024-25", "2023-24", "2022-23", "2016-17"])
    w = RecencyWeights(season_multipliers=(1, 0.5))(d)
    assert w[1] / w[0] == pytest.approx(0.5)
    assert w[3] / w[0] == pytest.approx(0.5)                    # 8 seasons back -> last multiplier


def test_effective_rows():
    assert effective_rows(np.ones(100)) == pytest.approx(100)
    assert effective_rows(np.array([1.0, 0.0, 0.0, 0.0])) == pytest.approx(1)


def test_production_defaults():
    # notebook 09 decisions: the minutes model trains from 2016-17 with season weights; every other component
    # stays unweighted on the xG era (2022-23 onwards) with its 365-day window
    from fpl_engine.models.direct import DirectLGBM
    from fpl_engine.models.minutes import MinutesModel
    from fpl_engine.models.simulate import ComponentModel
    from fpl_engine.models.weights import MINUTES_WEIGHTS
    assert MinutesModel().sample_weight is None
    assert DirectLGBM().sample_weight is None and DirectLGBM().train_from == "2022-23"
    cm = ComponentModel(rules=None)
    assert cm.sample_weight is None and cm.train_from == "2022-23" and cm.calib_days == 365.0
    assert cm.minutes_train_from == "2016-17" and cm.minutes.sample_weight is MINUTES_WEIGHTS
    assert MINUTES_WEIGHTS.season_multipliers == (1, 0.75, 0.5, 0.25) and MINUTES_WEIGHTS.half_life_days is None
    # notebook 10 decision: European features in the production minutes model, but no era flag
    from fpl_engine.features.europe import FEATURES as EU
    from fpl_engine.models.minutes import FEATURES as BASE
    assert cm.minutes.features == BASE + EU and "eu_covered" not in cm.minutes.features
