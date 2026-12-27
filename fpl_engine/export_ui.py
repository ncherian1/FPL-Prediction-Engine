"""Export the latest predictions as a static JSON snapshot for the web UI (ui/).

The UI never talks to the database: it only reads ui/public/data/predictions.json, so no credentials
reach the browser. One row per player per gameweek (double gameweeks combined), latest run per gameweek.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_OUT = Path(__file__).resolve().parent.parent / "ui" / "public" / "data" / "predictions.json"

SQL = """
WITH latest AS (
    SELECT DISTINCT ON (target_gameweek) run_id, target_gameweek, created_at, model_version
    FROM predictions.model_runs WHERE target_season = %(season)s
    ORDER BY target_gameweek, created_at DESC
)
SELECT l.target_gameweek AS gameweek, l.run_id, l.created_at, l.model_version,
       p.player_id, pl.web_name, pl.first_name, pl.second_name, ps.position, t.short_name AS team,
       pl.current_price, pl.ownership,
       (f.home_team_id = ps.team_id) AS is_home, ot.short_name AS opponent, f.kickoff_time,
       p.xpts, p.xmins, p.p_plays, p.p_60, p.p_return, p.p_haul, p.p10, p.p50, p.p90,
       p.breakdown, p.availability
FROM predictions.player_fixture_predictions p
JOIN latest l USING (run_id)
JOIN core.players pl ON pl.player_id = p.player_id
JOIN core.fixtures f ON f.fixture_id = p.fixture_id
LEFT JOIN core.player_seasons ps ON ps.player_id = p.player_id AND ps.season = p.season
LEFT JOIN core.teams t ON t.team_id = ps.team_id
LEFT JOIN core.teams ot ON ot.team_id = CASE WHEN f.home_team_id = ps.team_id THEN f.away_team_id
                                             ELSE f.home_team_id END
ORDER BY l.target_gameweek, p.player_id, f.kickoff_time
"""


def _f(x, nd=3):
    return None if x is None else round(float(x), nd)


def build(conn, season: str | None = None) -> dict:
    if season is None:
        row = conn.execute("SELECT target_season FROM predictions.model_runs ORDER BY created_at DESC LIMIT 1").fetchone()
        if not row:
            raise SystemExit("no prediction runs yet: run `python -m fpl_engine predict` first")
        season = row[0]
    gw_meta = {gw: {"deadline": dl.isoformat() if dl else None, "finished": fin, "is_next": nxt}
               for gw, dl, fin, nxt in conn.execute(
                   "SELECT gameweek, deadline_time, finished, is_next FROM core.gameweeks WHERE season = %s", (season,))}

    gameweeks: dict[int, dict] = {}
    cur = conn.execute(SQL, {"season": season})
    cols = [d.name for d in cur.description]
    for rec in (dict(zip(cols, r)) for r in cur):
        gw = gameweeks.setdefault(rec["gameweek"], {
            "gameweek": rec["gameweek"], "run_id": rec["run_id"], "model_version": rec["model_version"],
            "created_at": rec["created_at"].isoformat(), **gw_meta.get(rec["gameweek"], {}), "players": {}})
        fixture = {"opponent": rec["opponent"], "home": bool(rec["is_home"]),
                   "kickoff": rec["kickoff_time"].isoformat() if rec["kickoff_time"] else None,
                   "xpts": _f(rec["xpts"], 2)}
        p = gw["players"].get(rec["player_id"])
        if p is None:
            avail = rec["availability"] or {}
            gw["players"][rec["player_id"]] = {
                "id": rec["player_id"], "name": rec["web_name"],
                "full_name": f"{rec['first_name'] or ''} {rec['second_name'] or ''}".strip(),
                "position": rec["position"], "team": rec["team"],
                "price": _f(rec["current_price"], 1), "ownership": _f(rec["ownership"], 1),
                "xpts": _f(rec["xpts"]), "xmins": _f(rec["xmins"], 1), "p_plays": _f(rec["p_plays"]),
                "p_60": _f(rec["p_60"]),
                # gameweek-level quantities (already combined over double gameweeks by the model)
                "p_return": _f(rec["p_return"]), "p_haul": _f(rec["p_haul"]),
                "p10": _f(rec["p10"], 1), "p50": _f(rec["p50"], 1), "p90": _f(rec["p90"], 1),
                "breakdown": {k: _f(v) for k, v in (rec["breakdown"] or {}).items()},
                "status": avail.get("status"), "chance_next": avail.get("chance_next"),
                "fixtures": [fixture],
            }
        else:  # double gameweek: sum per-fixture expectations
            p["xpts"] = _f(p["xpts"] + float(rec["xpts"]))
            p["xmins"] = _f(p["xmins"] + float(rec["xmins"] or 0), 1)
            p["p_plays"] = _f(min(p["p_plays"], float(rec["p_plays"])))
            for k, v in (rec["breakdown"] or {}).items():
                p["breakdown"][k] = _f(p["breakdown"].get(k, 0) + float(v))
            p["fixtures"].append(fixture)

    out = []
    for gw in sorted(gameweeks):
        g = gameweeks[gw]
        g["players"] = sorted(g["players"].values(), key=lambda r: -r["xpts"])
        out.append(g)
    upcoming = [g["gameweek"] for g in out if not g.get("finished")]
    default = next((g["gameweek"] for g in out if g.get("is_next")), upcoming[0] if upcoming else out[-1]["gameweek"])
    return {"generated_at": datetime.now(timezone.utc).isoformat(), "season": season,
            "default_gameweek": default, "gameweeks": out}


def write(conn, out: Path = DEFAULT_OUT, season: str | None = None) -> Path:
    data = build(conn, season)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    return out
