# FPL Prediction Engine

A data warehouse for Fantasy Premier League predictions: it ingests data from several providers into PostgreSQL. This repository currently covers Phase 1, the data infrastructure. Feature engineering, models and the app will be built on top of this warehouse.

## Quick start

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env              # add the optional PitchAPI / StrikerAPI keys here
docker compose up -d --wait       # local Postgres 16 (or point DATABASE_URL at Supabase)
.venv/bin/python -m fpl_engine migrate
.venv/bin/python -m fpl_engine backfill   # one-off: 2016-17 → now from the keyless sources (~10 min)
.venv/bin/python -m fpl_engine report     # freshness + missing-field reports
```

## Commands (`python -m fpl_engine …`)

| Command | What it does | Cadence |
|---|---|---|
| `sync-fpl` | FPL bootstrap (players, teams, gameweeks, prices, ownership, injuries) + fixtures | every 6h |
| `sync-histories [ids…]` | FPL `element-summary` for each player: per-fixture stats and past-season totals | daily |
| `sync-live [--gameweek N]` | `/event/{gw}/live/` | every 1–5 min during matches |
| `import-vaastav [2019-20 …]` | historical FPL seasons from the Vaastav archive | one-off |
| `import-football-data [2023-24 …]` | Football-Data.co.uk results, shots, cards, corners, odds and team xG | daily (current season) |
| `sync-pitchapi [--season 2025-26] [--limit N]` | PitchAPI matches, shots, player stats, lineups and advanced stats | daily (needs key) |
| `sync-europe [2021-22 …]` | PitchAPI Champions League / Europa League / Conference League ties of PL clubs (results, upcoming ties, player minutes) | daily (part of `daily`, needs key) |
| `strikerapi-probe [--year 2025]` | about 3 credits: checks StrikerAPI coverage | manual (needs key) |
| `strikerapi-shots ARS LIV … [--year]` | 10 credits per team: shot maps with xG | manual (needs key) |
| `match-players` | link PitchAPI teams, fixtures and players to FPL IDs; fill in defensive stats | daily (part of `daily`) |
| `seed-scoring-rules` | store FPL scoring rules for every season | once |
| `predict [--gameweek N] [--sims N]` | predict the next gameweek with the component model and save the run | daily (part of `daily`) |
| `daily` | runs everything above that is scheduled daily, then predicts and writes reports | daily |
| `report` | freshness by job, % non-null per stat per season, consolidated current-player table | any time |
| `export-ui [--season] [--out]` | write the latest prediction run per gameweek to `ui/public/data/predictions.json` for the web UI | after `predict` |

`.github/workflows/ingest.yml` runs `sync-fpl` every 6h and `daily` once a day once the `DATABASE_URL` repo secret is set.

## Hosting (Supabase)

The production database is Supabase Postgres. Use the **Session pooler** URI from Connect → Direct connection string → Session pooler; the direct connection is IPv6-only. Set it as `DATABASE_URL` in `.env` and as a GitHub Actions secret. To copy a local warehouse up:

```bash
scripts/push_to_remote.sh "postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres"
```

## Data sources

| Source | Key? | Status | Lands in |
|---|---|---|---|
| Official FPL API | no | ✅ live | `core.*` (authoritative for FPL data) |
| Vaastav archive (2016-17 → 2025-26) | no | ✅ | `core.*` with `source='vaastav'` |
| Football-Data.co.uk | no | ✅ | `raw.football_data_matches` |
| PitchAPI (2021-22 → now) | free key | ✅ shots + xG, player match stats, lineups, team advanced stats | `raw.provider_records` |
| PitchAPI European competitions (2021-22 → now) | same key | ✅ UCL / UEL / UECL ties of PL clubs + player minutes | `raw.provider_records` (`euro_match`, `euro_match_players`) |
| FA Cup / Carabao Cup | — | ⏳ source to be chosen (PitchAPI doesn't cover them) | — |
| StrikerAPI | free key, 500 credits/mo | ✅ 2025-26 shot maps loaded (201 credits) | `raw.provider_records` |
| Understat | no | ✖ skipped: PitchAPI covers xG | — |

The FPL API publishes per-match xG, xA, xGI, xGC, CBI, recoveries, tackles and `defensive_contribution` itself, so these exist without a third-party provider from 2022-23 (xG) and 2025-26 (defensive stats). Key passes and big chances are only in the FPL archive for 2016-17 to 2018-19. Run `report` to see the exact coverage.

## Database layout

See **[docs/schema.md](docs/schema.md)** for the entity-relationship diagram and a guide to every table.

`sql/001_init.sql` holds the full schema and its comments.

- **raw**: `source_snapshots` records every HTTP request: endpoint, params, status, sha256 and archive path. Response bodies are stored gzipped and content-addressed under `ARCHIVE_DIR`. `fpl_live_gameweek`, `football_data_matches` and `provider_records` hold provider data whose coverage hasn't been validated yet.
- **core**: `players`, `teams`, `team_seasons`, `player_seasons`, `player_source_ids`, `gameweeks`, `fixtures`, `player_match_stats`, `player_season_history`, `player_price_history` (append-only), `player_availability` (append-only, written only when something changes) and `lineups`. There are also the views `player_defensive_stats`, `goalkeeper_stats` and `v_latest_availability`.
- **features**, **predictions**: reserved for Phases 2–4.
- **ops**: `ingestion_runs` stores the status, row counts and errors of every job. This is how the last successful update is tracked.

Rules this layout enforces:
- **Canonical IDs.** `player_id` is the FPL element `code` and `team_id` is the FPL team `code`; both stay stable across seasons. The per-season element and team IDs are mapped in `player_seasons` / `team_seasons` / `player_source_ids`.
- **NULL means unknown, 0 means an observed zero.** A stat a season doesn't publish stays NULL. An FPL player with no injury flag gets `availability_probability = NULL`, not 100%.
- **No overwriting of history.** Prices and availability are append-only, and raw payloads are archived.
- **Retries and rate limits.** Every request goes through `fpl_engine/http.py`: retries with exponential backoff (respecting `Retry-After`), per-provider rate limiting, and TTL caching for immutable historical files.

## Prediction model

The production model is the **component model** (`fpl_engine/models/simulate.py`). For each player-fixture it simulates 10,000 matches, scores each draw with the season's rules, and sums double gameweeks. The components are:
- **minutes** (`minutes.py`), trained from 2016-17 with older seasons down-weighted, and aware of midweek European football (`features/europe.py`)
- **team strength and fixture difficulty** (`team_strength.py`)
- **goals and assists** (`attacking.py`): each player's share of team xG and xA, over the last ~5 matches (~20 for defenders)
- **defensive contributions, saves, cards and bonus** (`defensive.py`)

Live predictions (`fpl_engine/live.py`) apply FPL's injury flags and penalty-taker order. Each run is saved, append-only, in `predictions.model_runs` and `predictions.player_fixture_predictions`; `predictions.v_latest_gameweek` shows the latest run per gameweek.

The model was designed step by step in `notebooks/00`–`11`; every design decision is listed in the [Decision log](#decision-log) below. In the rolling backtest (2024-25 onwards, rotation-relevant players) it beats a direct LightGBM model and every baseline: each gameweek its top-20 picks averaged 4.96 actual points, against 4.80 for LightGBM and 3.92 for FPL form. After notebooks 09 and 10 (more minutes history, plus midweek European football), it has the best ranking of any model tested (rank correlation 0.462 vs 0.458 before, on 87 completed gameweeks).

## Web UI (`ui/`)

A static React + TypeScript app (Vite) with two tabs:
- **Best picks:** the top 3 per position and a ranked table of every player for the chosen gameweek. Each player is shown with a shirt in the club's colours (goalkeepers in the club's keeper colour). You can filter by position, maximum price and flagged players, and sort by xPts, points per £m, haul or return chance, or expected minutes. Click a row to see where the expected points come from, the minutes probabilities and the p10–p90 range.
- **How the model works:** headline backtest metrics, the prediction pipeline, a model comparison chart, definitions, and the decision log with the charts from `docs/img/`.

The UI never connects to the database. It reads a JSON snapshot written by `export-ui`, so no credentials reach the browser.

```bash
python -m fpl_engine export-ui      # from the repo root, after a prediction run
cd ui && npm install && npm run dev # http://localhost:5173
```

The model tab's text lives in `ui/src/content/model.ts`. **When you add a decision to the log below, mirror it there.** The charts are imported straight from `docs/img/`, so there is only one copy of each.

## Decision log

Every decision about the model is recorded here, with the reasoning and the analytics behind it. That covers choices made in a notebook and design choices made directly in code. The charts are in [docs/img/](docs/img/). Each notebook also lists its decisions in its final cell. Click a section to expand it.

**When you make a model decision, record it here in the same change.** Record what was chosen, why, and the evidence: the options compared, backtest numbers, and calibration or comparison charts. Notebook decisions go under that notebook's heading, with charts saved as `docs/img/nbNN_<what-it-shows>.png`. Design choices made outside a notebook (a new component, changed thresholds, windows or retraining cadence, a new data source) get their own section, with charts saved as `docs/img/<topic>.png`. Refactors and bug fixes that don't change the model's behaviour don't need an entry.

| # | Notebook | Key decisions |
|---|---|---|
| 00 | Data tour | Rotation-relevant players are the headline population; a return is 6+ points and a haul is 10+ |
| 01 | Scoring engine | Re-score all seasons under 2026-27 rules; back-fill defensive counts from PitchAPI |
| 01b | Player matching | Rescale older seasons' defensive counts to today's definitions |
| 02 | Features & leakage | Shrinkage k = 540 / 90 min; absences capped at 60 days; double gameweeks = sum of fixtures |
| 03 | Baselines & backtest | Primary metric is the top-20 picks' actual points; evaluate on 2024-25 onwards |
| 04 | Minutes model | LightGBM minutes model; FPL availability flags cap P(plays) |
| 05 | Team strength | xG-only ratings, 365-day half-life; league-wide home advantage only |
| 06 | Player attacking | xG/xA share model; no personal finishing multiplier |
| 07 | Defence, saves, cards, bonus | Negative-binomial counts, event-based bonus, 10,000-sim full model |
| 08 | Full model | Component model in production; team-specific home advantage off |
| 09 | Recency weighting | No recency weighting across the board; minutes model trains from 2016-17 with season weights 1 / .75 / .5 / .25 |
| 10 | European minutes | European features in the minutes model; European data synced daily; no era flag; domestic cups next |
| 11 | Attacking shares | Defenders' xG/xA shares use a 20-match window; no assist skill or player prior; minutes model unchanged |

<details>
<summary><b>00 · Data tour</b>: what drives FPL points</summary>

**Decisions**
1. **Rotation-relevant players are the headline population** (played in 3+ of their last 5). Results are also reported for "all rows" and "played".
2. **A return is 6+ points and a haul is 10+** (`RETURN_PTS, HAUL_PTS = 6, 10`).
3. **Minutes are modelled first, and models use underlying numbers** (xG, xA, minutes, team strength) rather than raw points form.

**Why**

| | |
|---|---|
| ![Minutes played per player-fixture](docs/img/nb00_minutes_distribution.png) | ![Recent starts vs next-match minutes](docs/img/nb00_recent_starts_vs_minutes.png) |
| **→ Decision 1.** 59% of player-fixtures are 0 minutes, mostly fringe players nobody picks. Judging models on every row would reward predicting zero. | **→ Decision 3.** Recent starts predict minutes, but even 5/5 regulars miss about 1 game in 10. Minutes uncertainty is the biggest driver of expected points. |
| ![Points per appearance](docs/img/nb00_points_per_appearance.png) | ![Form regresses to the mean](docs/img/nb00_form_regression.png) |
| **→ Decision 2.** Points are lopsided: most appearances score 1–3. 6+ marks a real return (goal, clean sheet plus bonus), and 10+ is a rare haul. | **→ Decision 3.** Hot form cools off: players averaging 6+ over their last 5 score about 4 next time. |

</details>

<details>
<summary><b>01 · Scoring engine</b>: one points scale for every season</summary>

**Decisions**
1. **Training targets are re-scored under 2026-27 rules** for every season (`TARGET_RULES_SEASON` in `features/build.py`).
2. **Defensive counts for 2021-22 → 2024-25 are back-filled from PitchAPI.**
3. **Missing stats stay NULL, never zero.**
4. **The component model trains on events, not points**, so rule changes are absorbed by applying the target season's rules.

**Why:** the scoring engine reproduces official FPL points on **100% of 260,745 rows** in every season, so re-scoring is safe. PitchAPI's defensive counts match FPL's almost exactly where both exist (2025-26):

![PitchAPI vs FPL defensive counts](docs/img/nb01_pitchapi_vs_fpl_defensive.png)

*Team totals per match: correlation 0.997–0.998, identical in 88–94% of matches.*

</details>

<details>
<summary><b>01b · Player matching</b>: consistent defensive stats across seasons</summary>

**Decision:** **older seasons' defensive counts are rescaled to today's stat definitions.** For each stat and season, `factor = 2025-26 league average ÷ that season's league average`. Raw counts are untouched; the adjusted count is `core.v_player_match_stats.defensive_contribution_adjusted`, and the factors are in `core.stat_season_adjustments`.

