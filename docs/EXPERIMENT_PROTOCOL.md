# Experiment protocol v1 (frozen before the long runs)

This file is the human-readable side of `protocol/protocol-v1.json`. Every number in the dissertation's results chapter must come from a run of this protocol, tagged `protocol-v1`, on a clean git tree.

```bash
python scripts/run_protocol.py --list      # runs, estimates, what is done
python scripts/run_protocol.py --dry-run   # exact commands
python scripts/run_protocol.py             # run (resumable; skips finished runs)
```

## Decisions (advisor-facing; changing any of them means a new protocol version)

<!-- trace: parameters -->

| # | Decision | Choice |
|---|---|---|
| 1 | Primary voltage criterion | PRODIST Module 8; EN 50160 as the European contrast |
| 2 | Main data case | SimBench grids with **their own per-load profiles** (network and data from one source, no transfer) |
| 3 | Load model | Per-load profiles on SimBench (data as published); **aggregated load is the sensitivity** (group E). London: aggregated households |
| 4 | Existing PV | Removed (capacity on an empty grid, comparable across networks) |
| 5 | Snapshot operating point | Literature point (load ×0.25) for the panel (groups A–C); **series-derived point** (max PV, min load; per-load state) for the same-data comparison (group D) |
| 6 | Stochastic | α = 0.10, 60 scenarios (≥ 36 needed for the distribution-free CI of p10), adoption 30–100 % of load buses |
| 7 | Compliance window | Every 168-h window must comply (eventual measurement). PRODIST permanent measurement uses the monthly mean of the windows (item 26.6), which is less strict; the per-window capacities are stored so the monthly-mean variant can be computed afterwards |

## PRODIST verification status (rev. 13, REN 956/2021)

<!-- trace: parameters -->

| Element | Status |
|---|---|
| 1008 readings of 10 min (item 26.2) | Verified |
| DRP ≤ 3 %, DRC ≤ 0.5 % (item 28) | Verified |
| nlp, nlc = worst phase (item 26.5) | Verified (balanced model: phases equal) |
| Adequate band 202–231 V for 220/127 V (Table 4) | Verified |
| Precarious/critical edges 191 V and 233 V | Secondary sources only; check Annex 8.A, Table 4, before citing |
| Unbalance: FD95 % ≤ 3 % below 2.3 kV (Table 3) | Verified |

## Groups

<!-- trace: parameters -->

| Group | Runs | Content | Estimate |
|---|---|---|---|
| A | 14 | Deterministic panel, 7 networks × {PRODIST, EN 50160} | ~15 min |
| B | 8 | IEEE European LV (UK), unbalanced vs balanced-equivalent, source 1.05 / 1.00 pu | ~10 min |
| C | 8 | Stochastic (PRODIST) on 6 networks + UK feeder in both phase models | ~30 min |
| D | 9 | **Main case**: 3 SimBench grids × annual window (2016-01-04 + 357 d) × {τ = 0 with deterministic and stochastic at the series point, PRODIST DRP/DRC, EN 50160 weekly} | ~6 h |
| E | 6 | Sensitivities on SimBench, annual DRP/DRC: hourly blocks (E3) and aggregated load | ~4 h |
| F | 4 | London secondary case (LCL 2013 + `uk_pv` 2018, 28 days): E1, τ = 0, hourly, EN 50160 weekly | ~30 min |

Total about 11 h. Estimates come from measured runs (one SimBench week ≈ 40 s); the first annual run should confirm them.

**SimBench resolution.** SimBench profiles are 15-min: the PRODIST fractions (3 %, 0.5 %) are applied to 15-min readings (672 per week, allowances 20 and 3). This is recorded as `resolution_matches_criterion = false` in every such result.

## What each result records

`params.run_label = protocol-v1/<run>`, plus the following fields:

- the git commit and dirty flag;
- the series source and manifest hash;
- the block-average resolution;
- the phase model;
- the existing-PV policy.

The dbt mart exposes all of them (`series_source`, `series_block_average_min`, `phase_model`, `existing_pv`, `run_label`), so different variants never overwrite each other in the dashboards.

## Out of scope for v1 (declared)

- QSTS on three-phase networks (the UK feeder ships snapshots only).
- Weather-year replicates for London (E2): `uk_pv` 5-min data start in 2018 and LCL ends in Feb 2014; it needs a full-year download per PV year.
- Tap control (C8): delimitation; MV/LV distribution transformers usually have off-load taps. Protocol v3, group H, measures how much a capacity depends on the fixed source voltage.
- Inverter power factor other than unity: protocol v3, group G.
- Independent power-flow cross-check against OpenDSS (a solver check, not a validation against measurements): done for the six single-source panel networks, see [`VALIDATION.md`](VALIDATION.md).

