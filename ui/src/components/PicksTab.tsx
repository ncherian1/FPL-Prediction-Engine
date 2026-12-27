import { Fragment, useMemo, useState } from "react";
import type { Gameweek, Player, Position, Snapshot } from "../types";
import { BreakdownBar } from "./BreakdownBar";
import { FixtureChips, PlayerBadge } from "./PlayerBadge";

const POSITIONS: Position[] = ["GKP", "DEF", "MID", "FWD"];
const POSITION_NAME: Record<Position, string> = { GKP: "Goalkeepers", DEF: "Defenders", MID: "Midfielders", FWD: "Forwards" };

type SortKey = "xpts" | "value" | "p_haul" | "p_return" | "xmins";
const SORTS: { key: SortKey; label: string }[] = [
  { key: "xpts", label: "Expected points" },
  { key: "value", label: "Points per £m" },
  { key: "p_haul", label: "Haul chance (10+)" },
  { key: "p_return", label: "Return chance (6+)" },
  { key: "xmins", label: "Expected minutes" },
];
const sortValue = (p: Player, k: SortKey) => (k === "value" ? p.xpts / (p.price || 99) : p[k]);

const pct = (x: number) => `${Math.round(x * 100)}%`;

function PickCard({ player, rank }: { player: Player; rank: number }) {
  return (
    <div className="card pick-card">
      <div className="pick-rank">#{rank}</div>
      <PlayerBadge player={player} size={48} />
      <FixtureChips player={player} />
      <div className="pick-stats">
        <div>
          <span className="stat-value">{player.xpts.toFixed(1)}</span>
          <span className="stat-label">xPts</span>
        </div>
        <div>
          <span className="stat-value">{pct(player.p_haul)}</span>
          <span className="stat-label">haul 10+</span>
        </div>
        <div>
          <span className="stat-value">£{player.price?.toFixed(1) ?? "–"}</span>
          <span className="stat-label">price</span>
        </div>
      </div>
    </div>
  );
}

