"""Build and cache the player-fixture modelling frame used by notebooks 09 and 10.

    python scripts/build_frames.py [--since 2016-17]

Writes data/frames/model_frame_<since>.parquet (data/ is git-ignored). Loading from the warehouse and building
features takes a few minutes, so experiments read this cache instead of rebuilding it every run."""
from __future__ import annotations

import argparse
import logging
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pandas as pd

from fpl_engine import db
from fpl_engine.features import load_base
from fpl_engine.models import team_strength as ts
from fpl_engine.models.dataset import build_model_frame

OUT = pathlib.Path(__file__).resolve().parents[1] / "data" / "frames"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2016-17", help="first season loaded (features use all of it as history)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with db.connect() as conn:
        base = load_base(conn, since=args.since)
        logging.info("base: %d rows (%.0fs)", len(base), time.time() - t0)
        matches = ts.load_matches(conn)
    # No add_match_scores here: team_goals / opp_goals are realised outcomes, and models that take every numeric
    # column (DirectLGBM) would learn from them. Add them only where a model trains on match events (bonus).
    frame = build_model_frame(base, matches)
    for c in frame.columns:                       # parquet needs uniform types
        if frame[c].dtype == object and c not in ("season", "position"):
            frame[c] = pd.to_numeric(frame[c], errors="ignore")
    path = OUT / f"model_frame_{args.since}.parquet"
    frame.to_parquet(path)
    matches.to_parquet(OUT / "matches.parquet")
    logging.info("wrote %s: %d rows x %d cols (%.0fs)", path, len(frame), frame.shape[1], time.time() - t0)


if __name__ == "__main__":
    main()
