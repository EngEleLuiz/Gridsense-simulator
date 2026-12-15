# Paper outline: GridSense (software paper, JOSS / SoftwareX style)

Status: outline only, written for checklist item A12 (the judge checklist). Every statement about
the Brazilian distribution database (BDGD) is marked **[pending]**: no validation on real Brazilian feeders
exists. No result number is quoted here; numbers are to be inserted later with the `{{trace ...}}` tags of
`docs/VALIDATION.md` and `docs/SENSITIVITY_RESULTS.md` and checked by `scripts/check_traceability.py`.

## 1. Title and one-paragraph summary

- Working title: "GridSense: a traceable, regulation-aware toolkit for PV hosting capacity on low-voltage
  networks".
- One-sentence statement of contribution (`docs/POSITIONING.md` section (f); no claim of priority): "GridSense is
  a transparent benchmark and method layer for voltage-quality hosting capacity with versioned,
  standards-parametrised criteria (the EN 50160 and ANSI C84.1 readings are provisional) and results traceable to
  commits and input hashes; on three SimBench low-voltage networks it measured how the PRODIST DRP/DRC duration
  allowance changes the QSTS capacity against zero tolerance (hypothesis H1, exploratory and post hoc)."
- Summary (to write, about 150 words):
  - What it is: a Python package and experiment protocol around pandapower that computes PV hosting
    capacity of LV feeders with deterministic, stochastic and quasi-static time-series (QSTS) methods.
  - What the toolkit adds: criteria stored as data with a source and a `to_verify` flag (PRODIST Module 8;
    EN 50160 rows provisional), duration criteria (DRP/DRC), frozen protocol files, and result tables whose
    numbers resolve to result rows through trace tags.
  - What was checked: the solver against OpenDSS on benchmark networks (a cross-check, not field data).
  - What is exploratory: sensitivities and rankings (post hoc, see section 7).
  - BDGD loader for Brazilian feeders: **[pending]**, no validation on real feeders.

## 2. Statement of need

- Hosting-capacity numbers in the literature differ by criterion, operating point, PV allocation rule and
  source voltage, and papers rarely let the reader trace a number to a run (`docs/LITERATURE.md`, section 1).
- Need 1: one place where criterion, operating point, allocation and source voltage are explicit, recorded
  parameters of every result row.
- Need 2: criteria that carry their regulatory source and an explicit `to_verify` flag instead of
  silent constants (`docs/REGULATORY_MAP.md`).
- Need 3: a cheap way to re-check the solver against an independent engine (`docs/VALIDATION.md`).
- Need 4 **[pending]**: capacity studies on Brazilian LV feeders built from BDGD (`docs/BDGD.md`); not yet
  run on any real feeder.
- Audience: distribution-network researchers and students who need reproducible capacity studies on open
  benchmark networks.

## 3. State of the field

Sources: `docs/LITERATURE.md` (published hosting-capacity values, read in the source text by the
researcher) and `docs/STATE_OF_THE_FIELD.md` (open BDGD tools, GitHub inspection of 2026-12-05, no tool
executed). Positioning follows those documents: the comparison is apples-to-oranges in almost every row, an
order-of-magnitude bracket, not a validation.

### 3.1 Published hosting-capacity studies (LITERATURE.md, sections 3 and 11)

- Navarro Espinosa, A. and Ochoa, L. (2014), Deliverable 3.6 "What-if Scenario Impact Studies based on real
  LV networks", ENWL LV Network Solutions project (row 1): Monte Carlo on 128 real UK feeders with unbalanced
  OpenDSS and 5-minute daily profiles, EN 50160 per-customer check (the text read does not show a weekly
  profile). The report itself finds that balanced single-phase modelling and 15 to 60 minute data underestimate PV
  impact. GridSense: no field feeder, a balanced core, snapshot or series with load-proportional allocation;
  differences explained in section 6.4 and 11.2 of `docs/LITERATURE.md`. Grey literature, marked confidential in
  its footer with no stated reuse licence; the dates 9 Sep 2014 (cover) and 30 Jun 2014 (closedown page) differ.
- Bartecka, M., Barchi, G., Paska, J. (2020), Energies 13(10), 2524, doi:10.3390/en13102524
  (`docs/LITERATURE.md` 11.1, full text read): one ENWL feeder in three-phase OpenDSS, one typical week, the EN 50160
  weekly duration rule against a snapshot; the time-series capacity is higher. The closest published analogue of
  the duration-versus-snapshot contrast, so GridSense does not present the direction of that contrast as new.
  GridSense: named versioned criteria, a panel, a quantile estimator, traceable rows; no storage study.