**Why:** the data provider's definitions drifted. Recoveries fell ~23% and clearances rose ~45% between 2023 and 2025. Without adjustment, older seasons make midfielders look too good and defenders too poor:

![Season adjustment](docs/img/nb01b_season_adjustment.png)

*After adjustment, the share of appearances earning defensive-contribution points varies by only 3–4 points across seasons (it was 11–14).*

</details>

<details>
<summary><b>02 · Features &amp; leakage</b> (2026-11-23)</summary>

**Decisions**
1. **Strictly pre-deadline features.** A test enforces that no feature uses the match it predicts.
2. **Windows:** last-3/5/10 and EWM are all kept as candidates, and each model picks its own.
3. **Shrinkage:** `k` = **540 minutes** for attacking and scoring stats and **90 minutes** for defensive counts.
4. **Long absences:** `days_since_last` is capped at **60**, plus a `long_absence` flag.
5. **Double gameweeks are the sum of per-fixture predictions.** Features are always per match: all 5,521 DGW pairs have identical pre-deadline features.

**Why**

Leakage makes a model look far better than it is:

| last-5 average | Correlation with next points | MAE |
|---|---|---|
| leaky (includes the match being predicted) | 0.571 | 1.799 |
| correct (pre-deadline only) | 0.255 | 2.233 |