## Protocol v3: sensitivity addendum (Phase 8.1)

`protocol/protocol-v3.json` is written by `scripts/build_sensitivity_protocol.py` from protocol v2. It does not repeat any base run: each of its 70 runs changes **one** assumption of a v2 run and names that run (`baseline`) and the factor (`factor`). Results go to `data/protocol-v3`.

<!-- trace: parameters -->

| Group | Runs | Factor | Levels | Base runs |
|---|---|---|---|---|
| G | 17 | PV power factor (inductive, inverter rated S = P / pf) | 0.95, 0.92 on the deterministic panel; 0.92 on the annual DRP/DRC of the three SimBench grids | A (PRODIST), D (DRP/DRC) |
| H | 34 | Source voltage (fixed tap) | 0.98, 1.00, 1.02, 1.04 pu on the deterministic panel; 0.98 and 1.02 on the annual DRP/DRC | A (PRODIST), D (DRP/DRC) |
| I | 7 | Temporal resolution | 30-min blocks on SimBench (hourly is group E); London from **5-minute** data: 10 min (reference), 15, 30, 60 | D (DRP/DRC); the London 10-min run |
| J | 12 | Adoption model | adoption 0.1–0.4 and 0.7–1.0; 200 scenarios at the base range | C |

About 2.3 h. The London runs need `data/series/london_2018_06_5min.parquet` (`make series-london-5min`); without it they are skipped and reported as missing.

**Why 5-minute data for the resolution curve.** A 10-minute criterion cannot be evaluated exactly on 15-minute data, which is what the main case does (recorded as `resolution_matches_criterion = false`). The London PV is measured every 5 minutes, so the same series can be averaged over 10, 15, 30 and 60 minutes and the bias b(w) measured against the criterion's own reading length. b(15) is the order of magnitude of the error of the main case; it is not applied as a correction (other network, other climate).

**Reactive power and the lower side.** With `--pv-power-factor < 1` the PV absorbs reactive power and can lower voltages behind the transformer. The duration search follows the upper side only; `verification.worst_bus_lower_drp` / `_drc` and `lower_side_compliant` report the lower side at the capacity, next to the no-PV `baseline_lower` of the same window.

```bash
make protocol-v3          # python scripts/run_protocol.py --protocol protocol/protocol-v3.json
make report               # tables and figures from data/protocol-v2 (+ v3 when present)
```

## Protocol v4: the README cases outside v2 and v3

`protocol/protocol-v4.json` is written by `scripts/build_readme_protocol.py` (like v3, it records the SHA-256 of protocol v2). The README table "Current numbers" cites nine results on `cigre_lv`; the two deterministic x0.25 rows are runs of v2 (group A), and these four had no run in v2 or v3, so they could not be traced. v4 states them as runs and repeats nothing from v2 or v3, which stay byte-for-byte unchanged. Results go to `data/protocol-v4`.

<!-- trace: parameters -->

| Group | Runs | Case |
|---|---|---|
| K | 2 | Deterministic at load x1.0 (the snapshot as is): EN 50160 envelope; PRODIST M8 BT, which is baseline-infeasible (bus 35 below the lower limit with no PV) and is recorded as a status, not a capacity |
| L | 1 | Stochastic p10, PRODIST M8 BT, load x0.25, 40 scenarios, seed 42 (v2 group C uses 60 scenarios) |
| M | 1 | QSTS, 60 days at 5 min, synthetic profile normalised to peak load 1.0, EN 50160 envelope, zero-tolerance criterion (about 35 min) |

```bash
make protocol-v4          # python scripts/run_protocol.py --protocol protocol/protocol-v4.json
```

## Protocol v5 skeleton (the draft that preceded the frozen protocol-v5.json)

`protocol/protocol-v5.skeleton.json` is written by `scripts/build_protocol_v5.py` (`--check` regenerates it in memory and compares; sorted keys, LF). It is a draft for checklist item A5, marked `"status": "skeleton / not frozen"`: it holds no results and no frozen hash. `protocol/protocol-v5.json` was frozen from it at commit f700c2c (SHA-256 `bf1a29fe19f7d8c222e1abbef68ec9b8e52131eccd45c9f1964bacf5010e61c9`) before the qualification rules of groups N, O, P and the ranking-stability threshold were written, so those rules are post hoc (DEV-14, DEV-16); the freeze checklist of the skeleton asks for the rules first, and that order was not followed. It is derived from protocol v2 (the base runs, group A) and records the SHA-256 of v2, v3 and v4, none of which is read for anything else or modified. It adds three groups, each a one-factor change of a v2 deterministic PRODIST run on the seven-network panel: N (transformer loading limit 100 to 180 % in 20-point steps, 100 being the v2 run), O (operating point, load scale 0.10 to 0.50 in 0.05 steps, 0.25 being the v2 run) and P (source voltage 1.05 pu, the end of the A5 range that v3 group H, 0.98 to 1.04 pu, does not reach). The PV power factor sweep already exists (v3 group G) and is referenced, not repeated. Group N uses the study option `--max-trafo-loading-percent` (default 100, the model's own value, so earlier runs are unchanged; it is recorded in the row's params and conditions only when changed). The skeleton's `freeze_checklist` lists what is still open.

