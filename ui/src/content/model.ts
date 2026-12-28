// Model documentation shown in the "How the model works" tab.
// SOURCE OF TRUTH: the README "Decision log". When a decision is added there, mirror it here.
// Figures are imported straight from docs/img so there is only one copy of each chart.

const IMAGES = import.meta.glob("../../../docs/img/*.png", { eager: true, query: "?url", import: "default" }) as Record<string, string>;
export const img = (name: string): string => IMAGES[`../../../docs/img/${name}`] ?? "";

export interface Headline {
  value: string;
  label: string;
  detail: string;
}

export const HEADLINES: Headline[] = [
  { value: "4.92", label: "pts per pick per GW", detail: "Actual points of the current model's top-20 picks each gameweek (notebook 11 backtest, 2024-25 onwards). FPL form picks: 3.92." },
  { value: "0.460", label: "rank correlation", detail: "How well the predicted order of players matches the actual order, per gameweek. Best of every model tested." },
  { value: "1.995", label: "points MAE", detail: "Average absolute gap between predicted and actual points per player-gameweek." },
  { value: "92", label: "gameweeks backtested", detail: "Rolling-origin backtest: the model only ever sees data from before each deadline." },
];

export const PIPELINE: { step: string; text: string }[] = [
  { step: "Minutes", text: "LightGBM predicts P(plays) and P(60+), aware of midweek European ties and FPL injury flags." },
  { step: "Team strength", text: "xG-based attack/defence ratings and home advantage give each side's expected goals." },
  { step: "Goals & assists", text: "Each player's share of the team's xG and xA turns team goals into player goals." },
  { step: "Defence & extras", text: "Clean sheets, defensive contributions, saves, cards and bonus from the simulated match." },
  { step: "Simulate ×10,000", text: "Every draw is scored with 2026-27 FPL rules: averages give xPts, the spread gives haul odds." },
];

export const GLOSSARY: { term: string; def: string }[] = [
  { term: "xPts", def: "Expected FPL points for the gameweek: the average over 10,000 simulated matches. Double gameweeks add up both fixtures." },
  { term: "xMins", def: "Expected minutes, including the chance the player does not play at all." },
  { term: "Return chance", def: "Probability of scoring 6+ points (e.g. a goal, or a clean sheet plus bonus)." },
  { term: "Haul chance", def: "Probability of 10+ points. Useful for captaincy: two players with similar xPts can have very different haul odds." },
  { term: "Range (p10–p90)", def: "8 in 10 simulated outcomes fall inside this range of points." },
  { term: "Flagged", def: "FPL marks the player doubtful, injured, suspended or unavailable. The chance of playing caps the model's P(plays)." },
  { term: "Top-20 picks", def: "The headline metric: the average actual points of the 20 players the model rated highest each gameweek." },
  { term: "Rank correlation", def: "Spearman correlation between predicted and actual points across players in a gameweek, averaged over gameweeks." },
  { term: "MAE", def: "Mean absolute error between predicted and actual points (lower is better)." },
  { term: "Log loss / Brier", def: "Scores for probability forecasts (lower is better). Used for minutes, clean sheets, goals and returns." },
  { term: "Rotation-relevant", def: "Players who featured in 3+ of their last 5 matches: the population metrics are judged on, since few managers pick fringe players." },
  { term: "Backtest", def: "Replaying past seasons gameweek by gameweek, retraining with only data available before each deadline." },
];

export const MODEL_COMPARISON: { model: string; top20: number; production?: boolean }[] = [
  { model: "Component model (production)", top20: 4.957, production: true },
  { model: "Direct LightGBM", top20: 4.8 },
  { model: "Simple linear", top20: 4.77 },
  { model: "Season average", top20: 4.378 },
  { model: "Last-5 average", top20: 4.195 },
  { model: "FPL form", top20: 3.916 },
];

export interface Decision {
  id: string;
  title: string;
  summary: string;
  decisions: string[];
  figures: { src: string; caption: string }[];
}

