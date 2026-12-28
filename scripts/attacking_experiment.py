"""Notebook 11 experiment: is the attacking model too harsh on consistently attacking players (e.g. attacking
full-backs), and do FPL assists above xA persist?

    python scripts/attacking_experiment.py attacking      # goals / assists component screen (~5 min)
    python scripts/attacking_experiment.py persistence    # year-to-year persistence of goals-xG and assists-xA
    python scripts/attacking_experiment.py full NAME...   # full simulation backtest of named configs (~10 min each)

Reads the cached frame (scripts/build_frames.py, then `europe_experiment.py features`) and writes results to
data/backtests/ (git-ignored), which notebooks/11_attacking_shares.ipynb loads. Same rolling-origin protocol as
notebooks 08-10: evaluate 2024-25 onwards, retrain every 5 gameweeks on everything before the target gameweek.

Set-piece takers come from the public Vaastav archive (players_raw.csv: FPL's corner / free-kick / penalty order at
the end of each season) and, for the current season, the live FPL bootstrap. Nothing is written to the database.
"""
from __future__ import annotations

import argparse
import io
import logging
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx
import numpy as np
import pandas as pd
from scipy.stats import poisson

from fpl_engine import backtest, db
from fpl_engine.features.build import rotation_relevant
from fpl_engine.models.attacking import AttackingConfig, AttackingModel
from fpl_engine.models.simulate import ComponentModel
from fpl_engine.scoring import load_rules

FRAME = ROOT / "data" / "frames" / "model_frame_2016-17_europe.parquet"
OUT = ROOT / "data" / "backtests"
VAASTAV = ROOT / "data" / "vaastav"
VAASTAV_URL = "https://raw.githubusercontent.com/vaastav/Fantasy-Premier-League/master/data"
EVAL_FROM, RETRAIN_EVERY = "2024-25", 5
ATT_DEF_SHARE = 0.15        # DEF whose longer-run (ewm20) xG+xA share of team xG is >= this = "attacking defender"
log = logging.getLogger("attacking")

# name: extra AttackingConfig options. "current" is the notebook 06 production model.
VARIANTS: dict[str, dict] = {
    "current": {},
    "window_ewm10": {"window": "ewm10"},
    "window_ewm20": {"window": "ewm20"},
    "window_l10": {"window": "l10"},
    "k5": {"k_share": 5.0},
    "k20": {"k_share": 20.0},
    "player_prior": {"prior": "player"},
    "player_prior_k5": {"prior": "player", "k_share": 5.0},
    "player_prior_k20": {"prior": "player", "k_share": 20.0},
    "assist_skill": {"assist_skill": True},
    "assist_skill_k10": {"assist_skill": True, "k_assist_skill": 10.0},
    "player_prior+assist_skill": {"prior": "player", "assist_skill": True},
    "ewm10+assist_skill_k10": {"window": "ewm10", "assist_skill": True, "k_assist_skill": 10.0},
    "ewm20+assist_skill_k10": {"window": "ewm20", "assist_skill": True, "k_assist_skill": 10.0},
    # after the full backtest: the longer window helped defenders but hurt midfield ranking -> defenders only
    "def_ewm20": {"window_by_position": {"DEF": "ewm20"}},
    "def_ewm20+assist_skill_k10": {"window_by_position": {"DEF": "ewm20"}, "assist_skill": True, "k_assist_skill": 10.0},
}
# production now defaults to {"DEF": "ewm20"} (adopted from this notebook); pin every variant to the notebook 06
# baseline unless it sets its own override, so the results stay reproducible
VARIANTS = {k: {"window_by_position": {}, **v} for k, v in VARIANTS.items()}
VARIANTS["production"] = {}     # whatever AttackingConfig defaults to now: the confirmation backtest


def load_frame() -> pd.DataFrame:
    f = pd.read_parquet(FRAME)
    f["y_saves"] = pd.to_numeric(f.y_saves, errors="coerce")
    f["rotation_relevant"] = rotation_relevant(f)
    on = f.team_xg_on_sum_ewm20.fillna(0)
    f["xgi_share_ewm20"] = ((f.xg_sum_ewm20.fillna(0) + f.xa_sum_ewm20.fillna(0)) / on).where(on >= 5)
    f["attacking_defender"] = (f.position == "DEF") & (f.xgi_share_ewm20 >= ATT_DEF_SHARE)
    return f