The best window differs by target, so no single window is hard-coded:

![Window comparison](docs/img/nb02_window_comparison.png)

*The most recent match is best for minutes (rank corr 0.588); EWM windows win for noisy rates like xGI and defensive actions.*

Underlying numbers beat points form (rank correlation with next goals + assists: **0.172** vs **0.106**). Shrinkage `k` (minutes of position-average "benefit of the doubt"), rank correlation with the next match:

| k (minutes) | xGI → G+A, MID/FWD | …players with < 450 min | defensive rate → count, DEF |
|---|---|---|---|
| 0 | 0.146 | 0.093 | **0.205** |
| 90 | 0.158 | 0.104 | 0.203 |
| 540 | **0.172** | **0.118** | 0.200 |
| 900 | 0.173 | 0.118 | 0.199 |

*Attacking stats need heavy shrinkage (the gain flattens after 540). Defensive actions happen many times a match, so little shrinkage is needed.*

</details>

<details>
<summary><b>03 · Baselines &amp; backtest</b> (2026-11-23)</summary>

**Decisions**
1. **Primary metric: the actual points of the model's top-20 picks** per gameweek, among rotation-relevant players. **MAE and calibration are guard-rails.**
2. **Retraining:** every 5 gameweeks while iterating, and every gameweek for the final evaluation.
3. **Evaluate on 2024-25 onwards.** The bar to beat is `simple_linear`.