- Benzerga, A., Bahmanyar, A., Derval, G., Ernst, D. (2025), IEEE Access 13, 7819-7836,
  doi:10.1109/ACCESS.2024.3521223 (11.9, full text read): a formal definition of hosting capacity with a duration
  condition and a probability threshold. Used as vocabulary: a table maps each GridSense estimator (snapshot,
  stochastic, QSTS) to the elements of the definition.
- Mousa, H.H.H., Mahmoud, K., Lehtonen, M. (2024), IEEE Access 12, 18545-18593, doi:10.1109/ACCESS.2024.3359431
  (11.8; likely paper, the owner must confirm): a review of methods and tools; used for the overview only, no
  numbers.
- Widen, J. et al. (2010), Electric Power Systems Research 80(12), 1562-1571 (11.3): **content not verified**
  (metadata only); not to be cited until the owner has read it. "Duque et al. (2024)": **reference not
  identified**; not to be cited until the owner supplies the source.
- Hartvigsson, E., Odenberger, M., Chen, P., Nyholm, E. (2021), Renewable Energy 171, 915-926,
  doi:10.1016/j.renene.2021.02.073 (row 2): national averages from modelled generic LV grids. GridSense:
  named benchmark networks; a coincidence of one value is explicitly not cited as agreement.
- Wajahat, M., Khalid, H.A., Bhutto, G.M., Bak, C.L. (2019), Energies 12(15), 2964,
  doi:10.3390/en12152964 (row 3): CIGRE LV residential variant, limit of a performance index. GridSense:
  hard-limit criteria on the pandapower three-feeder CIGRE LV; classified "not comparable".
- Deakin, M., Crozier, C., Apostolopoulou, D., Morstyn, T., McCulloch, M. (2019), "Stochastic Hosting
  Capacity in LV Distribution Networks", IEEE PES General Meeting 2019, arXiv:1902.08780 (row 5):
  linearised three-phase Monte Carlo at a 5 % risk level. GridSense: different adoption model; only the
  ordering "stochastic lower than deterministic" is common to both.
- Ali, A.M., Raeisi, Y., Grammatikos, P., Pavanello, D., Roduit, P., Sossan, F. (2025), ACM SIGENERGY Energy
  Informatics Review 5(3), arXiv:2507.08684 (row 6): optimal siting on a real Swiss grid, with and without
  a fairness constraint. GridSense: load-proportional allocation; used as a bracket only.
- Benzerga, A., Mathieu, S., Bahmanyar, A., Ernst, D., "Probabilistic capacity assessment for three-phase
  low-voltage distribution networks", University of Liege, ORBi 2268/262549 (row 9): energy-spilled
  criterion, random configurations. Venue, year and DOI: details to complete from the source.
- Benzerga et al. 2021 (row 9): venue and DOI, from Crossref and not from the IEEE page, in 11.9 of
  `docs/LITERATURE.md` (CPE-POWERENG 2021, doi:10.1109/CPE-POWERENG50821.2021.9501226).
- Not used as comparison: row 2b (secondary), rows 7 and 8 (no comparison possible), row 4 (MSc thesis,
  lower bound at a study target). All as stated in `docs/LITERATURE.md`.

### 3.2 Open BDGD-to-power-flow tools (STATE_OF_THE_FIELD.md) [pending]

All statements in this subsection belong to the BDGD part of the paper and are **[pending]**.

- bdgd2opendss (github.com/PauloRadatz/bdgd2opendss, MIT licence): maintained reference converter to
  OpenDSS, MV and LV per feeder, with its own data-quality validator; no hosting-capacity method found in
  the code search. GridSense makes no claim of novelty in conversion. [pending]
- bdgd-tools (grei-ufc fork of eniocc/bdgd-tools, MIT licence): partial element conversion to OpenDSS; the
  README of bdgd2opendss states that it no longer receives updates; no hosting-capacity method found.
  [pending]
- bdgdcase (github.com/constantinipmc/bdgdcase, MIT licence): closest in spirit (declared modelling
  decisions, PRODIST Module 8 bands, a daily run); no hosting-capacity method found. To be cited and
  compared. [pending]
- Safe wording for the gap, as STATE_OF_THE_FIELD.md section 3 fixes it: "among the three BDGD converters
  inspected, none ships a hosting-capacity method", with the three packages and the date 2026-12-05. It covers
  BDGD converters only. It does not cover the UFAM repository that states a hosting-capacity study (method not
  read: capability unverified), nor DISCO, which does ship hosting-capacity methods (section 3.3).
  [pending]
