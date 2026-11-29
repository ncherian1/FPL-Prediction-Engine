"""European-competition features for the minutes model (notebook 10).

Two kinds of information, with different "known at the deadline" rules:

  club schedule   - when the club's European ties are. Fixtures are scheduled weeks ahead, so the days since the
                    previous tie and until the next one are known before the deadline, even for a tie played after it.
  player minutes  - who actually played in Europe. Only matches that kicked off BEFORE the FPL deadline count.

Features (per player-fixture row of the modelling frame):
  team_in_europe        club plays in Europe this season (1/0)
  eu_prev_days          days from the club's last European tie to this PL kickoff (capped at CAP_DAYS; CAP = none)
  eu_next_days          days from this PL kickoff to the club's next European tie (capped)
  eu_mins_prev          player's minutes in the club's most recent pre-deadline tie, if within 7 days of kickoff
  eu_started_prev       eu_mins_prev >= 60
  eu_mins_14d           player's European minutes in the 14 days before kickoff (pre-deadline ties only)
  eu_apps_l5            share of the club's last 5 pre-deadline ties the player played in (NaN if the club isn't in Europe)
  matches_14d           all competitive matches (PL + Europe) the club plays in the 14 days before kickoff

Coverage: PitchAPI's European data starts in 2021-22. In seasons with no European data at all, every feature is NaN
(unknown), not 0 ("not in Europe"), so a model trained from 2016-17 doesn't learn that nobody played in Europe then.
"""
from __future__ import annotations

import json
import pathlib

import numpy as np
import pandas as pd
import psycopg

CAP_DAYS = 14.0
FEATURES = ["team_in_europe", "eu_prev_days", "eu_next_days", "eu_mins_prev", "eu_started_prev", "eu_mins_14d",
            "eu_apps_l5", "matches_14d"]

_MATCHES_SQL = """
SELECT r.entity_id AS match_id, r.season, r.parent_id AS competition, r.payload
FROM raw.provider_records r WHERE r.source_name = 'pitchapi' AND r.entity = 'euro_match'"""
_PLAYERS_SQL = """
SELECT r.entity_id AS match_id, r.payload
FROM raw.provider_records r WHERE r.source_name = 'pitchapi' AND r.entity = 'euro_match_players'"""


def _minutes(stats: list) -> float:
    for group in stats or []:
        for s in (group.get("stats") or {}).values():
            if s.get("key") == "minutes_played":
                return float(s["stat"]["value"] or 0)
    return 0.0          # in the squad list without stats = unused substitute


