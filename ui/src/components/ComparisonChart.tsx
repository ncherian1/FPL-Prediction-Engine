import { useState } from "react";
import { MODEL_COMPARISON } from "../content/model";

// Horizontal bars, one series: production highlighted, alternatives recessive. Values direct-labelled;
// hover shows the gap to production. Axis starts at 0 so bar length is honest.
export function ComparisonChart() {
  const [hover, setHover] = useState<number | null>(null);
  const W = 640, rowH = 34, labelW = 210, padR = 56, top = 8;
  const H = top + MODEL_COMPARISON.length * rowH + 28;
  const max = 5.5;
  const x = (v: number) => labelW + (v / max) * (W - labelW - padR);
  const prod = MODEL_COMPARISON.find((m) => m.production)!.top20;
  const ticks = [0, 1, 2, 3, 4, 5];
  return (
    <figure className="viz">
      <figcaption>
        <b>Actual points per pick, per gameweek</b>
        <span>Top-20 picks of each model, rotation-relevant players, 2024-25 onwards (notebook 08)</span>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Model comparison bar chart">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1={top} y2={H - 24} className={t === 0 ? "axis" : "grid"} />
            <text x={x(t)} y={H - 8} className="tick" textAnchor="middle">
              {t}
            </text>
          </g>
        ))}
        {MODEL_COMPARISON.map((m, i) => {
          const y = top + i * rowH + 7;
          const h = rowH - 14;
          return (
            <g key={m.model} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={0} y={y - 6} width={W} height={rowH} fill="transparent" />
              <text x={labelW - 10} y={y + h / 2 + 4} className={`bar-label ${m.production ? "strong" : ""}`} textAnchor="end">
                {m.model}
              </text>
              <path
                d={`M${x(0)} ${y} H${x(m.top20) - 4} Q${x(m.top20)} ${y} ${x(m.top20)} ${y + 4} V${y + h - 4} Q${x(m.top20)} ${y + h} ${x(m.top20) - 4} ${y + h} H${x(0)} Z`}
                className={m.production ? "bar bar-hero" : "bar"}
                opacity={hover === null || hover === i ? 1 : 0.55}
              />
              <text x={x(m.top20) + 6} y={y + h / 2 + 4} className="bar-value">
                {m.top20.toFixed(2)}
              </text>
              {hover === i && !m.production && (
                <text x={x(m.top20) + 46} y={y + h / 2 + 4} className="bar-delta">
                  {(m.top20 - prod).toFixed(2)} vs production
                </text>
              )}
            </g>
          );
        })}
      </svg>
      <p className="viz-note">Compared in notebook 08. The current model (with the notebook 09–10 changes) scores 4.91 under the later backtest setup. A hindsight-perfect top 20 averages about 11.0.</p>
    </figure>
  );
}
