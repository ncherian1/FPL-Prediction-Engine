"""Recency weighting of training rows (notebook 09).

Each training row gets a weight

    w = 0.5 ** (age_days / half_life_days)  ×  season_multiplier[seasons_back]

where age is measured from the newest row in the training data (the training cutoff), and seasons_back is 0 for the
cutoff's season, 1 for the season before, and so on (seasons further back reuse the last multiplier). Weights are
normalised to mean 1, so they change the *balance* between recent and older rows, not the effective sample size
that hyper-parameters such as `min_child_samples` were tuned for.

A RecencyWeights instance is a callable `weights(train) -> np.ndarray`, the `sample_weight` hook every model takes.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class RecencyWeights:
    half_life_days: float | None = None              # None = no time decay
    season_multipliers: tuple[float, ...] | None = None   # (this season, last season, older...) e.g. (1, 0.75, 0.5)

    @property
    def name(self) -> str:
        parts = []
        if self.half_life_days:
            parts.append(f"hl{int(self.half_life_days)}d")
        if self.season_multipliers:
            parts.append("seasons" + "-".join(f"{m:g}" for m in self.season_multipliers))
        return "_".join(parts) or "unweighted"

    def __call__(self, train: pd.DataFrame) -> np.ndarray:
        w = np.ones(len(train))
        if self.half_life_days:
            t = pd.to_datetime(train.kickoff_time, utc=True)
            age = (t.max() - t).dt.total_seconds().to_numpy() / 86400
            w *= 0.5 ** (age / self.half_life_days)
        if self.season_multipliers:
            start = train.season.str[:4].astype(int).to_numpy()
            back = np.clip(start.max() - start, 0, len(self.season_multipliers) - 1)
            w *= np.asarray(self.season_multipliers, float)[back]
        return w / w.mean() if len(w) else w


# Production minutes-model setup (notebook 09 decision): train from 2016-17, each older season counting less.
# Gentle decay on more history beat both today's 2022-23-only training and strong recency on minutes log loss.
MINUTES_TRAIN_FROM = "2016-17"
MINUTES_WEIGHTS = RecencyWeights(season_multipliers=(1, 0.75, 0.5, 0.25))


def effective_rows(w: np.ndarray) -> float:
    """Kish effective sample size: how many equally-weighted rows the weighted sample is worth."""
    return float(w.sum() ** 2 / (w ** 2).sum()) if len(w) else 0.0


def weights_for(sample_weight, t: pd.DataFrame) -> np.ndarray | None:
    """Evaluate an optional sample_weight hook on the rows a model actually trains on."""
    return None if sample_weight is None else np.asarray(sample_weight(t), float)