**Why:** top-20 picks measures what a manager actually does with the model, which is choose players. The baselines set the bar:

![Baselines](docs/img/nb03_baselines.png)

</details>

<details>
<summary><b>04 · Minutes model</b> (2026-11-23)</summary>

**Decisions**
1. **The LightGBM minutes model is the minutes component.**
2. **Availability overlay:** FPL's chance-of-playing caps P(plays); injured, suspended or unavailable players get 0.
3. **Cup and European minutes are a tracked follow-up.** European minutes were added in notebook 10; FA Cup and Carabao Cup still need a data source.

**Why:** LightGBM beats the simple lookup on every measure (backtest 2024-25 onwards, retrained every 5 GWs):

| Rotation-relevant | Log loss | Brier: plays | Brier: 60+ | Expected-minutes MAE |
|---|---|---|---|---|
| **minutes_lgbm** | **0.741** | **0.125** | **0.159** | **23.7** |
| minutes_lookup | 0.821 | 0.143 | 0.185 | 27.6 |

It is well calibrated, but 6.2% of players it rates ≥90% to play still miss the game, almost always through late injury, illness or suspension it can't see. That is what the availability overlay is for.

</details>

<details>
<summary><b>05 · Team strength</b> (2026-11-23)</summary>

**Decisions**
1. **Half-life of 365 days**, using up to 3 seasons of matches.
2. **Team ratings learn from xG only** (weight 1.0). Finishing skill belongs in the player model.
3. **PitchAPI team xG** is the source.
4. **League-wide home advantage only.** No team-specific or player-specific home/away effects.

**Why:** backtest on 860 fixtures (higher log-lik is better; lower MAE and Brier are better):

| Model | Goal log-lik | Goal MAE | Clean-sheet Brier |
|---|---|---|---|
| half-life 540d | −1.4553 | 0.902 | 0.1766 |
| **half-life 365d (chosen)** | **−1.4554** | **0.902** | **0.1767** |
| FPL xG instead of PitchAPI xG | −1.4560 | 0.901 | 0.1772 |
| xG weight 0.7 (part goals) | −1.4570 | 0.904 | 0.1767 |
| half-life 180d | −1.4580 | 0.906 | 0.1775 |
| xG weight 0 (goals only) | −1.4695 | 0.916 | 0.1781 |
| half-life 60d | −1.4727 | 0.916 | 0.1807 |
| official FDR lookup | −1.4843 | 0.945 | 0.1833 |
| league average | −1.5078 | 0.979 | 0.1880 |

*365 and 540 days are tied; 365 reacts faster to squad changes. PitchAPI xG correlates better with goals than summed FPL xG (0.559 vs 0.446). Every rating model beats FPL's official difficulty rating.*

![Home advantage](docs/img/nb05_home_advantage.png)

*League-wide home advantage is large and stable: about ×1.2 expected goals.*

Finer home/away effects don't hold up:
- **Team-specific home advantage:** only a tiny, statistically uncertain gain (log-lik −1.4554 → −1.4541). It was left off and re-tested on points in notebook 08, where it also didn't help.
- **Player-specific home/away gaps are noise.** The gap's year-to-year correlation is −0.07 for xGI, 0.03 for points and 0.00 for bonus. Defensive actions (0.20) get a home/away input in notebook 07 instead.

