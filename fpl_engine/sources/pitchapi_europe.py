"""European club competitions from PitchAPI (notebook 10): Champions League, Europa League, Conference League.

Only matches involving a Premier League club are kept. For each we store
  - the match (finished AND scheduled: an upcoming midweek tie is known before the PL deadline), and
  - per-player stats for finished matches (minutes played is what the minutes model needs).

Records use the same layout as the Premier League PitchAPI data, in raw.provider_records:
entity 'euro_match' / 'euro_match_players', parent_id = competition code (UCL / UEL / UECL).

PitchAPI has no FA Cup or EFL Cup, so domestic cups aren't covered (notebook 10 decision: Europe first).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Callable, Iterator

import psycopg

from .. import db
from .pitchapi import FINISHED, _data, _items, fetcher, to_provider_season

log = logging.getLogger(__name__)
SOURCE = "pitchapi"
COMPETITIONS = {"UCL": "Champions League", "UEL": "Europa League", "UECL": "Conference League"}

Get = Callable[[str, dict | None], Any]      # (path, params) -> parsed JSON


def find_competitions(get: Get) -> dict[str, str]:
    """Competition code -> PitchAPI league id."""
    leagues = _items(_data(get("/leagues", None)), "leagues")
    by_name = {lg["name"]: lg["id"] for lg in leagues if str(lg.get("country_code", "")).startswith("INT")}
    missing = [n for n in COMPETITIONS.values() if n not in by_name]
    if missing:
        raise RuntimeError(f"PitchAPI competitions not found: {missing}")
    return {code: by_name[name] for code, name in COMPETITIONS.items()}


def iter_matches(get: Get, league_id: str, season: str) -> Iterator[dict]:
    params: dict[str, Any] = {"season": to_provider_season(season), "status": "all"}
    while True:
        data = _data(get(f"/leagues/{league_id}/matches", params))
        yield from _items(data, "matches")
        cursor = data.get("next_cursor") if isinstance(data, dict) else None
        if not cursor:
            return
        params = {**params, "cursor": cursor}


def premier_league_teams(conn: psycopg.Connection, season: str) -> set[str]:
    """PitchAPI team ids of the season's Premier League clubs (mapped in core.team_source_ids)."""
    return {r[0] for r in conn.execute(
        "SELECT source_team_id FROM core.team_source_ids WHERE source_name = %s AND season = %s", (SOURCE, season))}


def fetch_season(get: Get, season: str, pl_teams: set[str], have_players: set[str] = frozenset()) -> dict:
    """All European matches of PL clubs in a season, plus player stats for finished ones not already held."""
    comps = find_competitions(get)
    matches, players = [], {}
    for code, league_id in comps.items():
        for m in iter_matches(get, league_id, season):
            if {m.get("home_team", {}).get("id"), m.get("away_team", {}).get("id")} & pl_teams:
                matches.append({"competition": code, **m})
    for m in matches:
        if str(m.get("status", "")).lower() in FINISHED and m["id"] not in have_players:
            players[m["id"]] = _data(get(f"/matches/{m['id']}/players", None))
    log.info("europe %s: %d PL-club matches, %d player payloads fetched", season, len(matches), len(players))
    return {"matches": matches, "players": players}


def sync_season(conn: psycopg.Connection, season: str) -> int:
    """Production sync into raw.provider_records (every request logged by the project's Fetcher)."""
    with db.track_run(conn, f"pitchapi-europe:{season}") as run, fetcher(conn) as f:
        get: Get = lambda path, params: f.get(path, params=params).json()
        have = {r[0] for r in conn.execute(
            "SELECT entity_id FROM raw.provider_records WHERE source_name = %s AND entity = 'euro_match_players'",
            (SOURCE,))}
        got = fetch_season(get, season, premier_league_teams(conn, season), have)
        now = datetime.now(timezone.utc)
        rows = [{"source_name": SOURCE, "entity": "euro_match", "entity_id": m["id"], "season": season,
                 "parent_id": m["competition"], "payload": m, "observed_at": now, "snapshot_id": None}
                for m in got["matches"]]
        comp = {m["id"]: m["competition"] for m in got["matches"]}
        rows += [{"source_name": SOURCE, "entity": "euro_match_players", "entity_id": mid, "season": season,
                  "parent_id": comp[mid], "payload": p, "observed_at": now, "snapshot_id": None}
                 for mid, p in got["players"].items()]
        with conn.transaction():
            run.add("euro_records", db.upsert(conn, "raw.provider_records", rows,
                                              ["source_name", "entity", "entity_id"]))
        return run.rows
