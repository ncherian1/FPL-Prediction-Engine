"""Notebook 10 experiment: do midweek European minutes improve the minutes model?

    python scripts/europe_experiment.py fetch      # top up the current season from PitchAPI into data/europe/
    python scripts/europe_experiment.py features   # frame + European features -> data/frames/
    python scripts/europe_experiment.py minutes    # minutes model with / without European features
    python scripts/europe_experiment.py full NAME  # full simulation backtest with European minutes features

Both arms use the production training setup from notebook 09 (minutes model from 2016-17, season weights
1 / .75 / .5 / .25). PitchAPI's European data starts in 2021-22; earlier seasons have the features as NaN (unknown).



Test-database rule (notebook 10 decision): European data the warehouse doesn't hold yet is fetched straight from
PitchAPI into local JSON (data/europe/, git-ignored); nothing is written to the production database. The warehouse
is only read (European matches already loaded there, team and player id mappings).
"""
from __future__ import annotations

import argparse
import json
import logging
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx
import numpy as np
import pandas as pd

from fpl_engine import backtest, db
from fpl_engine.config import get_settings
from fpl_engine.features import europe
from fpl_engine.features.build import rotation_relevant
from fpl_engine.models import minutes as mm
from fpl_engine.models.simulate import ComponentModel
from fpl_engine.models.weights import MINUTES_TRAIN_FROM, MINUTES_WEIGHTS
from fpl_engine.scoring import load_rules
from fpl_engine.sources import pitchapi_europe
from fpl_engine.sources.pitchapi import BASE_URL

EXTRA = ROOT / "data" / "europe"
FRAMES = ROOT / "data" / "frames"
OUT = ROOT / "data" / "backtests"
log = logging.getLogger("europe")


def cmd_fetch(seasons):
    """Current season (finished + scheduled ties) straight from PitchAPI; no database writes."""
    EXTRA.mkdir(parents=True, exist_ok=True)
    key = get_settings().pitchapi_key
    with httpx.Client(base_url=BASE_URL, headers={"X-API-KEY": key}, timeout=60) as client:
        def get(path, params):
            time.sleep(0.25)
            r = client.get(path, params=params)
            r.raise_for_status()
            return r.json()

        with db.connect() as conn:
            for season in seasons:
                have = {r[0] for r in conn.execute(
                    "SELECT entity_id FROM raw.provider_records WHERE source_name = 'pitchapi' "
                    "AND entity = 'euro_match_players'")}
                got = pitchapi_europe.fetch_season(get, season, pitchapi_europe.premier_league_teams(conn, season),
                                                   have)
                (EXTRA / f"europe_{season}.json").write_text(json.dumps({"season": season, **got}))
                status = pd.Series([m.get("status") for m in got["matches"]]).value_counts().to_dict()
                print(season, "matches by status:", status, "| new player payloads:", len(got["players"]))


def cmd_features():
    frame = pd.read_parquet(FRAMES / "model_frame_2016-17.parquet")
    with db.connect() as conn:       # since the notebook 10 decision the warehouse holds every season (2021-22 on);
        club_fx, apps = europe.load(conn, EXTRA)   # local JSON in data/europe/ only adds anything not yet synced
    t0 = time.time()
    f = europe.add_europe_features(frame, club_fx, apps)
    f.to_parquet(FRAMES / "model_frame_2016-17_europe.parquet")
    club_fx.to_parquet(FRAMES / "europe_club_fixtures.parquet")
    apps.to_parquet(FRAMES / "europe_appearances.parquet")
    log.info("europe features built in %.0fs", time.time() - t0)
    print(f.loc[f.team_in_europe == 1, europe.FEATURES].describe().round(2).to_string())


def load_frame():
    f = pd.read_parquet(FRAMES / "model_frame_2016-17_europe.parquet")
    f["y_saves"] = pd.to_numeric(f.y_saves, errors="coerce")
    f["rotation_relevant"] = rotation_relevant(f)
    # 1 from 2021-22 (European data exists), 0 before. The European features are NaN before 2021-22, so they also
    # tell the model which era a row is from; this flag alone is the control that isolates that era effect.
    f["eu_covered"] = f.team_in_europe.notna().astype(float)
    return f