</details>

<details>
<summary><b>06 · Player attacking</b> (2026-11-23)</summary>

**Decisions**
1. **The share model is adopted for goals and assists.** It is team- and opponent-aware, uses an `ewm5` window and k = 10, is calibrated on the latest 365 days, and is retrained every 5 gameweeks.
2. **No personal finishing multiplier.**
3. **Penalty takers:** live predictions use FPL's penalty order; actual penalty-taking enters through xG share automatically.

**Why:** rolling backtest on 26,423 appearances, 2024-25 onwards (higher log-lik is better):

| Model | Goals log-lik | Goal Brier | Assists log-lik | Assist Brier |
|---|---|---|---|---|
| goals/90, last 10 (raw) | −0.574 | 0.0756 | −0.644 | 0.0771 |
| xG/90 & xA/90 (shrunk) | −0.275 | 0.0680 | −0.280 | 0.0693 |
| **share model** | **−0.266** | **0.0672** | **−0.270** | **0.0682** |

*Window and k choices were within 0.005 log-lik of each other, so the exact setting matters little.*

![Finishing persistence](docs/img/nb06_finishing_persistence.png)

*Beating xG one season doesn't predict beating it the next (year-to-year correlation −0.014, 131 player-seasons). So xG share is the signal, and finishing above it is luck.*

</details>

<details>
<summary><b>07 · Defence, saves, cards &amp; bonus</b> (2026-11-23)</summary>

**Decisions**
1. **Defensive contributions:** negative binomial with home and attacking-pressure inputs, plus 2-parameter Platt recalibration on the last 365 days.
2. **Saves:** negative binomial with home and pressure inputs.
3. **Cards:** shrunk personal rates.
4. **Bonus is predicted from the match's events**, so a simulated brace earns bonus and a quiet game doesn't.
5. **Full-model design:** simulate each player-fixture 10,000 times (minutes → team goals → goals/assists → clean sheet / goals conceded → defensive actions → saves → cards → bonus), score with 2026-27 rules, and sum double gameweeks.

**Why**

| Defensive contributions | Brier | Log loss | Predicted hit rate | Actual |
|---|---|---|---|---|
| **NB + home & pressure + recalibration** | **0.0819** | **0.2609** | **12.0%** | 12.4% |
| NB + home & pressure (no recalibration) | 0.0821 | 0.2621 | 13.6% | 12.4% |
| Poisson + home & pressure | 0.0825 | 0.2636 | 12.6% | 12.4% |
| baseline: Poisson on last-10 rate | 0.0847 | 0.2703 | 12.8% | 12.4% |

*Players make ×0.96 defensive actions at home, and ×1.04 per doubling of the opponent's expected goals.*

| Other components | Model | Baseline |
|---|---|---|
| Save-points MAE | **0.560** (NB + home & pressure) | 0.567 (Poisson, no context) |
| Yellow-card Brier | **0.1108** (personal rate, shrunk) | 0.1116 (position average) |
| Bonus: correlation with actual | **0.80** (given match events) | 0.23 (bonus/90 × minutes) |

</details>

<details>
<summary><b>08 · Full model</b></summary>

**Decisions**
1. **The component model (v1) is the production model.** It is stored by `python -m fpl_engine predict` and run by the daily job.
2. **Team-specific home advantage stays off** (`team_home = False`). The rule: turn it on only if it is a significant improvement, and it isn't (top-20 picks 4.942 with it vs 4.957 without).
3. **Next steps (open):** domestic-cup minutes (European minutes done in notebook 10), a multi-gameweek horizon (3 / 5 / 10 GWs), and better haul probabilities. Recency weighting was tested in notebook 09.

**Why:** it is best on every measure (rotation-relevant players, 2024-25 onwards, 26,461 player-gameweeks):

| Model | MAE | Rank corr / GW | Top-20 picks: actual pts |
|---|---|---|---|
| **component_sim** | **2.000** | **0.455** | **4.957** |
| component_sim + team-specific home | 2.000 | 0.455 | 4.942 |
| direct_lgbm | 2.023 | 0.443 | 4.800 |
| simple_linear | 2.035 | 0.433 | 4.770 |
| season_avg | 2.129 | 0.344 | 4.378 |
| last5_avg | 2.234 | 0.319 | 4.195 |
| fpl_form | 2.328 | 0.287 | 3.916 |

*The edge over direct LightGBM is ~0.16 points per pick per gameweek, about 1.8 standard errors: suggestive, not yet conclusive. For reference, the hindsight-perfect top 20 averages ~11.0.*

![Probability calibration](docs/img/nb08_probability_calibration.png)

