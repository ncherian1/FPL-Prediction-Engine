"""Notebook 09 experiment: does weighting recent training data more improve the models?

    python scripts/recency_experiment.py components     # stage 1: each component on its own (~1 h)
    python scripts/recency_experiment.py full NAME...   # stage 2: full simulation backtest of named configs

Reads the cached frame from scripts/build_frames.py and writes results to data/backtests/ (git-ignored), which
notebooks/09_recency_weighting.ipynb loads. Every variant uses the same rolling-origin protocol as notebook 08:
evaluate 2024-25 onwards, retrain every 5 gameweeks on everything before the target gameweek.
"""
from __future__ import annotations

import argparse
import logging
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
from scipy.stats import poisson

from fpl_engine import backtest, db
from fpl_engine.features.build import rotation_relevant
from fpl_engine.models.attacking import AttackingConfig, AttackingModel
from fpl_engine.models.defensive import DC_THRESHOLD, CardsModel, DefensiveContributionModel, SavesModel
from fpl_engine.models.direct import DirectLGBM
from fpl_engine.models.minutes import MinutesModel, minutes_class
from fpl_engine.models.simulate import ComponentModel, SimBonusModel
from fpl_engine.models.weights import RecencyWeights
from fpl_engine.scoring import load_rules

FRAME = ROOT / "data" / "frames" / "model_frame_2016-17.parquet"
OUT = ROOT / "data" / "backtests"
EVAL_FROM, RETRAIN_EVERY = "2024-25", 5
log = logging.getLogger("recency")

# ---------------------------------------------------------------------------------------------------------------
# variants
# ---------------------------------------------------------------------------------------------------------------
W = RecencyWeights
MINUTES_VARIANTS = {            # name: (first training season, weights)
    "from2022_unweighted (current)": ("2022-23", None),
    "from2022_hl730": ("2022-23", W(730)),
    "from2022_hl365": ("2022-23", W(365)),
    "from2022_hl180": ("2022-23", W(180)),
    "from2016_unweighted": ("2016-17", None),
    "from2016_hl1095": ("2016-17", W(1095)),
    "from2016_hl730": ("2016-17", W(730)),
    "from2016_hl365": ("2016-17", W(365)),
    "from2016_hl180": ("2016-17", W(180)),
    "from2016_seasons1-.75-.5-.25": ("2016-17", W(None, (1, .75, .5, .25))),
    "from2016_seasons1-.5-.25-.1": ("2016-17", W(None, (1, .5, .25, .1))),
}
OTHER_VARIANTS = {              # name: (calibration window days, weights); all train from 2022-23 (xG era)
    "window365_unweighted (current)": (365.0, None),
    "window365_hl180": (365.0, W(180)),
    "window365_hl90": (365.0, W(90)),
    "all_unweighted": (None, None),
    "all_hl730": (None, W(730)),
    "all_hl365": (None, W(365)),
    "all_hl180": (None, W(180)),
}


def load_frame() -> pd.DataFrame:
    f = pd.read_parquet(FRAME)
    f["y_saves"] = pd.to_numeric(f.y_saves, errors="coerce")
    f["rotation_relevant"] = rotation_relevant(f)
    return f


def rolling(f: pd.DataFrame, fit, predict, rows, train_from: str) -> pd.DataFrame:
    """Rolling-origin loop shared by every component: fit(train) -> model; predict(model, test) -> DataFrame."""
    keys = sorted(f.loc[f.season >= EVAL_FROM, "gw_key"].unique())
    out, model = [], None
    for i, g in enumerate(keys):
        if i % RETRAIN_EVERY == 0:
            model = fit(f[(f.season >= train_from) & (f.gw_key < g)])
        test = f[(f.gw_key == g) & rows(f)]
        if len(test):
            out.append(pd.concat([test[["player_id", "fixture_id", "gw_key", "season", "position",
                                        "rotation_relevant"]], predict(model, test)], axis=1))
    return pd.concat(out)