The ranking-stability result for A5 is recorded in `docs/SENSITIVITY_RESULTS.md`: per level, the Kendall tau-b and a verdict that reads "meets" or "does not meet" the threshold 0.8 set post hoc after the tau-b values had been seen (DEV-16, DEV-17; the reading is exploratory, and section 6 of that file words it "stable" or "not stable" per sweep and level, DEV-19). The verdicts are the owner's reading of the analyzer run on the machine that holds `data/protocol-v3` and `data/protocol-v5`; the analyzer reports are not committed and were not regenerated on the machine that wrote this text, so the verdicts cannot be traced from this checkout. The skeleton alone satisfies nothing.

## Before the long runs

1. Freeze `docs/HYPOTHESES.md` (date, commit, advisor).
2. `python scripts/run_protocol.py --protocol protocol/protocol-v2.json --list` names the criteria still marked `to_verify`: the PRODIST Module 8 criteria are cleared (read in REN 956/2021, v14 not read), `en50160_weekly` is not (EN 50160 not read). Clear it against the standard, or run knowingly: every run marker and every result records the flag, and the report lists the affected rows.
3. `make validate-opendss` on the machine that will produce the results.
4. `make env-lock` (writes `environment.lock.txt`), commit, tag; run on the clean tree. After the runs, `make results-summary` rewrites `provenance/` (see "Versioned results summary" below) and the result is committed.

## Number traceability scope (checklist item A2)