export function PicksTab({ data }: { data: Snapshot }) {
  const [gwNum, setGwNum] = useState(data.default_gameweek);
  const [position, setPosition] = useState<Position | "ALL">("ALL");
  const [maxPrice, setMaxPrice] = useState(16);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<SortKey>("xpts");
  const [hideFlagged, setHideFlagged] = useState(false);
  const [expanded, setExpanded] = useState<number | null>(null);
  const [limit, setLimit] = useState(50);

  const gw: Gameweek = data.gameweeks.find((g) => g.gameweek === gwNum) ?? data.gameweeks[data.gameweeks.length - 1];

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return gw.players
      .filter((p) => position === "ALL" || p.position === position)
      .filter((p) => (p.price ?? 0) <= maxPrice)
      .filter((p) => !hideFlagged || !p.status || p.status === "a")
      .filter((p) => !q || p.name.toLowerCase().includes(q) || p.full_name.toLowerCase().includes(q) || p.team.toLowerCase().includes(q))
      .sort((a, b) => sortValue(b, sort) - sortValue(a, sort));
  }, [gw, position, maxPrice, query, sort, hideFlagged]);

  const topByPosition = useMemo(
    () => POSITIONS.map((pos) => ({ pos, players: filtered.filter((p) => p.position === pos).slice(0, 3) })),
    [filtered],
  );

  return (
    <div className="picks">
      <section className="gw-bar">
        <div className="gw-tabs" role="tablist" aria-label="Gameweek">
          {data.gameweeks.map((g) => (
            <button
              key={g.gameweek}
              role="tab"
              aria-selected={g.gameweek === gw.gameweek}
              className={`gw-tab ${g.gameweek === gw.gameweek ? "active" : ""}`}
              onClick={() => setGwNum(g.gameweek)}
            >
              GW{g.gameweek}
              {g.finished ? <span className="muted"> · played</span> : g.is_next ? <span className="accent"> · next</span> : null}
            </button>
          ))}
        </div>
        <div className="gw-meta">
          {gw.deadline && <>Deadline {new Date(gw.deadline).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} · </>}
          Model {gw.model_version} · run {new Date(gw.created_at).toLocaleDateString()}
        </div>
      </section>

      <section className="filters" aria-label="Filters">
        <div className="chips">
          {(["ALL", ...POSITIONS] as const).map((p) => (
            <button key={p} className={`chip ${position === p ? "active" : ""}`} onClick={() => setPosition(p)}>
              {p === "ALL" ? "All" : p}
            </button>
          ))}
        </div>
        <label className="control">
          Max price <b>£{maxPrice.toFixed(1)}m</b>
          <input type="range" min={4} max={16} step={0.5} value={maxPrice} onChange={(e) => setMaxPrice(Number(e.target.value))} />
        </label>
        <label className="control">
          Sort by
          <select value={sort} onChange={(e) => setSort(e.target.value as SortKey)}>
            {SORTS.map((s) => (
              <option key={s.key} value={s.key}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
        <label className="control checkbox">
          <input type="checkbox" checked={hideFlagged} onChange={(e) => setHideFlagged(e.target.checked)} /> Hide flagged players
        </label>
        <input className="search" placeholder="Search player or club…" value={query} onChange={(e) => setQuery(e.target.value)} />
      </section>

      {position === "ALL" ? (
        topByPosition.map(({ pos, players }) =>
          players.length ? (
            <section key={pos} className="top-group">
              <h2>Top {POSITION_NAME[pos].toLowerCase()}</h2>
              <div className="card-row">
                {players.map((p, i) => (
                  <PickCard key={p.id} player={p} rank={i + 1} />
                ))}
              </div>
            </section>
          ) : null,
        )
      ) : (
        <section className="top-group">
          <h2>Top {POSITION_NAME[position].toLowerCase()}</h2>
          <div className="card-row">
            {filtered.slice(0, 6).map((p, i) => (
              <PickCard key={p.id} player={p} rank={i + 1} />
            ))}
          </div>
        </section>
      )}

      <section>
        <h2>
          All players <span className="muted">({filtered.length})</span>
        </h2>
        <div className="table-wrap">
          <table className="players">
            <thead>
              <tr>
                <th>#</th>
                <th>Player</th>
                <th>Fixture</th>
                <th className="num">Price</th>
                <th className="num" title="Expected minutes">xMins</th>
                <th className="num" title="Expected FPL points this gameweek">xPts</th>
                <th className="num" title="10th–90th percentile of simulated points">Range</th>
                <th className="num" title="Probability of 6+ points">Return</th>
                <th className="num" title="Probability of 10+ points">Haul</th>
                <th className="num" title="Selected by % of FPL managers">Owned</th>
              </tr>
            </thead>
            <tbody>
              {filtered.slice(0, limit).map((p, i) => (
                <Fragment key={p.id}>
                  <tr className={`row ${expanded === p.id ? "open" : ""}`} onClick={() => setExpanded(expanded === p.id ? null : p.id)}>
                    <td className="muted">{i + 1}</td>
                    <td>
                      <PlayerBadge player={p} size={30} />
                    </td>
                    <td>
                      <FixtureChips player={p} />
                    </td>
                    <td className="num">£{p.price?.toFixed(1) ?? "–"}</td>
                    <td className="num">{Math.round(p.xmins)}</td>
                    <td className="num strong">{p.xpts.toFixed(2)}</td>
                    <td className="num muted">
                      {p.p10.toFixed(0)}–{p.p90.toFixed(0)}
                    </td>
                    <td className="num">{pct(p.p_return)}</td>
                    <td className="num">{pct(p.p_haul)}</td>
                    <td className="num muted">{p.ownership != null ? `${p.ownership.toFixed(1)}%` : "–"}</td>
                  </tr>
                  {expanded === p.id && (
                    <tr className="detail">
                      <td />
                      <td colSpan={9}>
                        <div className="detail-grid">
                          <div>
                            <h4>Where the points come from</h4>
                            <BreakdownBar player={p} />
                          </div>
                          <div className="detail-facts">
                            <h4>Minutes</h4>
                            <p>
                              Plays: <b>{pct(p.p_plays)}</b> · 60+ minutes: <b>{pct(p.p_60)}</b>
                            </p>
                            <h4>Outcome range</h4>
                            <p>
                              Typical (median) <b>{p.p50.toFixed(0)}</b> pts; 8 in 10 simulations land between <b>{p.p10.toFixed(0)}</b> and{" "}
                              <b>{p.p90.toFixed(0)}</b>.
                            </p>
                          </div>
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
        {filtered.length > limit && (
          <button className="more" onClick={() => setLimit(limit + 50)}>
            Show 50 more
          </button>
        )}
      </section>
    </div>
  );
}
