# GridSense Simulator

[![CI](https://github.com/EngEleLuiz/Gridsense-simulator/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/EngEleLuiz/Gridsense-simulator/actions/workflows/tests.yml)

Electrical Grid Digital Twin & Data Platform, and the experimental
infrastructure of a master's dissertation on **PV hosting capacity**
(UFSC). This monorepo is built incrementally, phase by phase, always
runnable locally before any component is deployed anywhere else.

Every tool used here is free and open-source and runs entirely on your
own machine (Docker containers + local Python processes). No cloud
account, managed service, or paid license is required at any phase.

## Phases

<!-- trace: parameters -->

| Phase | Status | What it delivers |
|---|---|---|
| 1 — Simulation engine | ✅ | `simulator/`: IEEE test networks, synthetic load/renewable profiles, N-1/N-2 contingencies, power flow, telemetry. See [`simulator/README.md`](simulator/README.md). |
| 2 — Streaming & Bronze | ✅ | `ingestion/`: local Kafka; a consumer lands telemetry as partitioned Parquet. |
| 3 — Transform | ✅ | `transform/`: Bronze → TimescaleDB → dbt Silver facts and Gold marts, with data-quality tests. See [`transform/README.md`](transform/README.md). |
| 4 — API & dashboards | ✅ | `api/` (FastAPI) and `grafana/` (3 provisioned dashboards). See [`api/README.md`](api/README.md), [`grafana/README.md`](grafana/README.md). |
| 5 — Network migration | ✅ | `cigre_lv`, a 44-bus radial LV distribution feeder (CIGRE TF C6.04.02), alongside `case14/39/57/118`. |
| 6 — Hosting-capacity methods | ✅ | Deterministic, stochastic and QSTS hosting capacity, compared in a dbt mart, served by the API and a dashboard. |
| 6.1 — Methodology review & bugfixes | ✅ | Line-by-line review against the literature: 12 fixes that change published numbers, then a post-merge code review (R01–R22). See [below](#phase-61--methodology-review-and-bugfixes) and [`docs/CHANGES_phase6-bugfix.md`](docs/CHANGES_phase6-bugfix.md). |
| 7 — Real data | ✅ | Six open, citable datasets (INMET, NASA POWER, PVGIS, Ausgrid, Low Carbon London, SimBench) with checksummed caching, measured timing checks and quality reports, turned into QSTS series with a provenance manifest. See [below](#phase-7--real-data) and [`docs/DATASETS.md`](docs/DATASETS.md). |
| **7.1 — Duration criteria** | ✅ **current** | PRODIST DRP/DRC and EN 50160 weekly criteria with PV attribution (closes C7); deterministic/stochastic take their operating point from the same series; London data (`uk_pv`). See [`docs/CHANGES_phase7.1-duration-criteria.md`](docs/CHANGES_phase7.1-duration-criteria.md). |
| 7.2 — Study design | ✅ | Experiments E1–E4 (method × criterion, weather-year replicates, resolution bias, transfer checks); London: LCL load 2013 + `uk_pv` PV 2018–2024 with weekday-aligned year transfer. See [`docs/STUDY_DESIGN.md`](docs/STUDY_DESIGN.md). |
| 7.3 — Network panel | ✅ | Seven LV grids (CIGRE, Kerber, SimBench rural/semi-urban/urban, **real** Schutterwald grid); existing-PV policy; SimBench with its own per-load profiles (no data transfer). See [`docs/CHANGES_phase7.3-network-panel.md`](docs/CHANGES_phase7.3-network-panel.md). |
| 7.4 — Three-phase + dashboards | ✅ | Unbalanced hosting capacity on the IEEE European LV feeder (UK), balanced-equivalent control on the same solver; five new Grafana dashboards checked against payloads of real study runs. See [`docs/CHANGES_phase7.4-unbalanced-and-dashboards.md`](docs/CHANGES_phase7.4-unbalanced-and-dashboards.md). |
| 7.5 — Experiment protocol | ✅ | Frozen protocol v1 (49 runs, ~11 h) with a resumable executor; PRODIST checked against REN 956/2021; series and study conditions exposed in the dbt mart. See [`docs/EXPERIMENT_PROTOCOL.md`](docs/EXPERIMENT_PROTOCOL.md). |
| 8 — Acceleration + Brazilian networks | ✅ | Batched power flow in PyTorch (CPU or GPU) for the duration-criterion QSTS, checked against pandapower; networks and criteria as registered data (`--network-file`, `--qsts-criterion-file`); converter from the Brazilian BDGD to pandapower feeders (no data shipped). See [`docs/ACCELERATION.md`](docs/ACCELERATION.md), [`docs/BDGD.md`](docs/BDGD.md) and [`docs/CHANGES_phase8.md`](docs/CHANGES_phase8.md). |
| 8.1 — Rigor: solver cross-check, sensitivities, analysis | ✅ | Cross-check against OpenDSS; PV power factor and source voltage as study conditions; protocol v3 (sensitivity addendum); statistics, tables and figures generated from the results; hypotheses and decision rules frozen on 2026-12-05, **post hoc** (written after the v2 and v3 results had been seen, so not confirmatory; the ranking-stability threshold and the qualification rules of the v5 sweeps N, O and P were written after their results as well); verification notes on the criteria. See [`docs/CHANGES_phase8.1-rigor.md`](docs/CHANGES_phase8.1-rigor.md), [`docs/VALIDATION.md`](docs/VALIDATION.md) and [`docs/HYPOTHESES.md`](docs/HYPOTHESES.md). |
| 9 — Certified surrogate + open dataset | 🔲 planned (prototype outside the repo) | Physics prior (LinDistFlow) + learned residual with conformal screening, as an accelerator inside the Phase 6 estimators. Renumbered from 7, then 8: its large speed-up needs the duration criterion τ̄ and benefits from real-data training. |
| 10 — Streaming HC / operating envelope | 🔲 planned | Continuous envelope recomputation over the existing Kafka pipeline. |

## Phase 6.1 — methodology review and bugfixes

The Phase 6 code ran, but a review against Bollen & Rönnberg (2017),
Torquato et al. (2018) and Jain et al. (2019/2020) found that several
reported numbers measured the code, not the network. Each fix is locked
by a regression test.

<!-- trace: parameters -->

| ID | Problem | Fix |
|---|---|---|
| C1 | Deterministic search ran at nominal load, not at the critical point (max PV, min load) | `load_scale` (default 0.25), recorded with every result |
| C2 | A ±10 % band applied without naming it; EN 50160's ±10 % is statistical, not instantaneous | Named frameworks: `ansi_c84_range_a`, `prodist_m8_bt`, `en50160_envelope`, each tagged instantaneous/statistical |
| C3 | No PV = 0 check; a load-driven violation made bisection return a meaningless number | Baseline gate → `BaselineInfeasibleError`, recorded as a status, never as a capacity |
| C4 | Monte Carlo measured its own sampling ceiling (p50 scaled linearly with it) | New estimator: critical penetration λ\* per random adoption scenario; HC = F⁻¹(α), the empirical α-quantile over the scenarios (no interval claimed for n = 40) |
| C5 | QSTS test window was night-only → λ ≈ 10⁶ | `NoDaylightError` |
| C6 | QSTS redrew profile noise for every bisection candidate | One immutable `TimeSeries` per study |
| C10 | Binding-constraint ranking mixed units | Relative exceedance beyond each limit |
| C11 | Slack, generator and MV buses were voltage-checked | `voltage_scope_buses()` |
| C12 | QSTS scaled load P but not Q | P and Q scaled together |
| N1–N4 | Unbounded search reported as capacity; caller's network mutated; invalid numbers reaching API/dashboard; no provenance | `bounded` flag; deep copies; payload v2 with `is_comparable`; git commit + library versions on every row |

**Current numbers** (`cigre_lv`, synthetic profiles — preliminary, not dissertation results):

| Method | Criterion | Load | λ (PV / nominal load) | Total PV | Binding |
|---|---|---|---|---|---|
| Deterministic | PRODIST M8 BT | x0.25 {{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=params.load_scale}} | 1.164 {{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=lambda_max}} | 0.799 {{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=total_pv_mw}} MW | overvoltage, bus 16 |
| Deterministic | PRODIST M8 BT | x1.0 {{trace protocol=protocol-v4 run=K-cigre_lv-prodist_m8_bt-x1.0 method=deterministic field=params.load_scale}} | n/a | n/a | `baseline_infeasible` (bus 35 at 0.912 {{trace protocol=protocol-v4 run=K-cigre_lv-prodist_m8_bt-x1.0 method=deterministic field=error}} pu with no PV) |
| Stochastic p10 | PRODIST M8 BT | x0.25 {{trace protocol=protocol-v4 run=L-cigre_lv-prodist-n40 method=stochastic field=params.load_scale}} | 0.453 {{trace protocol=protocol-v4 run=L-cigre_lv-prodist-n40 method=stochastic field=lambda_max}} (point estimate from n = 40 scenarios, seed 42; no interval claimed, the interval was withdrawn) | 0.311 {{trace protocol=protocol-v4 run=L-cigre_lv-prodist-n40 method=stochastic field=total_pv_mw}} MW | depends on the adoption model |

Deterministic rows: n = 1 solve (no sampling, no seed), no interval; resolution = bisection tolerance.

**Provisional rows (not headline): EN 50160 envelope.** The EN 50160 envelope (`en50160_envelope`, `to_verify=True`) rests on a secondary vendor technical sheet (TSE006 rev 2.1, Oct 1997) on the 1994 edition of EN 50160, and the standard itself was NOT read, so these rows are provisional: corroborated, not confirmed. The numbers and trace tags are unchanged from the earlier table; they must not be cited as headline results until the criterion is verified against the standard (0.90/1.10 pu edges, +/-10 %).

| Method | Criterion | Load | lambda (PV / nominal load) | Total PV | Binding |
|---|---|---|---|---|---|
| Deterministic | EN 50160 envelope | x1.0 {{trace protocol=protocol-v4 run=K-cigre_lv-en50160_envelope-x1.0 method=deterministic field=params.load_scale}} | 2.289 {{trace protocol=protocol-v4 run=K-cigre_lv-en50160_envelope-x1.0 method=deterministic field=lambda_max}} | 1.572 {{trace protocol=protocol-v4 run=K-cigre_lv-en50160_envelope-x1.0 method=deterministic field=total_pv_mw}} MW | trafo 0 (old published number, reproduced) |
| Deterministic | EN 50160 envelope | x0.25 {{trace protocol=protocol-v2 run=A-cigre_lv-en50160_envelope method=deterministic field=params.load_scale}} | 1.586 {{trace protocol=protocol-v2 run=A-cigre_lv-en50160_envelope method=deterministic field=lambda_max}} | 1.089 {{trace protocol=protocol-v2 run=A-cigre_lv-en50160_envelope method=deterministic field=total_pv_mw}} MW | trafo 0 |
| QSTS, 60 days at 5 min | EN 50160 envelope | profile peak = 1.0 {{trace protocol=protocol-v4 run=M-cigre_lv-en50160-60d-peak1.0 method=qsts field=params.peak_load_mult}} | 2.108 {{trace protocol=protocol-v4 run=M-cigre_lv-en50160-60d-peak1.0 method=qsts field=lambda_max}} | 1.448 {{trace protocol=protocol-v4 run=M-cigre_lv-en50160-60d-peak1.0 method=qsts field=total_pv_mw}} MW | trafo 0 (day 47, 11:40); zero-tolerance criterion; n = 1 profile series, seed 42, no interval; CAVEAT n = 1 (< 30): one case, not a distribution |

Deterministic rows: n = 1 solve (no sampling, no seed), no interval; resolution = bisection tolerance.

Rows without a trace tag in an earlier version of this table now trace to
`protocol-v4` (`docs/EXPERIMENT_PROTOCOL.md`), run at one commit with the
seed fixed. **Correction to the stochastic row** (reported, not silent): it
used to read about 0.44 (95 % CI 0.28 to 0.53) and about 0.30 MW, copied from
`docs/archive/CODE_REVIEW_phase6-bugfix.md` (0.4375 [0.281; 0.531]); it now reads
0.453 (point estimate from n = 40 scenarios, seed 42; the interval shown earlier was withdrawn) and 0.311 MW, the values of
`protocol-v4` run `L-cigre_lv-prodist-n40` (default tolerance 0.01; its run
marker records commit `a8b1731`, not the commit that holds this README).
**Probable cause, not stored:** the review document does not state the
bisection tolerance, but a local re-run (same seed 42, 40 scenarios and
adoption model, `--tolerance 0.05`) gave 0.4375 [0.28125; 0.53125], and 0.05
makes the search grid 1/32 in lambda against 1/128 at 0.01; each review value
is the finer one rounded down to the grid. That re-run is not part of any
protocol, so the explanation is not traced. Also reported from a local
session, not stored: the same command at commits `0063514`, `22b70cf` and
`faa0a3b` gave 0.4531 at tolerance 0.01; the intermediate commits that touch
`stochastic.py` (`e1a8c57`, `a6d6279`, `9887ade`, `648c8d4`) were not re-run
one by one. The three other rows of this paragraph reproduced the published
numbers and are unchanged.

Two findings are already methodological results: the operating point
and the regulatory criterion dominate the answer (≈ 2× between the old
and corrected deterministic numbers), and uncoordinated adoption hosts
far less than load-proportional allocation.
CAVEAT: both findings rest on one network (`cigre_lv`, n = 1 < 30), so they are indications, not
conclusions; the cross-network checks of `scripts/analyze_protocol.py` carry their own n and caveat.

**Post-merge code review** ([`docs/archive/CODE_REVIEW_phase6-bugfix.md`](docs/archive/CODE_REVIEW_phase6-bugfix.md)),
all fixed with regression tests: unenergized buses are reported as
violations (`isolated@bus_N`); a stochastic result is comparable only
with a finite confidence interval; the Silver layer judges exactly the
buses the hosting-capacity code judges (generated
`network_voltage_scope` seed); the runner records unexpected errors and
validates arguments up front; one set of search defaults for the three
methods; and an exact `min_over_steps` QSTS strategy (4–5.6× fewer
search power flows than the global bisection, same bracket).

**Still open** (scientific work, not bugs): QSTS has no duration
criterion τ̄ (C7) or tap control (C8); the synthetic load peaks at
midday together with solar (C9 — resolved by the real data of Phase 7); severity metrics VVSI/OSI/RPFI are not implemented (C13). The
raw synthetic profile reaches ~1.19× nominal load, which makes long QSTS
runs baseline-infeasible on `cigre_lv` (R22): pass
`--qsts-peak-load 1.0` (nominal load = peak demand) — an explicit,
recorded modelling choice.

## Phase 7 — real data

The synthetic profiles are replaced by open, citable datasets (measured for INMET, Ausgrid and
Low Carbon London; satellite or model derived for NASA POWER and PVGIS; benchmark profiles for SimBench)
([`docs/DATASETS.md`](docs/DATASETS.md), changelog in
[`docs/CHANGES_phase7-real-datasets.md`](docs/CHANGES_phase7-real-datasets.md)):

| Key | Provides | Coverage | Step |
|---|---|---|---|
| `inmet` | GHI + temperature, ground stations | Brazil, ~600 stations | 1 h |
| `nasa_power` | GHI + temperature, satellite/reanalysis | global | 1 h |
| `pvgis` | PV per kWp, tilted plane (JRC model) | global | 1 h |
| `ausgrid` | household load + gross PV, 300 homes | Sydney (southern hemisphere) | 30 min |
| `lcl` | household load, 5,567 homes | London | 30 min |
| `simbench` | benchmark load/PV profiles (pip package, offline) | Germany | 15 min |

```bash
pip install -e "simulator[dev,fast,data]"
gridsense-data qc inmet --opt station=A806 --opt year=2023        # quality report
make series-flo                                                    # Ausgrid homes + INMET A806, Jan 2023
make hc-qsts-real                                                  # QSTS on that series
```

Every loader was run on a genuine file from its source. The timing conventions were
**measured against solar noon**, not taken from documentation. INMET stamps the end of the hour;
Ausgrid follows the Sydney wall clock *with* DST; Low Carbon London is UTC;
SimBench is CET/CEST. Every series records the SHA-256 of each raw file, the
full quality report and the transformations in a manifest whose hash is
stored with each QSTS result.

**Real-data QSTS results.** A first QSTS run on `cigre_lv` with 299 Ausgrid homes and INMET A806 (28 days at 15 min, summer and winter windows, two criteria) is recorded in the historical phase note [`docs/CHANGES_phase7-real-datasets.md`](docs/CHANGES_phase7-real-datasets.md). It comes from a real-data run that is not part of the frozen protocols, so its numbers are preliminary, are not traced to a result row and are not quoted here.

## Architecture

```
simulator            bronze_consumer          load_bronze_to_timescale.py
┌────────────┐ Kafka ┌─────────────────┐ COPY ┌────────────────────┐
│ pandapower │ topics│ Kafka -> Parquet│ ───▶ │ bronze.raw_events  │
│ publisher  ├──────▶│ (Bronze)        │      │ (hypertable)       │
└────────────┘       └────────┬────────┘      └─────────┬──────────┘
                              ▼                         │ dbt
                   data/bronze/*.parquet                ▼
                   (DuckDB, no server)     staging → silver → gold
                                                        │
                                  ┌─────────────────────┴─────────────┐
                                  ▼                                   ▼
                       FastAPI  (api/)                     Grafana (grafana/)
                       http://localhost:8000/docs          http://localhost:3001

hosting_capacity/ ── run_hosting_capacity_study.py ──▶ data/hosting_capacity/*.parquet
(deterministic | stochastic | qsts,                         │ load_hosting_capacity_to_timescale.py
 shared limits/scope/violations/                            ▼
 baseline/search)                          bronze.hosting_capacity_results (plain table)
                                                            │ dbt
                                                            ▼
                               stg_hosting_capacity_results → mart_hosting_capacity
                               (same API + Grafana as above)
```

Kafka topics: `grid.telemetry.raw` (one record per power-flow step) and
`grid.events.alerts` (contingencies, non-convergence).

Bronze is **schema-on-read**: each record keeps the raw JSON payload
plus ingestion metadata; typing, unnesting and quality checks happen in
dbt. The API and Grafana read only the Gold layer. Hosting-capacity
results follow the same pattern but are one-off studies, so they land in
a plain table instead of a hypertable.

## Scope and limitations

GridSense is a research and benchmarking tool. Read every result with these limits
(the full version, the claim ladder and the paper outline are in [`docs/POSITIONING.md`](docs/POSITIONING.md)).

- **Model.** It models balanced, positive-sequence LV networks. A limited three-phase unbalanced module
  exists (`simulator/gridsense_sim/hosting_capacity/unbalanced.py`, pandapower `runpp_3ph`) and is **not**
  cross-validated against OpenDSS.
- **Use.** It is not a compliance or interconnection-approval tool.
- **Criteria.** Some shipped criteria are provisional readings of the standards. The authors have not read EN 50160
  (weekly 95 % / 100 %) or ANSI C84.1 Range A (0.95-1.05 pu): both are `to_verify=True` in `limits.py` and
  `duration.py`. PRODIST Module 8 differs in the code: it is `to_verify=False`, because Annex 8.A and the items on
  DRP and DRC were read in the text of revision 13 (revision 14 not read, table columns inferred, lower edge
  rounded; see [`docs/REGULATORY_MAP.md`](docs/REGULATORY_MAP.md)).
- **No field data.** The OpenDSS comparison is a solver cross-check on benchmark networks
  ([`docs/VALIDATION.md`](docs/VALIDATION.md)). No result has been compared with field measurements or with a
  utility-confirmed hosting capacity.
- **Panel and BDGD.** The panel is seven European benchmark networks, not a sample of feeders. The Brazilian BDGD
  converter has been tested on a synthetic export only.
- **Rules in practice** (statements by the authors; source to be added). No EU or US rule or DSO found uses a weekly
  EN 50160-style duration criterion for hosting capacity; research precedents are Bartecka 2020 and the ENWL /
  University of Manchester LVNS work. Duration-like mechanisms in practice are energy- or contract-based (German
  EnWG 11(2) 3 % annual peak curtailment, NGED curtailment hours, Dutch 85 % guaranteed hours, Enedis non-injected
  energy). EU law (Directive 2019/944 art. 31(3) and art. 6a) requires capacity transparency, not a method.
- **Neighbouring open tools.** DISCO (NLR/NREL, OpenDSS-based, BSD-3-Clause) was read (Wang et al. 2022 and its
  documentation, code not run; [`docs/LITERATURE.md`](docs/LITERATURE.md) section 11): it computes snapshot and QSTS
  hosting capacity, so GridSense is not the only open tool for either. Statement by the authors, not inspected:
  pandapower (Fraunhofer IEE / University of Kassel) and Power Grid Model (Alliander, LF Energy). GridSense is built
  on pandapower.

> GridSense is a transparent benchmark and method layer for voltage-quality hosting capacity with versioned, standards-parametrised criteria (the EN 50160 and ANSI C84.1 readings are provisional) and results traceable to commits and input hashes; on three SimBench low-voltage networks it measured how the PRODIST DRP/DRC duration allowance changes the QSTS capacity against zero tolerance (hypothesis H1, exploratory and post hoc).

## Requirements

A new machine, step by step (including AMD and NVIDIA GPUs): [`docs/SETUP.md`](docs/SETUP.md).

- Docker + Docker Compose
- Python 3.10+ (CI tests 3.10 and 3.12, on Linux and Windows)
- `make` (Linux/macOS, or Git Bash on Windows) — optional; every target has a manual equivalent below

## Setup

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -e "simulator[dev,fast,kafka]"   # 'fast' = numba, ~10x faster power flow
# requirements-dev.txt = runtime requirements.txt + test tools (pytest, httpx);
# install requirements.txt alone when you only need to run the services.
pip install -r ingestion/requirements-dev.txt -r api/requirements-dev.txt

# dbt pins a deepdiff version incompatible with pandapower: use its own venv
python -m venv .venv-dbt
.venv-dbt/bin/pip install -r transform/requirements.txt   # Windows: .venv-dbt\Scripts\pip

cp .env.example .env    # optional: only to override the dev credentials
docker compose up -d
# Kafka:       localhost:9092
# Kafka UI:    http://localhost:8080
# TimescaleDB: localhost:5432 (db=gridsense, user=postgres, password=postgres)
# Grafana:     http://localhost:3001 (admin/admin)
```

## Run the telemetry pipeline

```bash
make up              # Kafka + TimescaleDB + Grafana
make produce         # simulator -> Kafka
make consume-bronze  # Kafka -> Bronze Parquet
make load-timescale  # Bronze -> TimescaleDB (idempotent)
make dbt-build       # seeds + Silver/Gold + all dbt tests
make seed-scope      # regenerate the voltage-scope seed after changing scope.py or adding a network
make api-run         # http://localhost:8000/docs
make help            # every target
```

Manual equivalents (any OS):

```bash
python -m gridsense_sim.cli --network case14 --steps 200 --kafka --kafka-bootstrap-servers localhost:9092 -v
python ingestion/bronze_consumer.py --bootstrap-servers localhost:9092 --output-dir data/bronze -v
python ingestion/load_bronze_to_timescale.py --bronze-dir data/bronze \
  --db-url postgresql://postgres:postgres@localhost:5432/gridsense -v
cd transform && dbt build --profiles-dir . && cd ..      # 'build' = seed + run + test
cd api && uvicorn app.main:app --reload --port 8000
```

`--network` also accepts `cigre_lv`. Without Kafka, `--output telemetry.jsonl`
writes JSON Lines, and `scripts/ci/jsonl_to_bronze.py` turns them into
Bronze Parquet (this is how CI tests the pipeline).

## Run a hosting-capacity study

```bash
make hc-study    # deterministic + stochastic, cigre_lv, PRODIST, critical point (minutes)
make hc-qsts     # QSTS, 7 days at 5 min, profile normalized to peak 1.0
make hc-load     # Parquet -> bronze.hosting_capacity_results
make dbt-build
```

or directly:

```bash
python scripts/run_hosting_capacity_study.py --network cigre_lv \
  --framework prodist_m8_bt --load-scale 0.25 \
  --methods deterministic stochastic qsts --mc-n-scenarios 60 -v
```

<!-- trace: parameters -->

| Option | Meaning |
|---|---|
| `--framework` | `ansi_c84_range_a` (0.95-1.05) / `prodist_m8_bt` (0.92-1.05, Annex 8.A of REN 956/2021; the lower edge 0.92 rounds 202/220 = 0.9182) / `en50160_envelope` (0.90-1.10; for overvoltage every 10-min mean must stay <= +10 %, the weekly 95 % allowance applies to the lower side only). Default: per network (`cigre_lv` -> EN 50160 envelope). |
| `--nominal-pair` | Deterministic runs with `--framework prodist_m8_bt`: read the Module 8 Annex 8.A band of one nominal pair (phase-neutral V / line-line V) on the line-line base: `220/380` (Table 5, 350-399 V over 380 V = 0.9211-1.05 pu), `127/220` (Table 4) or `230/400` (a transfer of the 380/220 V band, not in the regulation). Default: the framework's own band (0.92-1.05 pu), so existing runs and results are unchanged. Recorded as `prodist_m8_bt@220/380` in `criterion_framework`, with the band in `v_min_pu` / `v_max_pu`, and in the row's `params.nominal_pair`; refused with other frameworks or methods. |
| `--load-scale` | Load multiplier at the critical operating point for deterministic/stochastic (default 0.25, an assumption until Phase 8). `1.0` reproduces the old nominal-load numbers. |
| `--mc-n-scenarios`, `--mc-alpha` | Stochastic HC = F⁻¹(α) of λ\*. A finite 95 % CI for p10 needs **n ≥ 36**; use ≥ 60. |
| `--mc-adoption-min/max`, `--mc-size-dispersion` | Adoption model (assumptions — run a sensitivity analysis before citing). |
| `--qsts-total-steps`, `--qsts-steps-per-day` | QSTS horizon (default 60 days at 5 min). Cost ≈ one power flow per step for the baseline gate plus about one per daylight step for the search. |
| `--qsts-peak-load` | Rescale the synthetic load so its peak equals this multiplier (e.g. `1.0`). Required for long `cigre_lv` runs (R22); recorded in the payload. |
| `--qsts-criterion` | `zero_tolerance` (default, legacy QSTS) · `prodist_m8_drp_drc` (DRP ≤ 3 %, DRC ≤ 0.5 % over weekly 10-min readings) · `en50160_weekly` · `prodist_m8_zero_tolerance`. Duration criteria run week by week with PV attribution; use a 10-min series. |
| `--network` | Distribution panel: `cigre_lv`, `kerber_landnetz`, `kerber_vorstadt`, `simbench_lv_rural1`, `simbench_lv_semiurb4`, `simbench_lv_urban6` (SimBench needs the `data` extra), `lv_schutterwald`. |
| `--run-label` | Free label stored in `params.run_label` (set automatically by `scripts/run_protocol.py`). |
| `--qsts-aggregate-load` | SimBench own profiles only: every load follows the weighted aggregate (sensitivity). |
| `--phase-model` | Three-phase feeders (`ieee_european_lv_offpeak`/`_onpeak`): `unbalanced` (default) or `balanced_equivalent`. |
| `--source-vm-pu` | Override the voltage of the external grid: the feeder source of three-phase networks (the IEEE European LV feeder is specified at 1.05 pu), or every external grid of a balanced network (sensitivity to the fixed tap). Recorded with the result. |
| `--pv-power-factor` | Fixed inductive power factor of the study PV, 0.8 to 1 (default 1). Q = −P·tan(acos pf); the inverter is assumed rated S = P / pf, so λ still measures active power. Balanced networks only. |
| `--require-verified-criterion` | Refuse a duration criterion still marked `to_verify` (see `protocol/criteria/README.md`). |
| `--existing-pv` | `remove` (default: capacity on an empty grid) or `keep` (additional capacity). Recorded in `params`. |
| `--qsts-network-profiles` | SimBench grids only: QSTS on the grid's own per-load profiles (15 min, 2016), with `--qsts-start`/`--qsts-days`. |
| `--critical-point-from-series` | Deterministic/stochastic use the operating point taken from `--qsts-series` (max PV, min load); λ = installed capacity. |
| `--qsts-series` | Run QSTS on a real-data series from `gridsense-data build-series` (Phase 7). The file is integrity-checked; its manifest SHA-256 is recorded with the result. Replaces the synthetic-profile options. |
| `--qsts-backend`, `--device` | Duration criteria only: `torch` runs the batched solver (`--device auto`/`cpu`/`cuda`); balanced networks; capacities agree with pandapower within `--tolerance`. See [`docs/ACCELERATION.md`](docs/ACCELERATION.md). |
| `--network-file` | Run on a pandapower JSON file registered under `--network NAME` (e.g. a feeder from `gridsense-bdgd build`); its SHA-256 is recorded. See [`docs/BDGD.md`](docs/BDGD.md). |
| `--bdgd-source`, `--bdgd-transformer`, `--bdgd-mv-kv` | One call from a BDGD export to a report, without the separate `gridsense-bdgd build` step: each `--bdgd-transformer ID` (repeatable; default every transformer of the export) is converted in process, studied, and written as one feeder (`bdgd_<hashed id>`, or the id with `--bdgd-keep-ids`) of a single `report.csv`/`report.html` with its binding constraint. `--bdgd-mv-kv` is required; `--bdgd-lv-kv`, `--bdgd-load-factor`, `--bdgd-vk-percent` and `--bdgd-source-label` set the build options. Excludes `--network`/`--network-file`. |
| `--report-dir` | Also write `report.csv` and `report.html` in this directory: hosting capacity per method, the limiting criterion and binding constraint, and the assumptions of the run. Works for any network, including one from `--network-file`; deterministic bytes, no timestamp. |
| `--qsts-criterion-file` | Register duration criteria from JSON (see [`protocol/criteria/`](protocol/criteria/README.md)), then select one with `--qsts-criterion`. |

BDGD feeders to a report in one call (the export stays under the git-ignored `data/`):

```bash
python scripts/run_hosting_capacity_study.py --bdgd-source data/raw/bdgd \
    --bdgd-transformer 123456 --bdgd-transformer 654321 --bdgd-mv-kv 13.8 \
    --bdgd-load-factor 0.45 --bdgd-vk-percent 4.5 --report-dir data/reports/bdgd
```

BDGD support is pending validation on real Brazilian feeders: it is tested on a synthetic export only.

`gridsense-bdgd series` builds a typical-curve QSTS series for a `--qsts-series` run from the `CRVCRG` load curves of one explicit day type of a BDGD export, plus a per-load sidecar the study does not read yet. Typical curves are not measurements: a result on such a series is a sensitivity case, not a validation against measured load. See [`docs/BDGD.md`](docs/BDGD.md), section "QSTS series from typical curves".

**Reading the results.** Compare only rows with `is_comparable = true`,
the same `criterion_framework`, and (for snapshot methods) the same
`load_scale`. `is_comparable` requires payload v2, `status = ok`, a
bounded and resolved search, and — for stochastic rows — a finite
two-sided confidence interval (`hc_lambda_ci_low/high`). A failed study
is kept as a row with `status = baseline_infeasible | no_daylight | error`
and a NULL capacity; pre-review rows are `legacy_invalid`. QSTS is
zero-tolerance (`qsts_criterion = zero_tolerance`) until τ̄ lands.

## Verify

```sql
-- dbt schema names = profile schema 'public' + model schema
SELECT * FROM public_gold.mart_grid_kpis_daily;
SELECT method, criterion_framework, load_scale, total_pv_mw_comparable, binding_constraint
FROM public_gold.mart_hosting_capacity
WHERE is_comparable ORDER BY run_timestamp DESC;
```

```bash
curl http://localhost:8000/api/v1/kpis/daily
curl "http://localhost:8000/api/v1/hosting-capacity/compare?network=cigre_lv&framework=prodist_m8_bt"
curl "http://localhost:8000/api/v1/hosting-capacity/compare?comparable_only=false"   # audit failed/legacy rows
```

## Reproducibility

- `environment.lock.txt` pins the exact versions of the packages used for the committed results
  (Python 3.14.10). Install with `python -m pip install -r environment.lock.txt` and then
  `python -m pip install -e simulator --no-deps`; `make env-lock` rewrites it. PyTorch is NOT pinned:
  it was not installed in that environment (every committed result row records `torch=None` and
  `device=cpu`), so protocol runs with `"backend": "torch"` are not covered by the lock. Install torch
  as in `docs/SETUP.md`; `make env-lock` pins it when it is installed.
- `provenance/results-summary.csv`, `provenance/validation-summary.csv` and
  `provenance/results-manifest.sha256` summarise the git-ignored `data/` results: every row carries the
  git commit, protocol SHA-256 and device, and the manifest holds a SHA-256 for every result file.
  `python scripts/build_results_summary.py --check` verifies them against a local `data/`.
- Numbers in the documentation carry trace tags checked by `scripts/check_traceability.py`
  (see [`docs/EXPERIMENT_PROTOCOL.md`](docs/EXPERIMENT_PROTOCOL.md)). How to contribute, run the gate and
  keep protocols frozen: [`CONTRIBUTING.md`](CONTRIBUTING.md).

### Reproduce one headline table

The headline table is the deterministic panel on CIGRE LV (group A of `protocol-v2`: runs
`A-cigre_lv-prodist_m8_bt` and `A-cigre_lv-en50160_envelope`, about 13 s each on CPU). From an empty
temporary directory:

```bash
git clone https://github.com/EngEleLuiz/Gridsense-simulator gridsense-repro && cd gridsense-repro
python -m venv .venv && source .venv/bin/activate         # Windows: .venv\Scripts\activate
python -m pip install -r environment.lock.txt             # the lock and provenance/ are newer than the results commit
git checkout f37d749a6a8c1537c4a089bb0e44b7b10029db37     # the commit that produced the protocol-v2 rows
python -m pip install -e simulator --no-deps
python scripts/run_protocol.py --protocol protocol/protocol-v2.json --only "A-cigre_lv-*"
git checkout -                                            # back to the branch with provenance/ (data/ is git-ignored and stays)
```

`scripts/run_protocol.py` and its `--only` flag (a glob over group or run names) exist as written; the
results go to `data/protocol-v2` (git-ignored). The two `A-cigre_lv-*` rows must match the same runs in
`provenance/results-summary.csv`: each `lambda_max` and `total_pv_mw` must equal the committed value
within |delta lambda| <= 0.01 (one bisection step; for `total_pv_mw` that means the change a lambda step of
0.01 causes). The owner records the outcome as a dated line in `CHANGELOG.md`. The lock lists the Python and package versions of the original
machine; torch is not pinned, so the runs with `"backend": "torch"` are outside this reproduction.

## Tests and CI

```bash
make test        # simulator + ingestion + API (no Docker needed)
make test-hc     # hosting-capacity tests only (~40 s)
make test-datasets   # Phase 7 loaders, QC, series builder (offline fixtures)
make test-accel      # Phase 8 batched solver, batched QSTS, plug-ins, BDGD converter
make benchmark       # pandapower vs batched solver (needs PyTorch)
make test-real-data  # the same checks on genuine raw files in $GRIDSENSE_REAL_DATA_DIR
make lint        # same ruff checks as CI
make dbt-build   # dbt tests (needs TimescaleDB running)
```

| Suite | Where | What it covers |
|---|---|---|
| Simulator | `simulator/tests/test_hc_*.py`, `test_study_runner.py`, `test_provenance.py`, `test_engine.py` | Every C/N/R fix, golden numbers, payload v2, cross-layer limits **and voltage scope** (Python ↔ dbt seeds), QSTS strategy equivalence |
| Datasets | `simulator/tests/test_datasets_*.py` | Every loader on format-faithful fixtures (real layouts and quirks), timing conventions vs solar geometry, QC, cache (checksums, mirrors, offline), series builder (clocks, seasons, normalisation, gaps, provenance, tamper detection), QSTS + runner on a real series; opt-in real-file suite |
| Ingestion | `ingestion/tests/` | Bronze consumer (Kafka mocked), HC loader (psycopg2 mocked) |
| API | `api/tests/` | All endpoints (DB session mocked), `comparable_only` default |
| dbt | `transform/tests/`, schema YAML | Voltage limits and scope per network, out-of-scope buses never violate, seed keys unique, HC bracket ordering, comparable rows complete (stochastic needs a CI), non-negative capacity |

**Every commit on every branch** (and every PR) runs
[`.github/workflows/tests.yml`](.github/workflows/tests.yml):

<!-- trace: parameters -->

| Job | Checks |
|---|---|
| `hygiene` | No merge-conflict markers, no CRLF, required files present, all JSON/YAML parse, `docker compose config` valid |
| `lint` | ruff: syntax errors and undefined names block; the rest is advisory |
| `simulator` | pytest + coverage on Ubuntu (3.10, 3.12) and Windows (3.12) |
| `ingestion`, `api` | Unit tests |
| `e2e` | Real TimescaleDB: simulated telemetry → Bronze → loader → HC studies (incl. a deliberate `baseline_infeasible`) → `dbt build` → data-contract assertions (`scripts/ci/assert_e2e.py`) → the real API queried over HTTP |
| `docker` | API image builds, runs as non-root, imports the app |
| `ci-ok` | Single gate: green only if all of the above are green |

Recommended: protect `main` (Settings → Branches) with "require a pull
request" and "require status check `ci-ok`". Dependabot opens weekly
update PRs for Actions and pip, each validated by the same workflow.

## Shutting down

```bash
make down                 # stop containers, keep volumes
docker compose down -v    # also wipe Kafka, TimescaleDB and Grafana data
```

## Repository layout

```
gridsense-simulator/
├── .github/
│   ├── workflows/tests.yml          # CI: hygiene, lint, tests, e2e, docker, ci-ok
│   └── dependabot.yml
├── docker-compose.yml               # Kafka + TimescaleDB + Grafana (+ optional API)
├── .env.example
├── Makefile                         # `make help` lists every target
├── docs/
│   ├── CHANGES_phase6-bugfix.md     # Phase 6.1 changelog (C/N fixes)
│   ├── CHANGES_phase6.1-review-fixes.md  # post-merge review fixes (R01–R22)
│   ├── CHANGES_phase7-real-datasets.md   # Phase 7 changelog and first real-data results
│   ├── DATASETS.md                  # sources, licences, measured quirks, QC, series pipeline
│   ├── ACCELERATION.md              # Phase 8: batched solver, GPU setup, benchmark, acceptance
│   ├── BDGD.md                      # Phase 8: Brazilian feeders from ANEEL's BDGD
│   └── archive/CODE_REVIEW_phase6-bugfix.md  # archived post-merge review (dated)
├── simulator/
│   ├── gridsense_sim/
│   │   ├── hosting_capacity/        # limits, scope, violations, baseline, search,
│   │   │                            # conditions, allocation, quantiles, timeseries,
│   │   │                            # deterministic, stochastic, qsts, errors
│   │   ├── datasets/                # Phase 7: inmet, nasa_power, pvgis, ausgrid, lcl,
│   │   │                            # simbench_profiles, cache, quality, solar, series, cli
│   │   ├── accel/                   # Phase 8: batched power flow (model.py, solver.py)
│   │   ├── bdgd/                    # Phase 8: BDGD -> pandapower converter (gridsense-bdgd)
│   │   ├── provenance.py            # git commit + library versions per result
│   │   ├── engine.py, cli.py, profiles.py, scenarios.py, ...
│   └── tests/                       # test_hc_*.py: one file per module
├── scripts/
│   ├── generate_voltage_scope_seed.py  # Python scope rule -> dbt seed
│   ├── debug/                       # check_db.py, query_bronze.py (ad-hoc checks)
│   ├── run_hosting_capacity_study.py
│   ├── benchmark_power_flow.py      # Phase 8: pandapower vs batched solver
│   ├── derive_protocol.py           # Phase 8: protocol-v1 -> protocol-v2 (batched QSTS)
│   ├── compare_protocols.py         # Phase 8: run-by-run comparison of two protocol results
│   └── ci/                          # jsonl_to_bronze.py, assert_e2e.py
├── ingestion/                       # Kafka -> Parquet -> TimescaleDB (+ HC loader)
├── transform/                       # dbt: seeds, staging/silver/gold, tests
├── api/                             # FastAPI read layer (+ Dockerfile)
├── grafana/                         # provisioning + 5 generated dashboards
└── data/                            # generated, gitignored (raw/ cache, series/, bronze/, ...)
```

## License

Academic Software Licence — see [`LICENSE`](LICENSE).