- Where GridSense is weaker (same document, section 4): balanced positive-sequence only, one LV network
  per build, no cross-validation of the converter, a small synthetic-fixture test suite. [pending]

### 3.3 Open hosting-capacity tools and Brazilian work with BDGD

- DISCO (NLR, formerly NREL; BSD-3-Clause; OpenDSS based) and Wang et al. (2022), IEEE PVSC,
  doi:10.1109/PVSC48317.2022.9938653 (`docs/LITERATURE.md` 11.6; paper and documentation read, code not run):
  snapshot and QSTS hosting capacity, impact and upgrade cost, with a stochastic multi-point snapshot method in the
  paper. GridSense is therefore not described as the only open tool for stochastic or QSTS hosting capacity.
  The reading note expects DISCO to be stronger on upgrade cost, scale and maturity, and, not verified as
  capabilities in the note, on native three-phase modelling through OpenDSS and volt-var and volt-watt controls in
  QSTS. GridSense differs in
  named versioned frameworks with a duration or percentile rule, LV benchmark networks, frozen protocols and
  traceability, and a single-machine run (as far as read; not searched exhaustively).
- Almeida Neto (2023), PhD thesis, University of Sao Paulo (11.4, full text read): five real LV networks from BDGD
  solved in OpenDSS against PRODIST Module 8; not a hosting-capacity study. Prior work for the BDGD converter, so
  no novelty is claimed in conversion. **[pending]**
- Abud (2023): ambiguous (a PhD thesis, a Monte Carlo review, a journal paper; 11.5); the thesis on a modified Bass
  model for hosting capacity must be obtained and read before it is described. **[pending]**
- Felber et al. (2024), J. Control Autom. Electr. Syst. 35(5) (11.10): BDGD to OpenDSS for distributed-generation
  impact assessment, from a snippet and metadata; **read before any sentence about a gap in the BDGD literature.**
  **[pending]**

## 4. Functionality

- Power flow: pandapower networks; a batched PyTorch solver (CPU or GPU) for duration-criterion QSTS,
  checked against pandapower (`docs/ACCELERATION.md`).
- Hosting capacity: deterministic bisection on lambda (installed PV / nominal load), stochastic estimator
  (point estimate; no interval is claimed at n = 40), QSTS on load/PV series.
- Criteria as data: PRODIST Module 8 (instantaneous band; DRP/DRC duration counting) and the provisional
  EN 50160 envelope rows (`to_verify`, standard not read); criteria files under `protocol/criteria/`.
- Network panel: benchmark LV networks (CIGRE LV, Kerber, SimBench, Schutterwald) and the IEEE European LV
  feeder for a three-phase path (`README.md`, Phase 7.3 and 7.4).
- Real-data loaders with checksummed caching and quality reports (INMET, NASA POWER, PVGIS, Ausgrid,
  Low Carbon London, SimBench; `docs/DATASETS.md`).
- Experiment infrastructure: protocol files with SHA-256, a resumable executor (`scripts/run_protocol.py`),
  `scripts/build_results_summary.py`, `scripts/check_traceability.py`, `scripts/analyze_protocol.py`.
- OpenDSS cross-check: `scripts/validate_against_opendss.py` (balanced networks, snapshots).
- BDGD loader `gridsense-bdgd` (BDGD to pandapower for one LV transformer, with a `QualityReport`):
  implemented and tested on a synthetic fixture only. **[pending]**
- Platform around the library (Kafka, TimescaleDB, dbt, API, Grafana): out of scope for this paper.

## 5. Validation

- What is checked: pandapower against OpenDSS (an unrelated engine) on balanced networks, at the critical
  operating point, in three states (no PV, PV at capacity, PV above it); acceptance thresholds are those of
  `docs/VALIDATION.md` (method section).