# ---------------------------------------------------------------------------------------------------------------
# stage 1: goals / assists at the actual minutes
# ---------------------------------------------------------------------------------------------------------------
def run_attacking(f: pd.DataFrame) -> pd.DataFrame:
    keys = sorted(f.loc[f.season >= EVAL_FROM, "gw_key"].unique())
    played = (f.y_minutes > 0) & f.team_lam_for.notna()
    keep = ["player_id", "fixture_id", "gw_key", "season", "position", "rotation_relevant", "attacking_defender",
            "xgi_share_ewm20", "y_goals", "y_assists", "y_minutes"]
    res = []
    for name, opts in VARIANTS.items():
        t0, model, out = time.time(), None, []
        for i, g in enumerate(keys):
            if i % RETRAIN_EVERY == 0:
                model = AttackingModel(AttackingConfig(**opts))
                model.fit(f[(f.season >= "2022-23") & (f.gw_key < g)])
            test = f[(f.gw_key == g) & played]
            if len(test):
                out.append(pd.concat([test[keep], model.predict(test)[["lam_goals", "lam_assists"]]], axis=1))
        res.append(pd.concat(out).assign(variant=name))
        log.info("attacking %-28s %.0fs", name, time.time() - t0)
    p = pd.concat(res, ignore_index=True)
    p["goal_ll"] = poisson.logpmf(p.y_goals.astype(int), p.lam_goals.clip(lower=1e-6))
    p["assist_ll"] = poisson.logpmf(p.y_assists.astype(int), p.lam_assists.clip(lower=1e-6))
    return p


def paired(p: pd.DataFrame, metric: str, rows=None, base: str = "current") -> pd.DataFrame:
    """Per-gameweek mean of `metric` per variant, differenced against `base`: mean, SE, z, share of GWs better."""
    d = p if rows is None else p[rows]
    gw = d.groupby(["variant", "gw_key"])[metric].mean().unstack(0)
    diff = gw.sub(gw[base], axis=0)
    n = diff.notna().sum()
    return pd.DataFrame({metric: d.groupby("variant")[metric].mean(), "diff": diff.mean(),
                         "se": diff.std() / np.sqrt(n), "z": diff.mean() / (diff.std() / np.sqrt(n)),
                         "gws_better": (diff > 0).mean()}).sort_values("diff", ascending=False)


# ---------------------------------------------------------------------------------------------------------------
# stage 2: persistence of finishing / assist over-performance
# ---------------------------------------------------------------------------------------------------------------
def _vaastav_players(season: str) -> pd.DataFrame:
    VAASTAV.mkdir(parents=True, exist_ok=True)
    path = VAASTAV / f"players_raw_{season}.csv"
    if not path.exists():
        r = httpx.get(f"{VAASTAV_URL}/{season}/players_raw.csv", timeout=60, follow_redirects=True)
        r.raise_for_status()
        path.write_bytes(r.content)
    return pd.read_csv(path)


def set_piece_takers(seasons: list[str]) -> pd.DataFrame:
    """(season, player_id, corners, direct_fk, penalties) = FPL's taker order (1 = first choice; NaN = not listed)."""
    cols = {"corners_and_indirect_freekicks_order": "corners", "direct_freekicks_order": "direct_fk",
            "penalties_order": "penalties"}
    frames = []
    with db.connect() as conn:
        ids = pd.DataFrame(conn.execute("SELECT season, fpl_element_id, player_id FROM core.player_seasons").fetchall(),
                           columns=["season", "id", "player_id"])
        for s in seasons:
            try:
                raw = _vaastav_players(s)
            except httpx.HTTPError as exc:
                log.warning("no players_raw for %s (%s)", s, exc)
                continue
            have = [c for c in cols if c in raw]
            frames.append(raw[["id"] + have].rename(columns=cols).assign(season=s))
    sp = pd.concat(frames, ignore_index=True).merge(ids, on=["season", "id"], how="inner")
    for c in cols.values():
        if c not in sp:
            sp[c] = np.nan
    return sp[["season", "player_id", "corners", "direct_fk", "penalties"]]


def run_persistence(f: pd.DataFrame) -> pd.DataFrame:
    seasons = ["2022-23", "2023-24", "2024-25", "2025-26", "2026-27"]
    d = f[f.season.isin(seasons) & (f.y_minutes > 0)]
    ps = d.groupby(["player_id", "season"]).agg(position=("position", "last"), mins=("y_minutes", "sum"),
                                                 goals=("y_goals", "sum"), xg=("y_xg_raw", "sum"),
                                                 assists=("y_assists", "sum"), xa=("y_xa_raw", "sum")).reset_index()
    ps = ps[ps.mins >= 900]
    ps["g_over90"] = (ps.goals - ps.xg) / ps.mins * 90
    ps["a_over90"] = (ps.assists - ps.xa) / ps.mins * 90
    ps["xa90"] = ps.xa / ps.mins * 90
    sp = set_piece_takers(seasons)
    ps = ps.merge(sp, on=["season", "player_id"], how="left")
    ps["set_piece_taker"] = (ps.corners.le(2) | ps.direct_fk.le(2)).fillna(False)
    nxt = ps.assign(season=ps.season.map(dict(zip(seasons[:-1], seasons[1:]))))
    pairs = ps.merge(nxt[["player_id", "season", "g_over90", "a_over90", "set_piece_taker"]], on=["player_id", "season"],
                     suffixes=("_next", ""))
    return pairs        # one row per consecutive player-season pair; *_next = the following season