def parse(matches: list[dict], players: dict[str, list]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Raw PitchAPI payloads -> (matches, appearances), still in PitchAPI ids.
    matches: [{match_id, season, competition, payload}]; players: {match_id: payload list}."""
    m = pd.DataFrame([{
        "match_id": r["match_id"], "season": r["season"], "competition": r["competition"],
        "kickoff": r["payload"].get("time_utc") or r["payload"].get("date"),
        "status": r["payload"].get("status"),
        "home_pa": r["payload"]["home_team"]["id"], "away_pa": r["payload"]["away_team"]["id"]} for r in matches])
    m["kickoff"] = pd.to_datetime(m.kickoff, utc=True)
    apps = pd.DataFrame([{"match_id": mid, "player_pa": x["player"]["id"], "team_pa": x.get("team_id"),
                          "minutes": _minutes(x.get("stats"))}
                         for mid, plist in players.items() for x in (plist or [])])
    return m.drop_duplicates("match_id", keep="last"), apps


def load(conn: psycopg.Connection, extra_dir: pathlib.Path | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """European matches and appearances mapped to FPL ids.

    Reads raw.provider_records; `extra_dir` adds locally fetched seasons (JSON from scripts/europe_experiment.py),
    which override the database for the same match."""
    matches = [{"match_id": r[0], "season": r[1], "competition": r[2], "payload": r[3]}
               for r in conn.execute(_MATCHES_SQL)]
    players = {r[0]: r[1] for r in conn.execute(_PLAYERS_SQL)}
    if extra_dir is not None:
        for path in sorted(pathlib.Path(extra_dir).glob("europe_*.json")):
            got = json.loads(path.read_text())
            season = got["season"]
            matches += [{"match_id": x["id"], "season": season, "competition": x["competition"], "payload": x}
                        for x in got["matches"]]
            players.update(got["players"])
    m, apps = parse(matches, players)

    teams = pd.DataFrame(conn.execute(
        "SELECT source_team_id, season, team_id FROM core.team_source_ids WHERE source_name = 'pitchapi'").fetchall(),
        columns=["team_pa", "season", "team_id"])
    ids = pd.DataFrame(conn.execute(
        "SELECT source_player_id, canonical_player_id FROM core.player_source_ids WHERE source_name = 'pitchapi'"
    ).fetchall(), columns=["player_pa", "player_id"]).drop_duplicates("player_pa")

    # one row per (match, PL club): a club's European fixture list
    long = pd.concat([m.rename(columns={"home_pa": "team_pa"}).drop(columns="away_pa"),
                      m.rename(columns={"away_pa": "team_pa"}).drop(columns="home_pa")])
    club_fx = long.merge(teams, on=["team_pa", "season"])[["match_id", "season", "competition", "kickoff", "status",
                                                            "team_id"]]
    apps = (apps.merge(m[["match_id", "season", "kickoff"]], on="match_id")
                .merge(teams, on=["team_pa", "season"])          # PL-club players only
                .merge(ids, on="player_pa", how="left"))
    return club_fx.reset_index(drop=True), apps


def _days(a: pd.Series, b: pd.Series) -> pd.Series:
    return (a - b).dt.total_seconds() / 86400


def _naive(t: pd.Series) -> np.ndarray:
    """UTC timestamps as plain datetime64[ns] (numpy can't do arithmetic on tz-aware object arrays)."""
    return pd.to_datetime(t, utc=True).dt.tz_convert(None).to_numpy().astype("datetime64[ns]")


def add_europe_features(frame: pd.DataFrame, club_fx: pd.DataFrame, apps: pd.DataFrame) -> pd.DataFrame:
    """Append FEATURES to the modelling frame (one row per player-fixture)."""
    f = frame.copy()
    f["_row"] = np.arange(len(f))
    ko, dl = pd.to_datetime(f.kickoff_time, utc=True), pd.to_datetime(f.deadline, utc=True)
    base = pd.DataFrame({"_row": f._row, "team_id": f.team_id.astype(int), "season": f.season, "ko": ko, "dl": dl})

    fx = club_fx.dropna(subset=["kickoff"]).assign(team_id=lambda d: d.team_id.astype(int)).sort_values("kickoff")
    in_eu = set(zip(fx.team_id, fx.season))
    out = pd.DataFrame(index=base._row)
    out["team_in_europe"] = [float((t, s) in in_eu) for t, s in zip(base.team_id, base.season)]

    b = base.sort_values("ko")
    prev = pd.merge_asof(b, fx[["team_id", "kickoff"]].rename(columns={"kickoff": "eu_ko"}), left_on="ko",
                         right_on="eu_ko", by="team_id", direction="backward", allow_exact_matches=False)
    nxt = pd.merge_asof(b, fx[["team_id", "kickoff"]].rename(columns={"kickoff": "eu_ko"}), left_on="ko",
                        right_on="eu_ko", by="team_id", direction="forward", allow_exact_matches=False)
    out.loc[prev._row, "eu_prev_days"] = _days(prev.ko, prev.eu_ko).clip(upper=CAP_DAYS).fillna(CAP_DAYS).to_numpy()
    out.loc[nxt._row, "eu_next_days"] = _days(nxt.eu_ko, nxt.ko).clip(upper=CAP_DAYS).fillna(CAP_DAYS).to_numpy()

    # congestion: club's PL fixtures (from the frame) + European ties in the 14 days before kickoff
    pl = frame[["team_id", "fixture_id", "kickoff_time"]].drop_duplicates(["team_id", "fixture_id"])
    allfx = pd.concat([pd.DataFrame({"team_id": pl.team_id.astype(int), "t": pd.to_datetime(pl.kickoff_time, utc=True)}),
                       pd.DataFrame({"team_id": fx.team_id, "t": fx.kickoff})])
    counts = []
    for team, g in base.groupby("team_id"):
        times = np.sort(_naive(allfx.loc[allfx.team_id == team, "t"]))
        k = _naive(g.ko)
        counts.append(pd.Series(np.searchsorted(times, k) - np.searchsorted(times, k - np.timedelta64(14, "D")),
                                index=g._row.to_numpy()))
    out["matches_14d"] = pd.concat(counts).reindex(out.index).astype(float)

    # player minutes: only ties that kicked off before the deadline
    a = apps.dropna(subset=["player_id"]).assign(player_id=lambda d: d.player_id.astype(int))
    pb = pd.DataFrame({"_row": f._row, "player_id": f.player_id.astype(int), "team_id": f.team_id.astype(int),
                       "ko": ko, "dl": dl})
    # the club's most recent pre-deadline tie within 7 days of kickoff, and the player's minutes in it
    last_tie = pd.merge_asof(pb.sort_values("dl"), fx[["team_id", "kickoff", "match_id"]], left_on="dl",
                             right_on="kickoff", by="team_id", direction="backward", allow_exact_matches=False)
    recent = last_tie[_days(last_tie.ko, last_tie.kickoff) <= 7]
    mins = recent.merge(a[["match_id", "player_id", "minutes"]], on=["match_id", "player_id"], how="left")
    out["eu_mins_prev"] = 0.0
    out.loc[mins._row, "eu_mins_prev"] = mins.minutes.fillna(0).to_numpy()
    out["eu_started_prev"] = (out.eu_mins_prev >= 60).astype(float)

    # European minutes in the 14 days before kickoff (pre-deadline ties), and appearances in the club's last 5 ties
    a_sorted = a.sort_values("kickoff")
    m14, apps5 = {}, {}
    fx_by_team = {t: g.sort_values("kickoff") for t, g in fx.groupby("team_id")}
    played_by_player = {p: g for p, g in a_sorted[a_sorted.minutes > 0].groupby("player_id")}
    # (itertuples renames columns that start with "_", hence "row")
    for r in pb[out.team_in_europe.to_numpy() == 1].rename(columns={"_row": "row"}).itertuples(index=False):
        g = played_by_player.get(r.player_id)
        if g is not None:
            w = g[(g.kickoff < r.dl) & (g.kickoff >= r.ko - pd.Timedelta(days=14))]
            m14[r.row] = float(w.minutes.sum())
        tf = fx_by_team.get(r.team_id)
        if tf is not None:
            last5 = tf[tf.kickoff < r.dl].tail(5)
            if len(last5) and (r.ko - last5.kickoff.iloc[-1]).days <= 120:     # same campaign, not last season's
                ids = set(last5.match_id)
                apps5[r.row] = float(g[g.match_id.isin(ids)].match_id.nunique() / len(ids)) if g is not None else 0.0
    out["eu_mins_14d"] = pd.Series(m14).reindex(out.index).fillna(0.0)
    out["eu_apps_l5"] = pd.Series(apps5).reindex(out.index)
    out.loc[~base.season.isin(set(fx.season)).to_numpy(), FEATURES] = np.nan     # no European data that season
    return pd.concat([frame.reset_index(drop=True), out[FEATURES].reset_index(drop=True)], axis=1)