*P(return) is well calibrated and beats the base rate (Brier 0.122 vs 0.134). P(haul) runs slightly low (3.7% predicted vs 4.2% actual), which is an open item. 89% of outcomes fall inside the p10–p90 range against an ideal of 80%, so the ranges are a little wide.*

![Points distribution](docs/img/nb08_points_distribution.png)

*Why simulate rather than predict one number: two players' distributions can differ sharply. Calvert-Lewin (4.93 xPts) has a much fatter return/haul tail than Haaland (3.63) in this gameweek, which is exactly what P(haul) captures for captaincy.*

</details>

<details>
<summary><b>09 · Recency weighting</b> (2026-11-28)</summary>

**Question:** would the models predict better if recent seasons and matches counted more in training? Each training row gets weight `0.5^(age / half-life) × season multiplier`, normalised to mean 1. Every option was backtested in the same way as notebook 08: rotation-relevant players, 2024-25 onwards, 87 completed gameweeks, top-20 differences paired per gameweek.

**Decisions**
1. **No recency weighting across the board.** Strong recency (365-day half-life on every component, no fixed window) gave the largest top-20 nudge, but not a significant one, while its components got worse. Re-check at the end of 2026-27.
2. **The minutes model trains from 2016-17, with season weights 1 / .75 / .5 / .25** (this season, last season, two back, older). Constants: `MINUTES_TRAIN_FROM` and `MINUTES_WEIGHTS` in `fpl_engine/models/weights.py`. Live predictions now load history from 2016-17.
3. **Every other component is unchanged:** a 365-day window, unweighted, on the xG era (2022-23 onwards).
4. **Bug fix kept:** the loader only reads finished fixtures. Mid-gameweek, FPL lists players of unplayed fixtures with 0 minutes, and these had been entering training as "didn't play".

**Why: full model** (top-20 picks = actual points per pick per gameweek)

| Configuration | MAE | Rank corr / GW | Top-20 picks | vs before | SE |
|---|---|---|---|---|---|
| Strong recency everywhere, 365-day half-life | 2.012 | 0.455 | 4.957 | +0.054 | 0.033 |
| Strong recency everywhere, 180-day half-life | 2.008 | 0.454 | 4.925 | +0.022 | 0.036 |
| Before (notebook 08 model) | 1.999 | 0.456 | 4.903 | — | — |
| **Adopted:** minutes from 2016-17, season weights | **1.996** | **0.458** | 4.882 | −0.022 | 0.030 |
| Direct LightGBM (benchmark) | 2.020 | 0.445 | 4.780 | −0.124 | 0.094 |

![Full backtest](docs/img/nb09_full_backtest.png)

*No configuration moves top-20 picks by more than 1.6 standard errors. The +0.054 from strong recency is built from components that get measurably worse (goals log-likelihood z −4.2, defensive-contribution Brier z +3.7), so it is most likely noise. The adopted minutes setting gives slightly better probabilities (MAE, ranking) and the same picks.*

**Why: the minutes model wants more history, gently decayed** (rotation-relevant log loss vs the 2022-23 unweighted model, 0.7377)

![Minutes model recency variants](docs/img/nb09_minutes_recency.png)

| Variant | Change in log loss | z | GWs better |
|---|---|---|---|
| from 2016-17, 730-day half-life | −0.0018 | −2.8 | 66% |
| **from 2016-17, season weights 1 / .75 / .5 / .25** | **−0.0017** | **−2.4** | 61% |
| from 2016-17, unweighted | −0.0007 | −0.8 | 56% |
| from 2022-23, 365-day half-life | +0.0011 | +1.9 | 43% |
| from 2022-23, 180-day half-life | +0.0057 | +6.1 | 28% |

![Why more history helps](docs/img/nb09_why_more_history.png)

*Three reasons:*
- *When five substitutes became permanent in 2022-23, the share of 1–59-minute appearances jumped from 24% to 31%, then drifted to 33%. Gentle season weights let recent seasons set that level.*
- *Who plays hasn't changed: a player who started all of their last five plays 60+ minutes about 87% of the time in every season.*
- *Heavy decay throws data away: a 180-day half-life leaves the equivalent of about 41k matches, against about 161k with the adopted weights.*

*The season weights were chosen over the slightly better 730-day half-life because the difference is within noise, they are simpler to explain, and they were validated in the full backtest.*