def persistence_table(pairs: pd.DataFrame) -> pd.DataFrame:
    def corr(d, a, b):
        return pd.Series({"pairs": len(d), "corr": d[a].corr(d[b])})
    groups = {"all": pairs, "DEF": pairs[pairs.position == "DEF"], "MID": pairs[pairs.position == "MID"],
              "FWD": pairs[pairs.position == "FWD"], "set-piece takers": pairs[pairs.set_piece_taker],
              "set-piece takers, both seasons": pairs[pairs.set_piece_taker & pairs.set_piece_taker_next],
              "not set-piece takers": pairs[~pairs.set_piece_taker]}
    rows = {}
    for name, d in groups.items():
        g, a = corr(d, "g_over90", "g_over90_next"), corr(d, "a_over90", "a_over90_next")
        rows[name] = {"pairs": int(g.pairs), "goals - xG": g["corr"], "assists - xA": a["corr"]}
    return pd.DataFrame(rows).T


# ---------------------------------------------------------------------------------------------------------------
# stage 3: full simulation backtest
# ---------------------------------------------------------------------------------------------------------------
def full_configs(rules) -> dict:
    def comp(name, **opts):
        return ComponentModel(rules, n_sims=10_000, name=f"component_{name}", attacking=opts or None)
    return {name: (lambda name=name, opts=opts: comp(name, **opts)) for name, opts in VARIANTS.items()}


def run_full(f: pd.DataFrame, names: list[str]):
    with db.connect() as conn:
        rules = load_rules(conn, "2026-27")
    cfgs = full_configs(rules)
    cfg = backtest.BacktestConfig(first_train_season="2016-17")    # each model filters its own training seasons
    for name in names:
        t0 = time.time()
        backtest.run(f, [cfgs[name]()], cfg).to_parquet(OUT / f"attacking_full_{name}.parquet")
        log.info("full %-28s %.0f min", name, (time.time() - t0) / 60)


# ---------------------------------------------------------------------------------------------------------------
# stage 4: the motivating example, re-predicted live (no database writes)
# ---------------------------------------------------------------------------------------------------------------
def run_example(names: list[str]):
    """Each variant is saved as soon as it finishes; a dropped pooler connection (idle during feature building)
    is retried."""
    import psycopg
    from fpl_engine.live import predict_gameweek
    path = OUT / "attacking_example_gw.parquet"
    done = pd.read_parquet(path) if path.exists() else pd.DataFrame(columns=["variant"])
    for name in names:
        if name in set(done.variant):
            continue
        for attempt in range(3):
            t0 = time.time()
            try:
                with db.connect() as conn:
                    pred = predict_gameweek(conn, n_sims=10_000, write=False, attacking=VARIANTS[name] or None)
                break
            except psycopg.OperationalError as exc:
                log.warning("example %s attempt %d: %s", name, attempt + 1, exc)
        else:
            raise RuntimeError(f"example {name} failed 3 times")
        done = pd.concat([done, pred.assign(variant=name)], ignore_index=True)
        done.to_parquet(path)
        log.info("example %-28s %.0fs", name, time.time() - t0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["attacking", "persistence", "full", "example"])
    ap.add_argument("names", nargs="*")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    OUT.mkdir(parents=True, exist_ok=True)
    f = load_frame()
    if args.stage == "attacking":
        p = run_attacking(f)
        p.to_parquet(OUT / "attacking_components.parquet")
        for label, rows in [("all", None), ("attacking defenders", p.attacking_defender)]:
            print(f"\n== {label} ==")
            for m in ("goal_ll", "assist_ll"):
                print(paired(p, m, rows).round(5).to_string())
    elif args.stage == "persistence":
        pairs = run_persistence(f)
        pairs.to_parquet(OUT / "attacking_persistence.parquet")
        print(persistence_table(pairs).round(3).to_string())
    elif args.stage == "example":
        run_example(args.names or ["current"])
    else:
        run_full(f, args.names or ["current"])


if __name__ == "__main__":
    main()
