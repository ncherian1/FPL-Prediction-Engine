import type { Player } from "../types";
import { kitFor } from "../teams";
import { Jersey } from "./Jersey";

export const STATUS_LABEL: Record<string, string> = {
  d: "Doubtful",
  i: "Injured",
  s: "Suspended",
  u: "Unavailable",
  n: "Not in squad",
};

/** Jersey + name + club line. Used in cards and table rows. */
export function PlayerBadge({ player, size = 36 }: { player: Player; size?: number }) {
  const flagged = player.status && player.status !== "a";
  return (
    <div className="badge">
      <Jersey team={player.team} goalkeeper={player.position === "GKP"} size={size} />
      <div className="badge-text">
        <span className="badge-name" title={player.full_name}>
          {player.name}
          {flagged && (
            <span className="flag" title={`${STATUS_LABEL[player.status!] ?? player.status}${player.chance_next != null ? ` · ${player.chance_next}% chance of playing` : ""}`}>
              ⚠ {player.chance_next != null ? `${player.chance_next}%` : STATUS_LABEL[player.status!] ?? ""}
            </span>
          )}
        </span>
        <span className="badge-sub">
          {kitFor(player.team).name} · {player.position}
        </span>
      </div>
    </div>
  );
}

export function FixtureChips({ player }: { player: Player }) {
  return (
    <span className="fixtures">
      {player.fixtures.map((f, i) => (
        <span key={i} className="fixture-chip" title={f.kickoff ? new Date(f.kickoff).toLocaleString() : ""}>
          {f.opponent} ({f.home ? "H" : "A"})
        </span>
      ))}
    </span>
  );
}