# ---------------------------------------------------------------------------------------------------------------
# stage 1: components
# ---------------------------------------------------------------------------------------------------------------
def run_minutes(f):
    played_known = lambda d: d.y_minutes.notna()
    res = []
    for name, (frm, w) in MINUTES_VARIANTS.items():
        t0 = time.time()

        def fit(train, w=w):
            m = MinutesModel(sample_weight=w)
            m.fit(train)
            return m

        p = rolling(f, fit, lambda m, d: m.predict(d).assign(y_minutes=d.y_minutes), played_known, frm)
        res.append(p.assign(variant=name))
        log.info("minutes %-32s %.0fs", name, time.time() - t0)
    return pd.concat(res)


def run_others(f):
    """Attacking, defensive contributions, saves, cards and bonus, each evaluated at the ACTUAL minutes / events,
    so the comparison isolates each component from the minutes model."""
    played = lambda d: (d.y_minutes > 0) & d.team_lam_for.notna()
    res = []
    for name, (days, w) in OTHER_VARIANTS.items():
        t0 = time.time()

        def fit(train, days=days, w=w):
            return {"att": (lambda m: (m.fit(train), m)[1])(AttackingModel(AttackingConfig(calib_days=days), w)),
                    "dc": DefensiveContributionModel(calib_days=days, sample_weight=w).fit(train),
                    "sv": SavesModel(calib_days=days, sample_weight=w).fit(train),
                    "cards": CardsModel(calib_days=days, sample_weight=w).fit(train),
                    "bonus": SimBonusModel(sample_weight=w).fit(train)}

        def predict(m, d):
            a = m["att"].predict(d)
            dc = m["dc"].predict(d)
            sv = m["sv"].predict(d)
            cards = m["cards"].predict(d)
            # bonus at the actual events (same encoding the simulation uses)
            thr = d.position.map(DC_THRESHOLD).astype(float).fillna(np.inf)
            grid = m["bonus"].grid_expectations(d)
            gi = SimBonusModel.grid_index(np.where(d.y_minutes >= 60, 2, 1), d.y_goals.fillna(0).astype(int).to_numpy(),
                                          d.y_assists.fillna(0).astype(int).to_numpy(),
                                          d.y_cs.fillna(0).clip(upper=1).astype(int).to_numpy(),
                                          (d.y_dc >= thr).astype(int).to_numpy(),
                                          np.where(d.position == "GKP", np.floor(d.y_saves.fillna(0) / 3), 0)
                                          .clip(max=3).astype(int))
            bonus = np.take_along_axis(grid, gi.reshape(-1, 1), axis=1).ravel()
            return pd.DataFrame({
                "lam_goals": a.lam_goals, "lam_assists": a.lam_assists, "y_goals": d.y_goals, "y_assists": d.y_assists,
                "p_dc": dc.p_dc, "y_dc_hit": (d.y_dc >= thr).astype(float).where(d.y_dc.notna()),
                "x_save_pts": sv.x_save_pts, "y_save_pts": np.floor(d.y_saves / 3),
                "p_yellow": cards.p_yellow, "y_yellow": d.y_yellow, "x_bonus": bonus, "y_bonus": d.y_bonus},
                index=d.index)

        p = rolling(f, fit, predict, played, "2022-23")
        res.append(p.assign(variant=name))
        log.info("others %-32s %.0fs", name, time.time() - t0)
    return pd.concat(res)


def minutes_metrics(p: pd.DataFrame) -> pd.DataFrame:
    y = minutes_class(p.y_minutes).to_numpy()
    probs = p[["p0", "p_1_59", "p_60"]].to_numpy().clip(1e-9, 1)
    p = p.assign(ll=-np.log(probs[np.arange(len(p)), y]), b_plays=(p.p_plays - (y > 0)) ** 2,
                 b_60=(p.p_60 - (y == 2)) ** 2, ae_mins=(p.xmins - p.y_minutes).abs())
    return p.groupby(["variant"])[["ll", "b_plays", "b_60", "ae_mins"]].mean()