Headline numbers in the documentation that come from `protocol-v2`, `protocol-v3` or `protocol-v4` carry a trace tag right after the number, for example `{{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=lambda_max}}`. `scripts/check_traceability.py` maps each tag to a result row and checks that the row records the git commit and device, and that the run marker records the protocol SHA-256 (see the script's docstring). Rows come from local, untracked `data/protocol-v2`, `data/protocol-v3` and `data/protocol-v4`; `data/validation` holds the OpenDSS report cited by `docs/VALIDATION.md`:

```bash
python scripts/check_traceability.py --results data/protocol-v2 data/protocol-v3 data/protocol-v4 data/validation --docs README.md docs/*.md --require-tags
```

Two tag sources cite a cross-check report instead of a protocol row: `source=validation` (the flat report of `scripts/validate_against_opendss.py`, found by `network` and `criterion`) and `source=bdgd-validation` (the JSON report of `scripts/validate_bdgd_against_opendss.py`, one file per feeder, found by `file=` and addressed by a dotted `field=` such as `feeders.0.max_abs_dv_pu`). The second resolver requires `provenance.git_commit`, `provenance.device` and `provenance.git_dirty = false` in the report and recomputes `provenance.report_sha256` over the report body, so an edited or untraceable file fails; the syntax is in the docstring of `scripts/check_traceability.py`.

**Versioned results summary.** `data/` is git-ignored, so the numbers are also summarised in files that are committed: `provenance/results-summary.csv` (one row per protocol, run and method, with the git commit, protocol SHA-256, device, run id and time, the source Parquet file and its SHA-256), `provenance/validation-summary.csv` (the OpenDSS cross-check rows) and `provenance/results-manifest.sha256` (a SHA-256 for every file under `data/protocol-v*/` and `data/validation/`, in `sha256sum` format). `python scripts/build_results_summary.py` writes them, copying every value from the result rows and run markers (nothing is typed or computed by hand), and `python scripts/build_results_summary.py --check` fails when the committed files differ from the local `data/`. The exact package versions of the environment are in `environment.lock.txt` (`scripts/freeze_environment.py`, `make env-lock`).

**Scope decision (owner).** The historical, untagged numbers in the phase notes `docs/CHANGES_*.md` are exempt from A2. They record what each development phase measured at the time, on code and inputs that have since changed, and are not results of a frozen protocol. They are not tagged and must not be cited as results; a number that is cited as a result must live in a document outside `CHANGES_*` and carry a trace tag.

**Strict tables.** `python scripts/check_traceability.py ... --strict-tables` also fails for every decimal (scientific notation included) in a markdown table row without a trace tag after it, so a result cannot sit untagged in a table. It skips `docs/CHANGES_*.md` and fenced code. SHA-256 hashes and run names written as inline code are read as identifiers, not as numbers. A table that holds inputs or settings, not results, is allowed by a comment line right before it, `<!-- trace: parameters -->`; a table of wall times of a run (measured, machine-dependent, not results; the text next to it must say so) by `<!-- trace: timing -->`.


## Statistical reporting and sample-size floors (checklist item A6)

`scripts/analyze_protocol.py` writes a "Statistical reporting" section to `tables.md` (and `statistical_reporting` to `analysis.json`) for every reported capacity: n and what it counts (scenarios, weeks, profile series, or one solve for a deterministic row), the run seed, the interval method, the number of resamples and the bootstrap seed. Intervals are percentile bootstraps: iid resampling of scenarios (`--n-boot`, default 2000, seed `--seed`) when the per-scenario capacities are available, and the existing circular block bootstrap of weeks for QSTS (p10 of the weekly capacities; the annual minimum gets no bootstrap because it is not valid for an extreme order statistic). The stored result of a stochastic run holds only its distribution-free order-statistic interval and not the per-scenario capacities, so its bootstrap interval is reported as unavailable (with the reason) until a run stores `scenario_lambdas`; no interval is invented. `convergence.csv` (and a table in `tables.md`) gives the quantile and the bootstrap interval width against n, one row per subsample size, for every run with at least 8 capacities to resample; for weeks it resamples iid, so its width is understated (weeks are autocorrelated).

```bash
python scripts/analyze_protocol.py data/protocol-v4 --check-n [--readme README.md] [--n-boot 2000]
```

`--check-n` prints a FAIL list and exits 1 when a group has n < 100, when a headline group (cited in the README table "Current numbers", read from its trace tags) has n < 500, or when n < 30 has no caveat string. Below 30 the report always writes `CAVEAT n = ... (< 30)` next to the value, and next to each hypothesis check (there n counts networks, so the checks carry the caveat but are not held to the 100 floor). A deterministic group is exempt (one solve per row, no sampling); a conclusion across networks is judged by the hypothesis checks. Without `--check-n` the exit code is unchanged and the flags still appear in the tables. The check also fails when the headline set is empty (README missing, no "Current numbers" table or no trace tags in it) and when the results directory holds no sampled group, so it cannot pass on nothing. It covers only the groups present in the results directory.


### Ranking stability under the sensitivities (checklist item A5)

With `--sensitivity`, `analysis.json` (`ranking_stability`) and `tables.md` ("Ranking stability under the sensitivities") rank the networks by capacity at every level of every factor and compare that ranking with the base-level ranking. Factors and levels come from the `factor` and `baseline` fields of the sensitivity protocol (v3 groups G, H, I, J; the v5 skeleton groups N, O, P use the same fields; pass `protocol/protocol-v5.json`, frozen at f700c2c, with `--sensitivity-protocol`). Per level the report gives n networks (those with a capacity at both the level and the base level; the others are listed as missing), Kendall tau-b, the networks that change rank (rank 1 is the largest capacity, equal capacities share a rank, and tau-b handles the ties; ties are exact equality of the stored capacity, so two capacities one search step apart are ranked apart), and the `CAVEAT n = ... (< 30)` string; with a panel of about 7 networks tau is indicative only. The verdict compares tau-b with a threshold that is never hard-coded: `--rank-tau-threshold`, else a line `rank_tau_threshold: <number>` in `docs/HYPOTHESES.md` (that file now contains `rank_tau_threshold: 0.8`, set by the owner post hoc after the tau-b values of groups N, O, P, G and H had been seen, DEV-16; this tool does not edit it). The threshold is a post hoc decision, not a result, and a verdict by it is exploratory. The analyzer writes its verdict as the strings "stable", "not stable" and "undefined" in `analysis.json` and `tables.md`; in the documents of this repository the same comparison is worded "meets" or "does not meet" the post hoc threshold (DEV-16, DEV-17), or undefined; `docs/SENSITIVITY_RESULTS.md` section 6 uses the analyzer's words "stable" and "not stable" for them as an exploratory reading (DEV-19). Where no verdict is given, `docs/HYPOTHESES.md` has a level reported with its tau-b, as "ranking unchanged" (tau-b equal to 1) or as a change of ranking. With neither threshold source, the report prints "stability rule not frozen" and gives no verdict. Exit codes are unchanged.