**Other components** (z vs today's 365-day window, using actual minutes): every weighting variant made goals worse (z −3.9 to −4.8). Defensive contributions got worse without the 365-day window (z +2.3 to +4.9). Bonus and saves improved slightly under some variants, but not enough to reach the points. Assists and cards didn't change.

</details>

<details>
<summary><b>10 · European minutes</b> (2026-11-29)</summary>

**Question:** clubs in the Champions League, Europa League or Conference League rotate around midweek ties. Does telling the minutes model about European fixtures, and who played in them, predict Premier League minutes better? Every arm uses the notebook 09 training setup and the same backtest (87 completed gameweeks).

**Decisions**
1. **The production minutes model uses 8 European features** (`PRODUCTION_FEATURES` in `models/minutes.py`; built in `features/europe.py`):
   - **Club calendar** (scheduled weeks ahead, so known before the deadline): `team_in_europe`, days since the last tie and until the next, and matches in the last 14 days.
   - **Who played**: minutes in the last tie, started it, European minutes in the last 14 days, and share of the last 5 ties played. These count **only ties that kicked off before the FPL deadline**.
   - Unit tests cover both rules.
2. **European data is loaded into Supabase and synced daily.** `sync-europe` is part of `daily`. It stores finished and upcoming ties plus player minutes in `raw.provider_records`. Live predictions build the features from there, and the model version is `component-v2`.
3. **The European data starts in 2021-22** (PitchAPI has nothing earlier). Before that the features are *missing*, not zero.
4. **No separate era flag.** Missing-before-2021-22 also tells the model a row's era (before or after five substitutes). The experiment controlled for this with a flag-only model, which on its own doesn't help the full model (top-20 −0.013), so it isn't added.
5. **FA Cup and Carabao Cup come next**, once a data source is chosen, because European minutes proved valuable.

**Why: the minutes model sees midweek rotation coming**

![Midweek rotation](docs/img/nb10_midweek_rotation.png)

*When a club played in Europe in the 4 days before a PL match, rotation-relevant players who weren't used midweek played 60+ minutes only 42% of the time. The old model said 50% and the new one says 45%. Players who played 60+ midweek are rested a little more often than the old model thought (actual 62%, old 66%, new 64%).*

![Minutes log loss by slice](docs/img/nb10_minutes_by_slice.png)

| Rotation-relevant, vs the era-flag control | Change in minutes log loss | z | GWs better |
|---|---|---|---|
| All | −0.0053 | −5.0 | 71% |
| Clubs in Europe | −0.0101 | −4.3 | 68% |
| … European tie ≤4 days before the PL match | **−0.0329** | **−5.9** | 79% |
| … European tie ≤4 days after | −0.0237 | −2.0 | 48% |
| Clubs not in Europe | −0.0021 | −3.6 | 70% |

*Most of the gain comes from knowing who played midweek; the calendar alone isn't significant at clubs in Europe. The small gain at clubs not in Europe most likely comes from knowing a club isn't in Europe, which is known before the season. For scale, notebook 09's best training change was worth 0.0017.*

**Why: full model** (rotation-relevant players, top-20 differences paired per gameweek)

| Model | MAE | Rank corr / GW | Top-20 picks | vs before | SE |
|---|---|---|---|---|---|
| **Adopted: with European features** | **1.995** | **0.462** | **4.914** | +0.033 | 0.034 |
| Before (notebook 09 model) | 1.995 | 0.458 | 4.882 | — | — |
| Era-flag control | 1.998 | 0.458 | 4.868 | −0.013 | 0.026 |

*Rank correlation is the best of any model so far, and its gain is significant (+0.004, z 3.6). The top-20 gain is within noise: the top 20 is mostly nailed-on starters whose minutes barely move. For players whose club played Europe in the previous 4 days, points MAE drops from 2.200 to 2.165.*

*Confirmation: a backtest of the production default (`ComponentModel()` on features built from Supabase) reproduces the adopted model exactly (MAE 1.995, rank correlation 0.462, top-20 4.914).*

</details>

<details>
<summary><b>11 · Attacking shares</b> (2026-12-28)</summary>

**Question:** in GW18, De Cuyper (an attacking full-back) was predicted 3.32 xPts against 3.74 for teammate Vušković, despite much better xG and xA. Is the attacking share model too conservative for attacking defenders? Would a longer window, a player-specific prior, or an assist-skill term for set-piece takers help? And should the minutes model lean more on recent games? Every arm uses the same rolling backtest (92 completed gameweeks).

**Why the GW18 gap exists:** Vušković earns +0.83 xPts more from defensive contributions (9.5 actions per 90 vs 3.2; reached 10 in 6 of 17 games, De Cuyper in 0 of 17) and +0.15 from appearance points (P(60+) 0.886 vs 0.785). De Cuyper earns more from goals (+0.21), assists (+0.33) and bonus (+0.09). The clean-sheet chance is the same (0.267).

**Decisions**
1. **Defenders' goal and assist shares use a 20-match exponentially weighted window (`ewm20`); other positions keep `ewm5`.** Set by `AttackingConfig.window_by_position = {"DEF": "ewm20"}` in `models/attacking.py`. Model version `component-v3`.
   - This doesn't improve the picks. It is adopted because it removes a measured bias in the xPts users see, at no cost to ranking or picks.
   - Attacking defenders (xG + xA at least 15% of the team's) were under-predicted by about 24%.
2. **No longer window for everyone.** It hurts midfield ranking (z −4.1): midfielders' roles change too quickly for a 20-match memory.
3. **No shrinkage toward the player's own longer-run share.** It over-corrects attacking defenders (actual ÷ predicted 0.92 / 0.90) and makes assists worse match by match.
4. **No assist-skill multiplier, including for set-piece takers.** Beating xA persists only weakly, not at all for defenders, and no more for set-piece takers. It has no effect on the full model.
5. **No change to the minutes model.** It is well calibrated for regular starters, and its per-player inputs only look back over the last 1–10 matches. The recency re-check stays scheduled for the end of 2026-27.

**Why: attacking defenders were under-predicted** (actual ÷ predicted, backtest appearances)

![Attacking calibration](docs/img/nb11_attacking_calibration.png)

| Group | Window | Goals | Assists |
|---|---|---|---|
| Attacking defenders (57 players, 554 appearances) | ewm5 (before) | 1.235 | 1.245 |
| | **ewm20 (adopted)** | **1.02** | **0.99** |
| | player prior | 0.92 | 0.90 |
| All defenders | ewm5 (before) | 0.904 | 0.993 |
| Midfielders | ewm5 | 0.970 | 0.971 |
| Forwards | ewm5 | 0.994 | 0.985 |

*The evidence is borderline: 34 goals against 27.5 predicted, and 55 assists against 44.2 (combined z ≈ 2.0). Match by match, the log-likelihood for attacking defenders doesn't change significantly under any variant, so the case rests on calibration.*

**Why: over-performance doesn't persist** (correlation with the next season, per 90, player-seasons with 900+ minutes)

![Over-performance persistence](docs/img/nb11_overperformance_persistence.png)

| Group | Pairs | Goals − xG | Assists − xA |
|---|---|---|---|
| All | 719 | 0.058 | 0.216 |
| Defenders | 273 | −0.052 | 0.042 |
| Midfielders | 322 | 0.051 | 0.139 |
| Forwards | 63 | 0.098 | 0.221 |
| Set-piece takers | 117 | −0.008 | 0.132 |
| Not set-piece takers | 602 | 0.064 | 0.239 |

**Why: the minutes model is fine for regulars** (started all of the last 5)

![Minutes for regular starters](docs/img/nb11_minutes_regulars.png)

| Avg minutes over last 5 | Rows | Predicted 60+ | Actual 60+ |
|---|---|---|---|
| <70 | 51 | 0.602 | 0.471 |
| 70–75 | 151 | 0.687 | 0.675 |
| 75–80 | 447 | 0.746 | 0.740 |
| 80–85 | 1,210 | 0.798 | 0.815 |
| 85–90 | 7,074 | 0.890 | 0.891 |

*De Cuyper's P(60+) of 0.785 is what history says for a player averaging 75–85 minutes. Vušković has no Premier League minutes before 2026-27, and the minutes features only look at the last 1–10 matches, so weighting recent seasons more wouldn't change either prediction.*

**Why: full model** (rotation-relevant players, differences vs the notebook 06 window paired per gameweek)

![Full backtest](docs/img/nb11_full_backtest.png)

| Variant | Top-20 picks | z | Rank corr | z | MAE |
|---|---|---|---|---|---|
| **Defenders ewm20 (adopted)** | **+0.0005** | **0.0** | **0.0000** | — | +0.0006 |
| Everyone ewm20 | +0.011 | 0.3 | −0.0025 | −3.4 | +0.0050 |
| Everyone ewm10 | +0.014 | 0.4 | −0.0008 | −2.0 | +0.0008 |
| Everyone ewm20 + assist skill | +0.047 | 1.0 | −0.0023 | −3.3 | +0.0043 |
| Assist skill only | −0.005 | — | 0.0000 | — | −0.0005 |
| Defenders ewm20 + assist skill | −0.014 | −0.5 | +0.0001 | — | +0.0001 |

*The before model scores MAE 1.994, rank correlation 0.460 and top-20 4.918 on these 92 gameweeks. The defenders-only window costs nothing because the defenders it promotes are rarely top-20 picks. Its MAE rises by 0.0006, which is expected: MAE rewards predicting the typical 1–2 points rather than the average.*

*GW18 again: De Cuyper rises from 3.32 to 3.43 xPts (22nd → 17th among defenders) and Vušković from 3.74 to 3.77. Vušković stays ahead because of defensive contributions and minutes.*

*Confirmation: a backtest of the production default (`ComponentModel()` with no options) reproduces the adopted variant exactly (largest xPts difference 0.0; MAE 1.995, rank correlation 0.460, top-20 4.919 on 92 gameweeks).*

</details>

## Tests

```bash
.venv/bin/python -m pytest -q
```
