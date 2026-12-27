import type { Player } from "../types";

// Expected points by scoring component. Categorical slots in fixed order (dark-mode reference palette);
// the list underneath doubles as the legend and the table view.
export const COMPONENTS: { key: string; label: string; color: string }[] = [
  { key: "appearance", label: "Appearance", color: "#338ced" },
  { key: "goals", label: "Goals", color: "#e76624" },
  { key: "assists", label: "Assists", color: "#00a888" },
  { key: "clean_sheet", label: "Clean sheet", color: "#d28e05" },
  { key: "bonus", label: "Bonus", color: "#e24d8b" },
  { key: "defensive", label: "Defensive contributions", color: "#0aac23" },
  { key: "saves", label: "Saves", color: "#9887ef" },
];
const NEGATIVE_KEYS = ["cards", "goals_conceded"];

export function BreakdownBar({ player }: { player: Player }) {
  const b = player.breakdown;
  const parts = COMPONENTS.map((c) => ({ ...c, value: Math.max(0, b[c.key] ?? 0) })).filter((c) => c.value >= 0.005);
  const positive = parts.reduce((s, c) => s + c.value, 0);
  const negative = NEGATIVE_KEYS.reduce((s, k) => s + (b[k] ?? 0), 0);
  return (
    <div className="breakdown">
      <div className="breakdown-bar" role="img" aria-label="Expected points by component">
        {parts.map((c) => (
          <div
            key={c.key}
            className="breakdown-seg"
            style={{ flexGrow: c.value, background: c.color }}
            title={`${c.label}: ${c.value.toFixed(2)} pts`}
          />
        ))}
      </div>
      <ul className="breakdown-legend">
        {parts.map((c) => (
          <li key={c.key}>
            <span className="swatch" style={{ background: c.color }} />
            {c.label} <b>{c.value.toFixed(2)}</b>
          </li>
        ))}
        {negative < -0.005 && (
          <li>
            <span className="swatch swatch-neg" />
            Cards &amp; goals conceded <b>{negative.toFixed(2)}</b>
          </li>
        )}
        <li className="breakdown-total">
          Total <b>{(positive + negative).toFixed(2)}</b> xPts
        </li>
      </ul>
    </div>
  );
}