- Networks of the benchmark illustration (`docs/ACCELERATION.md`, section "Three engines on three network
  sizes"; same three networks in both files of `provenance/benchmarks/`): the **illustrative** networks
  `kerber_landnetz`, `simbench_lv_urban6` and `kerber_vorstadt`. They are illustrative benchmark networks of
  increasing size; they do not represent a population of feeders.
- The OpenDSS cross-check (`docs/VALIDATION.md`, `provenance/validation-summary.csv`) covers the same
  illustrative networks and the other benchmark networks except `lv_schutterwald` (14 external grids,
  status `unsupported` in the CSV). Taken from those files, not from the benchmark table.
- Residual difference has a known source (transformer no-load representation), documented with a test in
  `docs/VALIDATION.md`.
- External plausibility: published values compared in `docs/LITERATURE.md`; a bracket, not a validation.
- What this is not: not a comparison with field measurements, not a validation of any absolute capacity,
  not a check of the BDGD conversion **[pending]**.

## 6. Claims and evidence

At most three claims. Evidence IDs: checklist items (the judge checklist), run names (column `run`
of `provenance/results-summary.csv`), rows of `provenance/validation-summary.csv` (columns `network`,
`criterion`, `status`), and `provenance/results-manifest.sha256`. Whether a checklist item currently passes
is decided by the judge, not by this outline.

### C1. The solver and the capacity search give the same capacities as an independent engine on the covered benchmark networks.

Evidence:
- Checklist: A4 (solver validation current), A10 (threats to validity: balanced phases, snapshots).
- `provenance/validation-summary.csv`, rows with `status` = ok for `network` = kerber_landnetz,
  simbench_lv_urban6, kerber_vorstadt (illustrative), and for cigre_lv, simbench_lv_rural1,
  simbench_lv_semiurb4; `criterion` = prodist_m8_bt is the headline, en50160_envelope is provisional.
  The row `network` = lv_schutterwald has `status` = unsupported: it is excluded, not passed.
- `provenance/results-summary.csv`, column `run`: A-kerber_landnetz-prodist_m8_bt,
  A-simbench_lv_urban6-prodist_m8_bt, A-kerber_vorstadt-prodist_m8_bt, A-cigre_lv-prodist_m8_bt.
- `provenance/results-manifest.sha256` (checksums of the result files).
- Note: the report file named in `validation-summary.csv` (column `report_file`) and the trace tags in
  `docs/VALIDATION.md` both name the 2026-12-06 report (`opendss-2026-12-06.json`).

### C2. Three hosting-capacity methods run under criteria that are data with a stated source and a `to_verify` flag, including the PRODIST Module 8 duration criterion.

Evidence:
- Checklist: A3 (criteria fidelity), A6 (statistical reporting).
- Method and criterion shown by the row itself (`provenance/results-summary.csv`, columns `method` and
  `framework`): A-cigre_lv-prodist_m8_bt (deterministic, prodist_m8_bt) and C-cigre_lv-prodist
  (stochastic, prodist_m8_bt).
- DRP/DRC on a QSTS run: the row D-simbench_lv_rural1-drp-drc shows `method` = qsts but an empty
  `framework`, so provenance/results-summary.csv alone does not show the duration criterion (unverified
  from provenance). It is shown by the definition of the run in `protocol/protocol-v2.json` (group
  D_simbench_annual, field `args`: `--qsts-criterion prodist_m8_drp_drc`).
- Duration allowance against zero tolerance on three networks (the comparison named in the sentence of section
  1; hypothesis H1): runs D-simbench_lv_rural1-drp-drc and D-simbench_lv_rural1-tau0, and the same pair for
  simbench_lv_semiurb4 and simbench_lv_urban6, `method` = qsts; summary in
  `provenance/analysis/a5-v5-analysis.json` (hypothesis H1). Exploratory: checklist A1 (post hoc, DEV-04).
- Provisional counterpart, not headline: A-cigre_lv-en50160_envelope (`framework` = en50160_envelope in
  the row). That the criterion is `to_verify` = true is not shown by the row (unverified from provenance);
  it is the flag of the criterion definitions in `simulator/gridsense_sim/hosting_capacity/duration.py`
  and `limits.py`.
- Source and `to_verify` flag of the criteria as data: `simulator/gridsense_sim/hosting_capacity/limits.py`
  (frameworks) and `duration.py` (duration criteria), fields `reference`, `to_verify`, `verification`.
- Brazilian-feeder application of these criteria: **[pending]** (A8b, A8c, A9 not claimed).

### C3. Every reported number resolves to a result row under a hashed protocol file, and the sensitivity of the dominant assumptions is reported with its post hoc status.

Evidence:
- Checklist: A1 (frozen hypotheses; post hoc for v2 and v3), A2 (traceable numbers), A5 (sensitivity),
  A11 (reproducibility).
- `provenance/results-summary.csv`, columns `git_commit`, `protocol_sha256`, `result_sha256`; file
  `provenance/results-manifest.sha256`.
- Sensitivity runs (column `run`): G-cigre_lv-prodist-pf0.95 (power factor), H-cigre_lv-prodist-src1.04
  (source voltage), N-cigre_lv-prodist-trafo120 (transformer limit), O-cigre_lv-prodist-x0.10 (operating
  point), P-cigre_lv-prodist-src1.05 (source voltage at the band edge).
- Honest-failure rows: K-cigre_lv-prodist_m8_bt-x1.0 (`status` = baseline_infeasible, reported as a status,
  not as a capacity) and L-cigre_lv-prodist-n40 (stochastic, n and seed recorded).
- Status of the evidence: exploratory, see section 7.

## 7. Limits and pending items

- Results are exploratory and post hoc: the freeze of H1 to H5 came after v2 and v3 had run (DEV-04);
  protocol v5 was frozen before its hypotheses and qualification rules were written, so the v5 rules are
  post hoc (DEV-14); the ranking-stability threshold was chosen after the values were seen (DEV-16). None of
  this is a confirmatory test (`docs/HYPOTHESES.md`).
- Validation is a cross-check against OpenDSS: both engines read the same impedances, so a wrong line type
  in the source data would pass (`docs/VALIDATION.md`). No field measurements were used.
- The panel is European benchmark networks; the three illustrative networks of section 5 do not represent a
  population of feeders. Deterministic rows are a single solve (n = 1, no interval).
- Balanced positive-sequence model; the three-phase path is not cross-checked against OpenDSS; snapshots only
  in the cross-check.
- The PRODIST lower edge is a rounded 0.92 and the 100 % transformer loading limit is an engineering
  assumption without a Module 8 source (`docs/LITERATURE.md` section 5, `docs/REGULATORY_MAP.md`).
- EN 50160 rows are provisional (`to_verify`, the standard was not read).
- Comparison with the literature is apples-to-oranges and gives no validation of any absolute capacity.
- **[pending] BDGD:** no run on any real Brazilian feeder; the converter is not cross-validated (not against
  ANEEL's loss calculation, not against bdgd2opendss); the BDGD manual and the Module 10 text were not read;
  hypotheses H-BR1 to H-BR6 were frozen on 2026-12-06 (DEV-18, `docs/HYPOTHESES.md`) and no protocol v6 run exists yet; checklist A4 (a Brazilian
  feeder in the cross-check), A8b, A8c and A9 remain open; the comparison with bdgd2opendss,
  bdgd-tools and bdgdcase is a scope comparison from READMEs and code search, not a behaviour test.
- Anticipated objection, balanced core: Deliverable 3.6 (row 1 of `docs/LITERATURE.md`) reports that balanced
  single-phase modelling and 15 to 60 minute data underestimate PV impact. This is a stated limit of GridSense: the
  core is balanced and positive-sequence, the unbalanced module (`runpp_3ph`) is not cross-validated against
  OpenDSS, and the direction of the underestimation is inherited with no magnitude claimed. Resolution is a study
  variable (groups of protocols v2 and v3).
- Anticipated objection, adoption: a Brazilian thesis models PV adoption as a diffusion process (Abud, ambiguous
  reference, not read); GridSense draws random adoption per scenario. The stochastic estimator is a stated, bounded
  choice (`docs/HYPOTHESES.md`), not a claim about adoption dynamics.
- The duration-versus-snapshot contrast is not new in direction (Bartecka et al. 2020); the evidence here is the size
  of the effect under named criteria on three SimBench networks (exploratory, post hoc: DEV-04).
- Unverified in the state of the field: the UFAM hosting-capacity script, the bdgdcase code, the SBAI article
  of bdgd2opendss (`docs/STATE_OF_THE_FIELD.md`, sections 6 and 7).

## 8. References to write

- The published studies of section 3.1 and the works of section 3.3, with the exact bibliographic data of
  `docs/LITERATURE.md` (section 11 for the added works; Benzerga et al. 2021: venue and DOI from Crossref, to be
  checked on the IEEE page).
- bdgd2opendss, bdgd-tools (grei-ufc and eniocc), bdgdcase: repository, commit and access date 2026-12-05
  **[pending]**.
- pandapower; OpenDSS and OpenDSSDirect.py (versions as recorded in `docs/VALIDATION.md`).
- CIGRE LV benchmark (TF C6.04.02), SimBench, Kerber networks, Schutterwald grid, IEEE European LV test
  feeder: data to complete from `docs/DATASETS.md` and `simulator/gridsense_sim` network descriptions.
- ANEEL PRODIST Module 8 (and REN 956/2021 as checked in `docs/REGULATORY_MAP.md`); EN 50160 (secondary
  source only, provisional).
- Software citation: repository, release tag and archive DOI: to be created by the owner.
