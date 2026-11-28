"""Notebook 10 experiment: do midweek European minutes improve the minutes model?

    python scripts/europe_experiment.py fetch      # top up the current season from PitchAPI into data/europe/
    python scripts/europe_experiment.py features   # frame + European features -> data/frames/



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
import pandas as pd

from fpl_engine import db
from fpl_engine.config import get_settings
from fpl_engine.features import europe
from fpl_engine.features.build import rotation_relevant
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
    with db.connect() as conn:
        club_fx, apps = europe.load(conn, EXTRA)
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
    return f


# The `minutes` and `full` stages are added once notebook 09 is decided, so both arms of the comparison use the
# chosen training setup (training window and recency weights).


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["fetch", "features"])
    ap.add_argument("args", nargs="*")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if a.stage == "fetch":
        cmd_fetch(a.args or ["2026-27"])
    elif a.stage == "features":
        cmd_features()


if __name__ == "__main__":
    main()