def other_metrics(p: pd.DataFrame) -> pd.DataFrame:
    g = p.y_goals.astype(int); a = p.y_assists.astype(int)
    p = p.assign(goal_ll=poisson.logpmf(g, p.lam_goals.clip(lower=1e-6)),
                 assist_ll=poisson.logpmf(a, p.lam_assists.clip(lower=1e-6)),
                 dc_brier=(p.p_dc - p.y_dc_hit) ** 2, save_ae=(p.x_save_pts - p.y_save_pts).abs(),
                 card_brier=(p.p_yellow - p.y_yellow.clip(upper=1)) ** 2, bonus_ae=(p.x_bonus - p.y_bonus).abs())
    dc_rows = p.position.isin(["DEF", "MID", "FWD"])
    out = p.groupby("variant")[["goal_ll", "assist_ll", "card_brier", "bonus_ae"]].mean()
    out["dc_brier"] = p[dc_rows].groupby("variant").dc_brier.mean()
    out["save_ae"] = p[p.position == "GKP"].groupby("variant").save_ae.mean()
    return out


# ---------------------------------------------------------------------------------------------------------------
# stage 2: full simulation backtest
# ---------------------------------------------------------------------------------------------------------------
def full_configs(rules) -> dict:
    """Named full-model configurations. 'current' reproduces the notebook 08 production model (minutes trained from
    2022-23, unweighted); 'production' is today's default after the notebook 09 decision (minutes from 2016-17 with
    season weights), i.e. the same model as 'minutes_from2016_seasons'."""
    old_minutes = dict(minutes_model=MinutesModel(), minutes_train_from="2022-23")

    def comp(name, **kw):
        return ComponentModel(rules, n_sims=10_000, name=name, **kw)
    return {
        "current": lambda: comp("component_sim", **old_minutes),
        "production": lambda: comp("component_production"),
        # best minutes settings from stage 1: more history, gently decayed
        "minutes_from2016_seasons": lambda: comp(
            "component_minutes2016_seasons",
            minutes_model=MinutesModel(sample_weight=SEASONS), minutes_train_from="2016-17"),
        "minutes_from2016_hl730": lambda: comp(
            "component_minutes2016_hl730",
            minutes_model=MinutesModel(sample_weight=W(730)), minutes_train_from="2016-17"),
        # best of both stage-1 screens: minutes as above + 180-day half-life inside the 365-day calibration window
        "best_combo": lambda: comp(
            "component_best_combo", sample_weight=W(180),
            minutes_model=MinutesModel(sample_weight=SEASONS), minutes_train_from="2016-17"),
        # the strong-recency hypothesis: every component weighted, no fixed window, xG era only
        "all_hl365": lambda: comp("component_all_hl365", sample_weight=W(365), calib_days=None,
                                  minutes_train_from="2022-23"),
        "all_hl180": lambda: comp("component_all_hl180", sample_weight=W(180), calib_days=None,
                                  minutes_train_from="2022-23"),
        "direct": lambda: DirectLGBM(),
        "direct_hl365": lambda: DirectLGBM(sample_weight=W(365), name="direct_lgbm_hl365"),
        "direct_from2016_seasons": lambda: DirectLGBM(sample_weight=SEASONS, train_from="2016-17",
                                                      name="direct_lgbm_from2016_seasons"),
    }


SEASONS = RecencyWeights(None, (1, .75, .5, .25))


def run_full(f, names):
    with db.connect() as conn:
        rules = load_rules(conn, "2026-27")
    cfgs = full_configs(rules)
    cfg = backtest.BacktestConfig(first_train_season="2016-17")   # each model filters its own training seasons
    for name in names:
        t0 = time.time()
        preds = backtest.run(f, [cfgs[name]()], cfg)
        preds.to_parquet(OUT / f"recency_full_{name}.parquet")
        log.info("full %-28s %.0f min", name, (time.time() - t0) / 60)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["components", "minutes", "others", "full"])
    ap.add_argument("names", nargs="*")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    OUT.mkdir(parents=True, exist_ok=True)
    f = load_frame()
    if args.stage in ("components", "minutes"):
        p = run_minutes(f)
        p.to_parquet(OUT / "recency_minutes.parquet")
        print(minutes_metrics(p[p.rotation_relevant]).round(4).to_string())
    if args.stage in ("components", "others"):
        p = run_others(f)
        p.to_parquet(OUT / "recency_others.parquet")
        print(other_metrics(p).round(4).to_string())
    if args.stage == "full":
        run_full(f, args.names or list(full_configs(None)))


if __name__ == "__main__":
    main()