export const DECISIONS: Decision[] = [
  {
    id: "00", title: "Data tour", summary: "What drives FPL points",
    decisions: [
      "Judge models on rotation-relevant players (3+ of last 5), not every row.",
      "A return is 6+ points; a haul is 10+.",
      "Model minutes first, and use underlying numbers (xG, xA, team strength) rather than points form.",
    ],
    figures: [
      { src: img("nb00_minutes_distribution.png"), caption: "59% of player-fixtures are 0 minutes. Judging on every row would reward predicting zero." },
      { src: img("nb00_recent_starts_vs_minutes.png"), caption: "Even 5/5 regulars miss about 1 game in 10: minutes uncertainty drives expected points." },
      { src: img("nb00_points_per_appearance.png"), caption: "Most appearances score 1–3. 6+ is a real return and 10+ a rare haul." },
      { src: img("nb00_form_regression.png"), caption: "Hot form cools: players averaging 6+ over their last 5 score about 4 next time." },
    ],
  },
  {
    id: "01", title: "Scoring engine", summary: "One points scale for every season",
    decisions: [
      "Re-score every past season under 2026-27 rules (reproduces official points on 100% of 260,745 rows).",
      "Back-fill defensive counts for 2021-22 → 2024-25 from PitchAPI.",
      "Missing stats stay missing, never zero. The model trains on events, not points.",
    ],
    figures: [{ src: img("nb01_pitchapi_vs_fpl_defensive.png"), caption: "PitchAPI and FPL defensive counts agree: team correlation 0.997–0.998." }],
  },
  {
    id: "01b", title: "Player matching", summary: "Consistent defensive stats across seasons",
    decisions: ["Rescale older seasons' defensive counts to today's stat definitions (provider definitions drifted)."],
    figures: [{ src: img("nb01b_season_adjustment.png"), caption: "After adjustment the share of appearances earning defensive points varies by 3–4 points across seasons (was 11–14)." }],
  },
  {
    id: "02", title: "Features & leakage", summary: "Only information available before the deadline",
    decisions: [
      "Strictly pre-deadline features, enforced by a test.",
      "Shrink noisy rates toward position averages: 540 minutes for attacking stats, 90 for defensive counts.",
      "Absences capped at 60 days; double gameweeks are the sum of per-fixture predictions.",
    ],
    figures: [{ src: img("nb02_window_comparison.png"), caption: "The best look-back window differs by target, so each model picks its own." }],
  },
  {
    id: "03", title: "Baselines & backtest", summary: "How models are judged",
    decisions: [
      "Primary metric: actual points of the top-20 picks per gameweek. MAE and calibration are guard-rails.",
      "Evaluate on 2024-25 onwards with a rolling backtest.",
    ],
    figures: [{ src: img("nb03_baselines.png"), caption: "The simple baselines that set the bar." }],
  },
  {
    id: "04", title: "Minutes model", summary: "Who plays, and for how long",
    decisions: [
      "LightGBM minutes model (log loss 0.741 vs 0.821 for a lookup).",
      "FPL's chance-of-playing caps P(plays); injured or suspended players get 0.",
    ],
    figures: [],
  },
  {
    id: "05", title: "Team strength", summary: "Fixture difficulty from xG",
    decisions: [
      "Ratings learn from xG only, with a 365-day half-life.",
      "League-wide home advantage (≈ ×1.2 expected goals); no team-specific effect.",
      "Every rating model beats FPL's official difficulty rating.",
    ],
    figures: [{ src: img("nb05_home_advantage.png"), caption: "League-wide home advantage is large and stable." }],
  },
  {
    id: "06", title: "Player attacking", summary: "Goals and assists",
    decisions: [
      "Share model: a player's share of team xG/xA, team- and opponent-aware.",
      "No personal finishing multiplier: beating xG doesn't persist.",
      "Live predictions use FPL's penalty order.",
    ],
    figures: [{ src: img("nb06_finishing_persistence.png"), caption: "Beating xG one season doesn't predict the next (correlation −0.014)." }],
  },
  {
    id: "07", title: "Defence, saves, cards & bonus", summary: "The rest of the scoring",
    decisions: [
      "Negative-binomial models for defensive contributions and saves, with home and pressure inputs.",
      "Bonus predicted from the simulated match's events (correlation 0.80 vs 0.23).",
      "Full model: simulate each player-fixture 10,000 times and score with 2026-27 rules.",
    ],
    figures: [],
  },
  {
    id: "08", title: "Full model", summary: "Component model goes to production",
    decisions: [
      "The component model is the production model: best on MAE, ranking and top-20 picks.",
      "Team-specific home advantage stays off (4.942 with it vs 4.957 without).",
    ],
    figures: [
      { src: img("nb08_probability_calibration.png"), caption: "Return chance is well calibrated; haul chance runs slightly low (3.7% predicted vs 4.2% actual)." },
      { src: img("nb08_points_distribution.png"), caption: "Why simulate: players with similar xPts can have very different haul tails." },
    ],
  },
  {
    id: "09", title: "Recency weighting", summary: "Should recent matches count more?",
    decisions: [
      "No recency weighting across the board (no significant gain). Re-check at the end of 2026-27.",
      "Minutes model trains from 2016-17 with season weights 1 / .75 / .5 / .25.",
      "Other components keep a 365-day window, unweighted.",
    ],
    figures: [
      { src: img("nb09_full_backtest.png"), caption: "No configuration moves top-20 picks by more than 1.6 standard errors." },
      { src: img("nb09_minutes_recency.png"), caption: "The minutes model wants more history, gently decayed." },
      { src: img("nb09_why_more_history.png"), caption: "Five substitutes changed how often players are subbed, but not who plays." },
    ],
  },
  {
    id: "10", title: "European minutes", summary: "Midweek rotation",
    decisions: [
      "Minutes model uses 8 European features: the club's calendar and who played in pre-deadline ties.",
      "European data synced daily; model version component-v2.",
      "Rank correlation rises to 0.462 (significant, z 3.6). FA Cup and Carabao Cup next.",
    ],
    figures: [
      { src: img("nb10_midweek_rotation.png"), caption: "After a European tie, players not used midweek played 60+ minutes less often than the old model thought (42% actual, 50% old, 45% new)." },
      { src: img("nb10_minutes_by_slice.png"), caption: "The biggest gain is just after a European tie." },
    ],
  },
  {
    id: "11", title: "Attacking shares", summary: "Attacking defenders",
    decisions: [
      "Defenders' goal and assist shares use a 20-match window (other positions keep ~5). Attacking defenders were under-predicted by about 24%; the change removes that bias at no cost to ranking or picks. Model version component-v3.",
      "No longer window for everyone: it hurts midfield ranking (z −4.1).",
      "No assist-skill bonus, even for set-piece takers: beating xA barely carries over to the next season, and not at all for defenders.",
      "Minutes model unchanged: it is well calibrated for regular starters.",
    ],
    figures: [
      { src: img("nb11_attacking_calibration.png"), caption: "Attacking defenders scored and assisted 24% more than predicted with a 5-match window; a 20-match window brings them into line." },
      { src: img("nb11_full_backtest.png"), caption: "Defenders only: no cost to ranking or picks. Everyone: midfield ranking suffers." },
      { src: img("nb11_overperformance_persistence.png"), caption: "Beating xG or xA one season barely predicts the next, for set-piece takers too." },
      { src: img("nb11_minutes_regulars.png"), caption: "For regular starters, predicted and actual 60+ minute rates match." },
    ],
  },
];