SCHEDULE = ["team_in_europe", "eu_prev_days", "eu_next_days", "matches_14d"]     # club calendar, known in advance
PLAYER = ["eu_mins_prev", "eu_started_prev", "eu_mins_14d", "eu_apps_l5"]         # who actually played midweek
MINUTES_VARIANTS = {
    "production": mm.FEATURES,
    "control_era": mm.FEATURES + ["eu_covered"],
    "europe_schedule": mm.FEATURES + SCHEDULE,
    "europe_player": mm.FEATURES + PLAYER,
    "europe_all": mm.FEATURES + europe.FEATURES,
}
EVAL_FROM, RETRAIN_EVERY = "2024-25", 5


def cmd_minutes():
    """Minutes model only, same rolling protocol as notebook 09 (evaluate 2024-25 onwards, retrain every 5 GWs)."""
    f = load_frame()
    keys = sorted(f.loc[f.season >= EVAL_FROM, "gw_key"].unique())
    keep = ["player_id", "fixture_id", "gw_key", "season", "team_id", "position", "rotation_relevant", "y_minutes"]
    res = []
    for name, feats in MINUTES_VARIANTS.items():
        t0, model, out = time.time(), None, []
        for i, g in enumerate(keys):
            if i % RETRAIN_EVERY == 0:
                model = mm.MinutesModel(features=feats, sample_weight=MINUTES_WEIGHTS)
                model.fit(f[(f.season >= MINUTES_TRAIN_FROM) & (f.gw_key < g)])
            test = f[(f.gw_key == g) & f.y_minutes.notna()]
            out.append(pd.concat([test[keep + europe.FEATURES], model.predict(test)], axis=1))
        res.append(pd.concat(out).assign(variant=name))
        log.info("minutes %-18s %.0fs", name, time.time() - t0)
    p = pd.concat(res, ignore_index=True)
    p.to_parquet(OUT / "europe_minutes.parquet")
    y = mm.minutes_class(p.y_minutes).to_numpy()
    probs = p[["p0", "p_1_59", "p_60"]].to_numpy().clip(1e-9, 1)
    p["ll"] = -np.log(probs[np.arange(len(p)), y])
    rr = p[p.rotation_relevant]
    print(pd.DataFrame({"rotation-relevant": rr.groupby("variant").ll.mean(),
                        "... at clubs in Europe": rr[rr.team_in_europe == 1].groupby("variant").ll.mean()})
          .round(4).to_string())


def full_configs(rules) -> dict:
    def comp(name, feats):
        return ComponentModel(rules, n_sims=10_000, name=name,
                              minutes_model=mm.MinutesModel(features=feats, sample_weight=MINUTES_WEIGHTS))
    cfgs = {name: (lambda name=name, feats=feats: comp(f"component_{name}", feats))
            for name, feats in MINUTES_VARIANTS.items() if name not in ("production",)}
    # the production default after the notebook 10 decision (should reproduce europe_all exactly)
    cfgs["production_v2"] = lambda: ComponentModel(rules, n_sims=10_000, name="component_production_v2")
    return cfgs


def cmd_full(names):
    f = load_frame()
    with db.connect() as conn:
        rules = load_rules(conn, "2026-27")
    cfgs = full_configs(rules)
    cfg = backtest.BacktestConfig(first_train_season="2016-17")     # each model filters its own training seasons
    for name in names:
        t0 = time.time()
        backtest.run(f, [cfgs[name]()], cfg).to_parquet(OUT / f"europe_full_{name}.parquet")
        log.info("full %-18s %.0f min", name, (time.time() - t0) / 60)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["fetch", "features", "minutes", "full"])
    ap.add_argument("args", nargs="*")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if a.stage == "fetch":
        cmd_fetch(a.args or ["2026-27"])
    elif a.stage == "features":
        cmd_features()
    elif a.stage == "minutes":
        cmd_minutes()
    elif a.stage == "full":
        cmd_full(a.args or ["europe_all"])


if __name__ == "__main__":
    main()
