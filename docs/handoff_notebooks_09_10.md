# Handoff: notebooks 09 (recency weighting) and 10 (European minutes): completed

First paused 2026-11-28 ~15:50; **paused again ~17:30 (second session)**. Branch: `recency-weighting` (pushed;
PR #8 merged an earlier WIP state into `main`, and `origin/main` has since been merged back into the branch).
A new Claude session should read this file in full, start with **Status at the second pause** just below, and use
the older sections for background.

## Current status (2026-11-29): notebooks 09 and 10 are DONE (read this first)

Both notebooks are decided by the user, implemented, recorded (end of notebooks 08/09/10 and README Decision log),
and in a pull request from `recency-weighting` to `main` for the user to merge. **Nothing on 09/10 is pending
except the merge.** The older sections below are background only.

**What is now in production**
- Minutes model trains from 2016-17 with season weights 1/.75/.5/.25 (`MINUTES_TRAIN_FROM`, `MINUTES_WEIGHTS` in
  `models/weights.py`) and uses `PRODUCTION_FEATURES` = base features + 8 European features (`models/minutes.py`,
  `features/europe.py`). Other components unchanged (365-day window, unweighted, from 2022-23).
- `live.py` loads history from 2016-17 and adds European features (`models.dataset.add_europe`); `MODEL_VERSION`
  is `component-v2`. A live dry run (GW13 2026-27, `write=False`) worked.
- European data (UCL/UEL/UECL ties of PL clubs, 2021-22 onwards, including upcoming ties and player minutes) is in
  Supabase `raw.provider_records` (`euro_match`, `euro_match_players`), loaded with the user's OK; the
  `sync-europe` CLI command exists and `daily` runs it. PitchAPI has no European data before 2021-22; the features
  are NaN there. Warehouse-built features are identical to the experiment's.
- `load_base` only reads finished fixtures (mid-gameweek 0-minute bug fix).

**Key results** (87 completed GWs, rotation-relevant): production v2 has rank corr 0.462 (vs 0.458, z 3.6),
top-20 4.914 (+0.033, SE 0.034, not significant), MAE 1.995. Minutes log loss after a midweek European tie
−0.033 (z −5.9) vs an era-flag control.

**Open follow-ups (in the user's order)**
1. **Domestic cups (FA Cup, Carabao Cup):** the user is finding a data source. Then a notebook 10b with the same
   design as notebook 10 (features NaN where uncovered, era/coverage control, paired backtest vs `component-v2`).
2. **Multi-gameweek predictions** (3 / 5 / 10 GWs) for transfer planning.
3. **Better haul probabilities** (P(haul) runs slightly low: 3.7% predicted vs 4.2% actual, notebook 08).
4. **Re-check strong recency (`all_hl365`) at the end of 2026-27** (the user's hypothesis; notebook 09):
   rebuild the frame (`scripts/build_frames.py`), then `scripts/recency_experiment.py full all_hl365 current`.

**Gotchas for experiments**
- Backtests of the production `ComponentModel` need `BacktestConfig(first_train_season="2016-17")` and a frame
  with European features (`data/frames/model_frame_2016-17_europe.parquet`, built by
  `scripts/europe_experiment.py features`). Exclude unfinished gameweeks from evaluation (`core.gameweeks.finished`).
- Model decisions must be logged in the README Decision log with charts (`docs/img/nbNN_*.png`).
- Never print `.env`; ask before writing new data sources to Supabase.

## Status in the third session (read this first; 2026-11-28/29)

**Notebook 09 is decided and implemented** (commit 93dc553). The user decided: no recency weighting across the
board (re-check `all_hl365` at the end of 2026-27); the minutes model trains from 2016-17 with season weights
1/.75/.5/.25 (`MINUTES_TRAIN_FROM`, `MINUTES_WEIGHTS` in `models/weights.py`, now the `ComponentModel` default, and
`live.py` loads history from 2016-17); other components unchanged; loader fix kept. The confirmation backtest
(`recency_full_production.parquet`) reproduces the adopted config exactly (MAE 1.9958, top-20 4.8816). Decision
records are in notebooks 08 and 09 and the README.

**Notebook 10 in progress**
- PitchAPI European data exists **only from 2021-22** (0 matches for any club before; checked at the API). Local
  top-up for 2021-22 and 2026-27 is in `data/europe/*.json`; nothing has been written to Supabase.
- `features/europe.py` fixed: tz-aware datetime arithmetic, the `itertuples` `_row` bug, and features are **NaN in
  seasons with no European data** (not 0). `tests/test_europe_features.py` covers the deadline rule and coverage.
- `scripts/europe_experiment.py` now has `minutes` and `full` stages. Variants: production, `control_era` (production
  features + `eu_covered` flag), europe_schedule, europe_player, europe_all.
- **Important confound found:** NaN-before-2021-22 acts as an era flag (old vs new substitution patterns). The era
  flag alone improves minutes log loss by 0.0012, so European variants must be compared against `control_era`.
- Minutes screen vs `control_era` (rotation-relevant, 87 GWs, paired per GW): europe_all −0.0053 (z −5.0);
  at clubs in Europe −0.0101 (z −4.3); European tie ≤4 days before kickoff −0.0329 (z −5.9, 79% of GWs better);
  europe_player close behind; schedule-only not significant at clubs in Europe. Clubs not in Europe also gain −0.002
  (z −3.6), most likely from knowing a club *isn't* in Europe; flag it honestly.
- Running/next: full backtests `europe_full_{europe_all,control_era,europe_player}.parquet` (compare with
  `recency_full_production.parquet`), then write `notebooks/10_european_minutes.ipynb` (slice analysis in the
  scratchpad script `eu_slices.py`, logic reproduced in the notebook), present to the user, and **wait for decisions**.
  If adopted: European features in the production minutes model, a `sync-europe` CLI + daily job, live wiring for
  upcoming rows, and Supabase writes only with the user's OK. Then open the PR (notebooks 08/09/10).

## Status at the second pause

**Done in the second session**
1. Branch synced (`origin/main` merged in).
2. **Bug found and fixed in production code:** during a gameweek, FPL lists every player of a not-yet-played fixture
   with **0 minutes**, and `load_base` took those as "didn't play". 2026-27 GW12 was in progress, so 92% of its
   rotation-relevant rows looked like non-appearances. Fix: `fpl_engine/features/build.py` `BASE_SQL` now keeps only
   `(f.finished OR f.finished_provisional)` fixtures. Impact: (a) live `predict` run mid-gameweek trained on fake zeros;
   now fixed; (b) backtests: GW12 was only ever a test gameweek, so the notebook simply **excludes unfinished
   gameweeks from evaluation** (`INCOMPLETE`, read from `core.gameweeks.finished`). **No re-runs are needed for this.**
   The cached frame `data/frames/model_frame_2016-17.parquet` still has GW12's zero rows; that's harmless with the
   exclusion, and a rebuild (`scripts/build_frames.py`) would drop them.
3. **Sanity check passed** (GW12 excluded, 87 completed gameweeks): `current` component MAE 1.999, rank corr 0.456,
   top-20 picks 4.903 (notebook 08: 2.000 / 0.455 / 4.957); `direct` 2.020 / 0.445 / 4.780 (notebook 08: 2.023 / 0.443 /
   4.800). The leak fix worked. Top-20 SE vs direct is ~0.09, so the small gaps are noise.
4. Re-ran the direct benchmarks (leak fixed): **`direct`, `direct_hl365`, `direct_from2016_seasons` are done**
   (`data/backtests/recency_full_direct*.parquet`).
5. `tests/test_weights.py` added (5 tests, passing; 30 tests in total).
6. **`notebooks/09_recency_weighting.ipynb` drafted, not yet executed.** It has sections 1–5 (weights; minutes
   model with paired SEs and a chart; why strong recency hurts, with 3 panels; other components with z-scores; full
   backtest table and chart; the GW12 bug), loads everything from `data/backtests/`, and skips any full config whose
   parquet is missing. Its final "✅ Decisions for you" cell is a placeholder to fill in once the results are known.

**All full backtests are done** (`data/backtests/recency_full_*.parquet`; nothing needs re-running).
Rotation-relevant, GW12 excluded, 87 gameweeks; top-20 difference vs `current` is paired per gameweek:

| Config | MAE | Rank corr / GW | Top-20 picks | vs current | SE |
|---|---|---|---|---|---|
| component_all_hl365 | 2.012 | 0.455 | 4.957 | +0.054 | 0.033 |
| component_all_hl180 | 2.008 | 0.454 | 4.925 | +0.022 | 0.036 |
| component_best_combo | **1.995** | **0.459** | 4.905 | +0.002 | 0.037 |
| **component_sim (current)** | 1.999 | 0.456 | 4.903 | — | — |
| component_minutes2016_seasons | 1.996 | 0.458 | 4.882 | −0.022 | 0.030 |
| direct_lgbm_hl365 | 2.023 | 0.440 | 4.836 | −0.067 | 0.084 |
| direct_lgbm_from2016_seasons | 2.022 | 0.446 | 4.788 | −0.116 | 0.081 |
| direct_lgbm | 2.020 | 0.445 | 4.780 | −0.124 | 0.094 |

**Reading (for the notebook's conclusion):** no configuration changes top-20 picks by more than ~1.6 SE.
Strong recency everywhere (`all_hl365`) gives the biggest top-20 nudge (+0.05) but the worst MAE, and it makes goals
and defensive-contribution predictions significantly worse at component level, so its top-20 gain is most likely
noise. The gentle minutes setting (`minutes2016_seasons`, `best_combo`) improves MAE, rank correlation and minutes
log loss slightly, with top-20 unchanged. Honest conclusion: **recency weighting is not a material improvement;
today's windows already capture it.** The defensible small change is the gentle minutes setting (better probabilities,
same picks), or keeping everything as it is. Present `all_hl365` fairly, since it's the user's hypothesis: a
possible small top-20 effect, not significant, worth re-checking as more 2026-27 gameweeks are played.

**Results with GW12 excluded (use these, not the older tables below)**
- Minutes model, rotation-relevant log loss vs current (0.7377): from2016_hl730 −0.0018 (z −2.8, 66% of GWs better);
  from2016_hl1095 −0.0017 (z −2.4); from2016 season weights (1, .75, .5, .25) −0.0017 (z −2.4); from2016 unweighted
  −0.0007 (z −0.8); from2022_hl365 +0.0011 (z +1.9); from2022_hl180 +0.0057 (z +6.1); from2016_hl180 +0.0059 (z +5.8).
  So **gentle decay on more history helps a little; strong recency clearly hurts.**
- Why: in 2022-23 (five subs) the share of 1–59-minute appearances jumped 24% → 31%, then drifted to ~33%. But
  P(60+ | started all of the last 5) is ~87% in every season. Effective training matches at the start of 2025-26:
  from 2016 with season weights ~161k; from 2022 unweighted ~84k; hl180 ~41k.
- Other components (z vs current; for log-lik negative z = worse): **every weighting variant is significantly worse
  for goals** (z −3.9 to −4.8); defensive contributions are worse without the 365-day window (all_*: z +2.3 to +4.9),
  and no different with weights inside it; bonus improves slightly with any half-life (z −1.7 to −3.2); saves improve
  slightly using all data (z ~−2); assists and cards don't change. **The current 365-day windows are already about
  right.**

**Next steps (second session onwards)**
1. ~~Run the missing full configs~~: all done.
2. Sanity-check each run (top-20 for `current` ≈ 4.90 with GW12 excluded).
3. Execute the notebook (from `notebooks/`):
   `../.venv/Scripts/python -m jupyter nbconvert --to notebook --execute --inplace 09_recency_weighting.ipynb --ExecutePreprocessor.timeout=900`.
   Check every chart and table, then fill in the "✅ Decisions for you" cell with a plain-language conclusion and a
   recommendation. Likely recommendation, if the full backtest agrees: train the **minutes model from 2016-17 with
   gentle decay** (season weights 1 / .75 / .5 / .25, or a 730-day half-life); keep every other component as it is;
   don't adopt strong recency weighting; keep the `load_base` bug fix regardless.
4. Give the user a plain-language summary with the key numbers and the decisions with a recommendation. **Wait for
   their decisions** before changing production defaults. Then continue with notebook 10 as described in the older
   "Next steps" below (step 5 onwards).

## What the user asked for

1. **Notebook 09:** does weighting recent training data more improve the models? The user strongly believes it
   does ("recent seasons and games should count more"), but wants a fair test, not a confirmation.
2. **Notebook 10:** do midweek European minutes (UCL / UEL / UECL) improve the minutes model, especially for
   rotation-relevant players? FA Cup and Carabao Cup are deferred, because PitchAPI doesn't cover them. If European
   minutes show real value in the minutes model or any other model, consider adding a domestic-cup source
   (e.g. API-Football).
3. For each notebook: summarise the findings in plain language with the key numbers, list the decisions with a
   recommendation, then **wait for the user's decisions**. After that, implement them, record them at the end of
   each notebook, and commit and push to a new PR. Remaining follow-ups after 09/10: multi-gameweek predictions
   (3/5/10 GWs) and better haul probabilities.
4. **Standing rule:** every model decision, with the analytics or charts behind it, goes into README.md's
   *Decision log*, with charts saved as `docs/img/nbNN_<what>.png`.

### Notebook 08 decisions, given by the user (still to be recorded)

1. Adopt the component model as the production model.
2. Keep team-specific home advantage on **only if it's significant**. The notebook 08 re-test showed no gain
   (top-20 picks: 4.942 with it vs 4.957 without), so it stays **off**. Record both decisions at the end of
   notebook 08 and in the README in the same PR as 09/10.

## Environment

- `.env` holds `DATABASE_URL` (Supabase session pooler) and `PITCHAPI_API_KEY`. It is git-ignored; never print it.
- `.venv/` with `requirements.txt` installed (Python 3.14, pandas 3.1, lightgbm 4.7). All 25 tests pass.
- Docker is not installed, so there's no local Postgres.
- **Database rule from the user:** test new European data in a separate store first (local JSON / parquet under
  `data/`); add it to Supabase only if it shows incremental value. So far Supabase has only been **read**.

## Code added on this branch

| File | What |
|---|---|
| `fpl_engine/models/weights.py` | `RecencyWeights(half_life_days, season_multipliers)`: callable `sample_weight` hook, normalised to mean 1 |
| `models/minutes.py`, `direct.py`, `attacking.py`, `defensive.py`, `simulate.py` | Every component accepts `sample_weight`. `ComponentModel` gains `train_from`, `minutes_train_from`, `calib_days` (None = no 365-day window) and `name`. `DirectLGBM` gains `train_from` and `name`. **Defaults reproduce production exactly.** |
| `scripts/build_frames.py` | Caches the modelling frame from 2016-17 to `data/frames/model_frame_2016-17.parquet` (~40 s) |
| `scripts/recency_experiment.py` | Notebook 09: `minutes` and `others` component screens, plus `full NAME...` full simulation backtests |
| `fpl_engine/sources/pitchapi_europe.py` | Fetches UCL/UEL/UECL matches of PL clubs (finished + scheduled) and player stats; `sync_season` for production |
| `fpl_engine/features/europe.py` | `load()` (database + local JSON) and `add_europe_features()` (8 leak-free features, see the module docstring) |
| `scripts/europe_experiment.py` | Notebook 10: `fetch` (local top-up, no DB writes) and `features`. The `minutes` / `full` stages are **not written yet**: they wait for the notebook 09 decision, so both arms use the chosen training setup |

Not yet written: `notebooks/09_recency_weighting.ipynb`, `notebooks/10_european_minutes.ipynb`, and the
`sync-europe` CLI / daily job / live-prediction wiring (only if notebook 10 is adopted).

## Results so far (notebook 09)

All results use the same protocol as notebook 08: evaluate 2024-25 onwards, retrain every 5 gameweeks. Results files
are in `data/backtests/`, which is git-ignored and **only on the user's computer**. If they're missing, re-run the
commands below.

### Stage 1a: minutes model (rotation-relevant rows; log loss, lower is better)

Paired per-gameweek differences vs current; "SE" is the standard error of the mean difference.

| Variant | Log loss | vs current | SE | GWs better |
|---|---|---|---|---|
| 2016-17 onwards, season weights (1, .75, .5, .25) | 0.7498 | −0.0024 | 0.0010 | 61% |
| 2016-17 onwards, half-life 1095d | 0.7499 | −0.0023 | 0.0009 | 65% |
| 2016-17 onwards, half-life 730d | 0.7502 | −0.0020 | 0.0007 | 66% |
| 2016-17 onwards, unweighted | 0.7504 | −0.0018 | 0.0014 | 57% |
| 2016-17 onwards, season weights (1, .5, .25, .1) | 0.7512 | −0.0009 | 0.0009 | 52% |
| **current: 2022-23 onwards, unweighted** | 0.7522 | — | — | — |
| 2022-23 onwards, half-life 730d | 0.7527 | +0.0005 | 0.0005 | 52% |
| 2016-17 onwards, half-life 365d | 0.7528 | +0.0006 | 0.0007 | 47% |
| 2022-23 onwards, half-life 365d | 0.7537 | +0.0015 | 0.0007 | 42% |
| 2022-23 onwards, half-life 180d | 0.7590 | +0.0068 | 0.0014 | 27% |
| 2016-17 onwards, half-life 180d | 0.7592 | +0.0070 | 0.0015 | 30% |

**Reading:** strong recency weighting **hurts** the minutes model. More history with *gentle* decay helps slightly
(~0.3% log loss, 2–3 SE). The user's hypothesis holds only in a mild form. Note that this baseline (0.7522) differs
from notebook 04's 0.7413 because the evaluation now runs further into 2026-27 and features are built from 2016-17;
compare only within this table.

### Stage 1b: other components (players who played, evaluated at actual minutes and events)

| Variant | Goals LL | Assists LL | DC Brier | Bonus MAE | Save-pts MAE | Card Brier |
|---|---|---|---|---|---|---|
| **current: last-365-day window, unweighted** | **−0.2659** | −0.2698 | **0.0818** | 0.1693 | 0.5588 | 0.1107 |
| window 365 + half-life 180d | −0.2661 | **−0.2697** | 0.0819 | **0.1685** | 0.5585 | 0.1107 |
| window 365 + half-life 90d | −0.2662 | −0.2697 | 0.0819 | 0.1689 | 0.5588 | 0.1108 |
| all since 2022-23, half-life 180d | −0.2662 | −0.2697 | 0.0819 | 0.1685 | 0.5578 | 0.1108 |
| all since 2022-23, half-life 365d | −0.2662 | −0.2698 | 0.0820 | 0.1686 | 0.5574 | 0.1108 |
| all since 2022-23, half-life 730d | −0.2664 | −0.2700 | 0.0821 | 0.1687 | 0.5573 | 0.1108 |
| all since 2022-23, unweighted | −0.2666 | −0.2703 | 0.0823 | 0.1693 | **0.5572** | 0.1107 |

**Reading:** the existing 365-day calibration window already captures almost all the recency benefit. Extra
weighting changes bonus by about 0.5% and everything else in the 4th decimal. Paired SEs still need computing in
the notebook.

### Stage 2: full simulation backtests (top-20 picks metric)

`full_configs()` in `scripts/recency_experiment.py`:
`current`, `minutes_from2016_seasons`, `minutes_from2016_hl730`, `best_combo`, `all_hl365`, `all_hl180`,
`direct`, `direct_hl365`, `direct_from2016_seasons`.

**Done: `current`** (14 min; component configs take ~14 min each, direct ones ~3 min). Each config saves
`data/backtests/recency_full_<name>.parquet`. Rotation-relevant, 88 gameweeks:

| Run | MAE | Rank corr / GW | Top-20 picks |
|---|---|---|---|
| notebook 08 (87 GWs) | 2.000 | 0.455 | 4.957 |
| **`current` here (88 GWs)** | **2.004** | **0.452** | **4.848** |

These are consistent (no leak). Top-20 picks is ~0.1 lower because there's one more gameweek and features are built
from 2016-17 history. **Compare every notebook 09 config with this `current` run (same data), not with notebook 08's
numbers.**

**Leak found and fixed. The direct LightGBM results must be re-run.** The first cached frame included
`team_goals` / `opp_goals` (realised match scores, added by `add_match_scores`). `DirectLGBM` uses every numeric
non-target column, so it saw the results: top-20 picks rose to an impossible 7.1, against 4.8 in notebook 08. Fixes:
`build_frames.py` no longer adds them, and `direct.EXCLUDE` now lists them as a guard. The leaky direct results were
deleted. The cached frame still contains the two columns, but nothing reads them now (the minutes model uses a fixed
feature list, and the other components and the stage-1 screens never use them), so the stage-1 results and the
`current` run are valid. Rebuilding the frame is optional (`scripts/build_frames.py`, ~40 s). **Sanity check for
every new full run:** top-20 picks for `current` should be close to notebook 08's ~4.96, and direct LightGBM close to
~4.80.

## Notebook 10 so far

- PitchAPI covers UCL / UEL / UECL from 2021-22, but has **no FA Cup or EFL Cup**.
- **Supabase already holds European data**, loaded by the lost earlier attempt on 2026-11-23: `raw.provider_records`
  entities `euro_match` (380 finished matches of PL clubs, 2022-23 → 2026-11-05, `parent_id` = UCL/UEL/UECL) and
  `euro_match_players` (380). 99.7% of PL-club players' appearances link to FPL ids via `core.player_source_ids`.
  Missing: ties after 2026-11-05 and scheduled (upcoming) ties. `europe_experiment.py fetch` tops those up into
  `data/europe/europe_2026-27.json` **without writing to the database**.

## Next steps

1. Check `data/backtests/` for `recency_full_current.parquet` (finished before the pause); re-run `full current` only if it's missing.
2. Run the remaining full configs, one or two at a time (the direct ones are quick):
   ```bash
   .venv/Scripts/python scripts/recency_experiment.py full direct direct_hl365 direct_from2016_seasons
   .venv/Scripts/python scripts/recency_experiment.py full minutes_from2016_seasons best_combo all_hl365 all_hl180
   ```
   (`minutes_from2016_hl730` is optional.) Then compute top-20 picks, MAE, rank correlation and calibration per
   config, plus paired per-gameweek differences vs `current` with SE, like notebook 08 cell 4.
3. Write `notebooks/09_recency_weighting.ipynb` in the style of notebooks 04–08: it loads the results from
   `data/backtests/`, explains in plain language, shows charts (log loss vs half-life; top-20 by config with
   error bars) and ends with "✅ Decisions for you" and a recommendation. Expected recommendation, if the full
   backtest agrees: train the minutes model from 2016-17 with gentle decay; leave the other components as they are.
4. Present the notebook 09 summary to the user and **wait for decisions**.
5. Then notebook 10: `europe_experiment.py fetch`, then `features`; add a `minutes` stage (base features vs
   + European features vs schedule-only, using notebook 09's chosen training setup), focusing on rotation-relevant
   players at clubs in Europe and fixtures within ±4 days of a tie; then a full backtest. Write the notebook,
   present it, wait for decisions.
6. After the decisions: implement them (if European features are adopted: `sync-europe` CLI + daily job, Supabase
   write after the user's OK, live predictions in `live.py`), record the decisions at the end of notebooks 08/09/10
   and in the README Decision log with charts, re-run the full backtest to confirm the top-20 gain, then commit,
   push and open a PR.

## How to resume

```bash
cd "FPL Prediction Model + UI"
git fetch && git switch recency-weighting && git pull
# if .venv is missing: python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt
# if data/frames is missing: .venv/Scripts/python scripts/build_frames.py --since 2016-17
# if the stage-1 results are missing: .venv/Scripts/python scripts/recency_experiment.py components   (~1 h)
```
