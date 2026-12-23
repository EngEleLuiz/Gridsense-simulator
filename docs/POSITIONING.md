# Positioning, claim ladder and paper outline

Status: written for the judge checklist items A12 (contribution and paper outline), A13 (honest claims) and A14
(state of the field, here read as the international positioning of the README, the docs and the paper outline).
Nothing here is a result: it states what the repository supports, what it does not, and which sentence the authors
may use. The detailed JOSS / SoftwareX section layout is in [`paper/OUTLINE.md`](../paper/OUTLINE.md); the numbers
are not repeated here, they live in the tagged tables of [`VALIDATION.md`](VALIDATION.md) and
[`SENSITIVITY_RESULTS.md`](SENSITIVITY_RESULTS.md).

Two kinds of statement appear below. A statement that cites a file of this repository can be checked there. A
**statement by the authors** (marked as such) comes from the owner and has not been verified in this repository;
it needs a source before it goes into a paper (note 1 at the end).

## (a) Pitch

GridSense is an open research and benchmarking toolbox for the PV hosting capacity of low-voltage distribution
networks. It computes capacity with deterministic, stochastic and quasi-static time-series (QSTS) methods on
balanced positive-sequence pandapower models, and it treats the voltage criterion (including a duration rule, that
is, an allowed share of readings outside the band), the time resolution and the quantile of the stochastic
estimator as versioned inputs of a hashed protocol file instead of constants buried in code. Every number quoted in
the documentation resolves, through a trace tag, to a result row that records the git commit, the protocol SHA-256
and the device. The power-flow solver is cross-checked against OpenDSS on the benchmark networks that the
translation supports. It is not a compliance or interconnection-approval tool, and part of its shipped criteria is
still a provisional reading of the standards.

## (b) Scope and limitations

These are the same facts as the README section "Scope and limitations".

1. **Model.** GridSense models balanced, positive-sequence LV networks. A limited three-phase unbalanced module
   exists (`simulator/gridsense_sim/hosting_capacity/unbalanced.py`, pandapower `runpp_3ph`) and is NOT
   cross-validated against OpenDSS (`docs/VALIDATION.md`, "Limits of this validation").
2. **Use.** It is a research and benchmarking tool, not a compliance or interconnection-approval tool.
3. **Criteria status.** The authors' statement is that the shipped criteria are provisional readings of PRODIST
   Module 8, EN 50160 (weekly 95 % / 100 %) and ANSI C84.1 Range A (0.95-1.05 pu), and that the standards have not
   been read by the authors. The code agrees for two of the three and differs for the third:
   - EN 50160: `to_verify=True` in `limits.py` (`en50160_envelope`) and in `duration.py` (`en50160_weekly`); the
     standard was not read (the evidence is a secondary vendor sheet on the 1994 edition).
   - ANSI C84.1 Range A: `to_verify=True` in `limits.py` (`ansi_c84_range_a`); "ANSI C84.1 not read; edition and
     table unverified".
   - PRODIST Module 8: the code says `to_verify=False` (`prodist_m8_bt` in `limits.py`; `prodist_m8_drp_drc` and
     `prodist_m8_zero_tolerance` in `duration.py`; the two files of `protocol/criteria/`). The recorded evidence
     is that Annex 8.A (Tables 4 and 5) and items 26 and 28 were read in the text of Module 8 revision 13, through
     an Internet Archive snapshot of the ANEEL file (`docs/REGULATORY_MAP.md`). Caveats kept in the code: revision
     14 (REN 1.137/2025) was not read and is inferred unchanged; which table column is line-line and which is
     phase-neutral is inferred from the nominal designation; the lower band edge is a rounded value kept for
     continuity of frozen results. So the PRODIST bands are read, not "unread", but they carry these caveats and
     the PRODIST reading has not been checked by anyone else.
4. **No field data.** No result has been compared with field measurements or with a utility-confirmed capacity.
   The OpenDSS agreement checks the solver, not the model of a real network or a criterion.
5. **Benchmark panel.** The panel is seven European benchmark networks; it does not represent a population of
   feeders (`docs/STUDY_DESIGN.md`).
6. **Brazilian feeders (BDGD).** Four real feeders have been run under protocol v6 (`docs/RESULTS_V6.md`), as balanced
   equivalents not validated against field data; typical curves are not measurements (`docs/BDGD.md`).
7. **Capacity is not the regulatory limit.** No regulatory hosting-capacity definition was found in the texts read;
   the regulatory analogue is the no-flow-inversion limit of REN 1.000 Art. 73, which differs from a voltage and
   loading limited capacity (`docs/REGULATORY_MAP.md`). The transformer loading limit has no regulatory source.
8. **Hypotheses.** The hypotheses H1 to H5 and the v3 rules were frozen after the results of protocols v2 and v3 had
   been seen, and the qualification rules of the v5 sweeps were written after the v5 results (post hoc); the results
   of the SimBench panel are exploratory (`docs/HYPOTHESES.md`, DEV-04 and DEV-14).

## (c) Positioning against neighbouring tools and rules

### Neighbouring open tools

DISCO (NLR, formerly NREL; BSD-3-Clause; OpenDSS based) was read for this work through its PVSC 2022 paper, its
documentation, its licence and two of its source files, and not executed (`docs/LITERATURE.md`, 11.6;
`docs/STATE_OF_THE_FIELD.md`, section 8). It computes snapshot and QSTS hosting capacity, impact and upgrade cost.
Stochastic and QSTS hosting capacity are therefore available in an open tool other than GridSense, and GridSense makes
no claim to the contrary. What DISCO is stronger at is stated in `docs/STATE_OF_THE_FIELD.md`, section 8, with its
reading status. Statement by the authors, not inspected in this repository: pandapower (Fraunhofer IEE and
University of Kassel) and Power Grid Model (Alliander, LF Energy) are neighbouring open tools. GridSense is built on
pandapower and uses OpenDSS only as an independent reference in its cross-check. No capability comparison with these
two is made here, because their code was not read for this work (note 1).

What the repository does support is the scope comparison with open BDGD converters (`docs/STATE_OF_THE_FIELD.md`,
inspection of 2026-12-05, no tool executed): bdgd2opendss, bdgd-tools and bdgdcase are MIT-licensed converters to
OpenDSS, and among those three none ships a hosting-capacity method. GridSense makes no claim of novelty in BDGD
conversion.

### Rules and practice

- **Capacity transparency, not a method (statement by the authors).** EU law (Directive 2019/944, art. 31(3) and
  art. 6a) requires capacity transparency; it does not prescribe a calculation method.
- **No duration criterion for hosting capacity in force (statement by the authors).** No EU or US rule or DSO was
  found that uses a weekly EN 50160-style duration criterion for hosting capacity. The research precedents are
  Bartecka (2020) and the ENWL / University of Manchester LVNS work, and both are cited in `docs/LITERATURE.md`, section 11, from the
  reading notes (neither is reproduced here, and the statement above stays a statement by the authors).
  Bartecka et al. apply the EN 50160 weekly rule (a violation counts above 5 % of the 10-minute segments) in a
  time-series run on one feeder (`docs/LITERATURE.md`, 11.1). Deliverable 3.6 is row 1 of `docs/LITERATURE.md`; it
  applies the EN 50160 per-customer check to daily profiles, and the text read does not show a weekly profile (11.2).
- **Duration-like mechanisms in practice are energy- or contract-based (statement by the authors):** the German
  EnWG 11(2) rule of 3 % annual peak curtailment, NGED curtailment hours, the Dutch 85 % guaranteed hours and
  Enedis non-injected energy.
- **Brazil (repository).** PRODIST Module 8 counts readings outside the band over 1008 ten-minute readings (DRP and
  DRC, item 28). That is a voltage-quality compliance rule and not a hosting-capacity rule; the repository uses it
  as one of the criteria of a study (`docs/REGULATORY_MAP.md`).

Consequence for the wording: the duration criterion of GridSense is a research instrument to measure how much the
rule, the resolution and the quantile change the answer. It does not reproduce a hosting-capacity rule that a
regulator or a DSO applies today, and the documents must not say it does.

## (d) Claim ladder

The ladder is the owner-approved structure of what a result of this repository may be said to be. A level counts only
when every lower level holds. Markers: **SUPPORTED TODAY**; **PARTIALLY SUPPORTED TODAY** (the evidence exists but
is thinner than the level says, the limit is named); **NOT SUPPORTED YET**; **NOT SUPPORTED** (and out of scope).
Before a marker was written, each of levels 0 to 3 was checked against the repository; "Checked" says what.

### Level 0: the software runs and its tests pass. SUPPORTED TODAY

- Evidence: the simulator test suite (`simulator/tests/`), CI workflow `.github/workflows/tests.yml` (hygiene, lint,
  simulator tests on Linux and Windows, e2e).
- Checked: the simulator suite was run locally on this branch (the code is that of origin/main; only documents differ), with `test_validation_opendss.py`
  left out because the OpenDSS native library aborts the interpreter on the Windows host used (the file is meant to
  run where OpenDSS installs, as in CI). The CI result itself was not readable from here, and the OpenDSS test
  file was not run here.
- The three-phase unbalanced module has tests (`test_hc_unbalanced.py`) and is not cross-validated, so it supports
  level 0 and no level above it.

### Level 1: the solvers agree with a reference solver on the benchmark panel. SUPPORTED TODAY (scope stated)

- Evidence: `docs/VALIDATION.md` (pandapower against OpenDSS, same limits, scope, allocation and bisection; voltages,
  loadings and capacity compared in three states), `scripts/validate_against_opendss.py`,
  `provenance/validation-summary.csv` (twelve rows with status ok, two with status unsupported).
- Checked: the six single-source panel networks agree for both criteria; `lv_schutterwald` (14 external grids) is
  excluded and says so. The marker is not weakened because the scope is written into the level: it covers six of
  the seven panel networks, deterministic snapshots and balanced models only. The QSTS search logic, the stochastic
  estimator and the three-phase path are not cross-checked; the four BDGD feeders of protocol v6 are cross-checked
  separately, as balanced equivalents ("BDGD feeders" in `docs/VALIDATION.md`). Both engines read the same
  impedances, so a wrong line type would pass.

### Level 2: criteria, resolution and quantile are versioned data and the studies are pre-registered. PARTIALLY SUPPORTED TODAY

- Supported half (the inputs): the criterion is data (`protocol/criteria/*.json`, `--qsts-criterion-file`, the
  `reference`, `to_verify` and `verification` fields of `limits.py` and `duration.py`); the quantile is the
  `stochastic_alpha` entry of the fixed parameters of `protocol/protocol-v2.json`; the resolution is a study group
  (hourly runs in v2, block-averaged 5-minute runs in group I of v3). The protocol files are hashed, and for
  v2 to v5 the commit that last changed each protocol file is an ancestor of the commit recorded in the result rows
  (checked with `git merge-base --is-ancestor`; for v5 they are the same commit). For v2 to v4 the recorded commit is
  a later merge commit, so this shows consistency with a freeze before the runs, not a proof of it.
- Thin half (the pre-registration): `docs/HYPOTHESES.md` is post hoc for protocols v2 and v3 (DEV-04) and the
  qualification rules of the v5 sweeps and the ranking threshold were written after the results (DEV-14, DEV-16).
  Only H-BR1 to H-BR6 were frozen before their runs (protocol v6, `docs/RESULTS_V6.md`). `protocol/frozen.sha256`
  does not exist yet; the freeze is the git history plus the protocol hash in every run marker. So the inputs are
  fixed in advance and the hypotheses of the SimBench panel are not pre-registered. The sentence of section (f)
  therefore does not call the hypotheses pre-registered, and marks the H1 result as exploratory and post hoc.

### Level 3: results are reproducible and traceable to commits and input hashes. PARTIALLY SUPPORTED TODAY

- Supported half (traceability): `scripts/check_traceability.py` (a tag must resolve to a result row with git
  commit, device, protocol id and a protocol hash equal to the file now), `provenance/results-summary.csv` (222 rows
  with commit, protocol hash and result hash), `provenance/results-manifest.sha256`, series manifests with the
  SHA-256 of every raw file, `environment.lock.txt`.
- Thin half (reproducibility): the result files are git-ignored, so a third party can run the checker only after
  re-running the protocols or receiving the files; the README gives a fresh-clone procedure for one headline table
  but no dated line recording that someone ran it (none in `CHANGELOG.md`); PyTorch is not pinned, so the runs with
  the torch backend are outside the lock; `provenance/results-summary.csv` records one commit for v2 to v4 while the
  README names another commit for the v2 rows, and this was not resolved here. Checked here: the checker run on this
  machine reported only "no result row" and "report not found" problems, all for the result directories that are
  absent here (validation and protocol v5); it checked the rows of v2 to v4 that are present and found no other
  problem.

### Level 4: the shipped criteria are verified against the text of the standards. NOT SUPPORTED YET

- EN 50160 (both criteria) and ANSI C84.1 are `to_verify=True` and not read. PRODIST Module 8 Annex 8.A was read in
  revision 13 (`to_verify=False`) with the caveats listed in (b) item 3: revision 14 unread, column assignment
  inferred, lower edge rounded. The transformer loading limit has no regulatory source. As long as one shipped
  criterion is unverified, this level is not met.

### Level 5: validation against field measurements or utility-confirmed hosting capacities. NOT SUPPORTED YET

- No field measurement and no utility-confirmed capacity is used anywhere. `docs/LITERATURE.md` compares published
  values as an order-of-magnitude bracket and says it is not a validation.

### Level 6: use for compliance or interconnection approval. NOT SUPPORTED, out of scope

- GridSense is a research and benchmarking tool. No result may be used for compliance or for approving an
  interconnection.

## (e) Paper outline

Working title: "GridSense: hosting capacity with the duration rule, the resolution and the quantile as versioned
inputs". Section layout (statement of need, state of the field, functionality, validation, limits) is in
`paper/OUTLINE.md`; this section fixes the argument.

1. **Problem.** Published hosting-capacity numbers differ by criterion, operating point, allocation rule, source
   voltage, resolution and quantile, and a reader can rarely trace a number to a run (`docs/LITERATURE.md`, section
   1). Duration rules (weekly shares of readings outside the band) are used in research but not found in
   hosting-capacity practice (c).
2. **Method.** Deterministic, stochastic and QSTS capacity on pandapower models; a duration criterion with
   attribution of the violation to PV; protocol files with SHA-256 and a resumable executor; trace tags resolved by
   `check_traceability.py`.
3. **Criteria as data.** Each criterion carries its source and a `to_verify` flag (`limits.py`, `duration.py`,
   `protocol/criteria/`); a name is never reused for other numbers. The status of each criterion is stated, EN 50160
   rows being provisional.
4. **Results on the SimBench panel.** The seven-network panel (three SimBench grids, two Kerber grids, CIGRE LV and
   the Schutterwald grid): the capacity under each criterion, the effect of resolution, quantile and source voltage
   on the capacity and on the ranking of networks. Numbers are inserted with trace tags from
   `docs/SENSITIVITY_RESULTS.md`; all are exploratory and post hoc, and the panel is "illustrative", not a
   population.
5. **Limits.** Everything in (b), plus the thin halves of levels 2 and 3, and one anticipated objection: Deliverable
   3.6 of the ENWL / University of Manchester project reports that balanced single-phase modelling and coarse time
   resolution underestimate PV impact (`docs/LITERATURE.md`, 11.2). GridSense's answer is that this is a stated limit:
   the core is balanced and positive-sequence, the unbalanced module is not cross-validated, and the direction of the
   underestimation is inherited with no magnitude claimed. Resolution is a study variable of the protocols (groups of
   v2 and v3), not a constant.

### Contribution claims (at most three)

Evidence IDs are items of the judge checklist; whether an item currently passes is decided by the judge,
not by this outline.

- **C1. The criterion, including its duration rule, the resolution and the quantile, are explicit versioned inputs
  of a capacity study, each criterion with its source and verification status.** Evidence: A3 (criteria fidelity;
  the status of each criterion is stated, EN 50160 stays provisional), A1 (freeze order and post hoc status are
  logged), A5 (sensitivity of the dominant assumptions, including resolution and quantile groups).
- **C2. Every number reported resolves to a result row with commit, protocol hash and device, and the result files
  have a checksum manifest.** Evidence: A2 (traceable numbers), A11 (reproducibility; the fresh-clone run is the open
  part).
- **C3. The solver is cross-checked against an independent engine on the supported benchmark networks, with the
  limits of the check stated.** Evidence: A4a (panel agreement), A4b (converted Brazilian feeders, cross-checked as balanced
  equivalents, outside this claim), A10 (threats to validity: balance, snapshots, benchmark representativeness).

### Related work and position

| Work | What it does (as read in this repository) | Position of GridSense |
|---|---|---|
| Navarro Espinosa and Ochoa (2014), ENWL LV Network Solutions, University of Manchester (`LITERATURE.md` row 1 and section 11, entry on the ENWL deliverable) | Monte Carlo on 128 real UK LV feeders, unbalanced OpenDSS, five-minute daily profiles, EN 50160 per-customer check; reports that balanced modelling and 15 to 60 minute data underestimate PV impact | A similar criterion, not a weekly series; GridSense adds versioned, hashed protocols and traceable rows, has no field feeders, and its balanced core inherits the underestimation reported there (stated limit) |
| Bartecka, Barchi, Paska (2020), Energies 13(10) 2524 (`LITERATURE.md` section 11, entry Bartecka; full text read) | One real ENWL feeder, three-phase OpenDSS, one typical week, EN 50160 weekly duration rule against a snapshot; the time-series capacity is higher | The closest published analogue of the duration-versus-snapshot contrast. The direction is not claimed as new; GridSense adds named versioned criteria, a panel, a quantile estimator and traceable rows, and has no storage study |
| Hartvigsson et al. (2021), Renewable Energy 171 | National averages from modelled generic LV grids (`LITERATURE.md` row 2) | GridSense uses named benchmark networks; a coincidence of one value is not agreement |
| Deakin et al. (2019), IEEE PES General Meeting | Stochastic hosting capacity with a linearised three-phase model (`LITERATURE.md` row 5) | Different adoption model; GridSense reports a quantile of the critical penetration; only the ordering stochastic below deterministic is common |
| Wajahat et al. (2019), Energies 12(15) 2964 | CIGRE LV capacity as the limit of a performance index (`LITERATURE.md` row 3) | Not comparable: other criterion and network variant |
| Benzerga et al., University of Liege (ORBi 2268/262549) | Energy-spilled criterion on random configurations (`LITERATURE.md` row 9) | An energy-based, duration-like criterion; GridSense counts readings, not energy |
| Ali et al. (2025), ACM SIGENERGY Energy Informatics Review | Optimal siting on a real Swiss grid (`LITERATURE.md` row 6) | Bracket only; GridSense uses load-proportional allocation |
| bdgd2opendss, bdgd-tools, bdgdcase (`STATE_OF_THE_FIELD.md`) | Open BDGD to OpenDSS converters; no hosting-capacity method found at the date of inspection | No novelty claim in conversion; GridSense adds capacity methods and traceable protocols |
| Wang et al. (2022), IEEE PVSC, and the DISCO repository (`LITERATURE.md` section 11, entry DISCO; paper and documentation read, code not run) | Open, OpenDSS-based, BSD-3-Clause; snapshot and QSTS hosting capacity, impact, upgrade cost; stochastic multi-point snapshot method; parallel on a cluster | The reading note expects it to be stronger on upgrade cost, scale and maturity (and, not verified as capabilities, on native three-phase modelling and volt-var and volt-watt controls). GridSense differs in named versioned frameworks with a duration or percentile rule, LV benchmark networks, frozen protocols and traceability, and a single-machine run; these are differences of design, not a ranking |
| Benzerga, Bahmanyar, Derval, Ernst (2025), IEEE Access 13 (`LITERATURE.md` section 11, entry Benzerga; full text read) | A formal definition of hosting capacity, with a duration condition and a probability threshold; reviews static studies | Vocabulary, not a tool: each GridSense estimator can be written in its terms |
| Mousa, Mahmoud, Lehtonen (2024), IEEE Access 12 (likely paper, to be confirmed; `LITERATURE.md` section 11, entry Mousa) | Narrative review of methods and tools; standards listed as fixed bands | Overview only; no numbers taken from it |
| Almeida Neto (2023), PhD thesis, University of Sao Paulo (`LITERATURE.md` section 11, entry Almeida Neto; full text read) | Five real LV networks from BDGD, one per distributor, solved in OpenDSS against the PRODIST Module 8 bands; one compensation scenario; not a hosting-capacity search | Prior BDGD-to-OpenDSS work: no novelty is claimed in conversion; GridSense adds capacity estimators and traceable protocols and has run four real BDGD feeders as balanced equivalents |
| Abud (2023), ambiguous: a PhD thesis, a Monte Carlo review and a journal paper (`LITERATURE.md` section 11, entry Abud) | Adoption modelled with a diffusion model for hosting capacity in LV networks (from snippets; not verified) | Not read: the thesis must be obtained. GridSense's random adoption is a stated, bounded choice |
| pandapower, Power Grid Model (statement by the authors) | Neighbouring open tools (c) | pandapower is the engine; Power Grid Model was not inspected, so no comparison is written |

The reading notes behind `LITERATURE.md` section 11 are local and git-ignored; section 11 records what each work says
and how far it was read. Widen et al. (2010) is not in this table because its content is not verified, and "Duque et
al. (2024)" because the reference was not identified.

## (f) The sentence for the claim of contribution

Use this sentence, and no shorter or stronger form. It describes what the repository does and the comparison that
the sentence is about; it makes no claim of priority (it does not say first, only or unique):

> GridSense is a transparent benchmark and method layer for voltage-quality hosting capacity with versioned, standards-parametrised criteria (the EN 50160 and ANSI C84.1 readings are provisional) and results traceable to commits and input hashes; on three SimBench low-voltage networks it measured how the PRODIST DRP/DRC duration allowance changes the QSTS capacity against zero tolerance (hypothesis H1, exploratory and post hoc).

What the repository backs, word by word:

- "Versioned, standards-parametrised criteria": the criteria are named, versioned frameworks, each with a source and
  a `to_verify` flag (`limits.py`, `duration.py`, `protocol/criteria/`). The parenthesis in the sentence is there
  because EN 50160 (both criteria) and ANSI C84.1 are `to_verify` and the standards were not read (level 4); only
  the PRODIST Module 8 reading has been read, with the caveats of (b) item 3.
- "Transparent" and "traceable to commits and input hashes": the protocol files are hashed and fixed in the git
  history before the results are cited, and every cited number resolves to a result row (level 2 supported half,
  level 3 supported half). The sentence does not say "reproducible": the result files are git-ignored, PyTorch is not
  pinned and no re-run by a third party is recorded (level 3, thin half).
- "Measured how the PRODIST DRP/DRC duration allowance changes the QSTS capacity against zero tolerance, on three
  SimBench low-voltage networks": hypothesis H1 of `docs/HYPOTHESES.md` compares the annual QSTS capacity under the
  PRODIST Module 8 duration allowance (DRP and DRC) with the zero-tolerance capacity (no reading outside the band) on
  `simbench_lv_rural1`, `simbench_lv_semiurb4` and `simbench_lv_urban6` (protocol v2, group D). The result is recorded
  in `provenance/analysis/a5-v5-analysis.json` and `provenance/results-summary.csv`: the allowance raises the capacity
  in all three networks, by between about 2 % and about 10 %. This is the only duration comparison the sentence
  covers. The weekly EN 50160 criterion is a different duration criterion with other gaps (it is provisional, and its
  group D runs in `provenance/results-summary.csv` are not part of H1); the sentence says nothing about it, and the
  documents must not generalise "the duration criterion" from H1. The comparison is exploratory and post hoc: the
  hypotheses were written after these results had been seen (DEV-04), n is three networks, and the smallest
  attainable Wilcoxon p for n = 3 is 0.25. It covers no Brazilian feeder and no field data.
- The direction of the effect is not new. Bartecka et al. (2020) report a higher capacity from a time-series run with
  a weekly duration rule than from a snapshot on one ENWL feeder (`LITERATURE.md`, section 11). The documents must
  not present the sign of the difference as a finding of GridSense. What the repository records is the size of the
  difference between the duration allowance and zero tolerance on the same series, under named, versioned criteria,
  on three networks, with traceable rows.
- The sentence says nothing about accuracy, field validity or regulatory validity (levels 4 to 6), and it does not
  rank GridSense against other tools: DISCO, for example, computes snapshot and QSTS hosting capacity
  (`STATE_OF_THE_FIELD.md`, section 8).

## Notes

1. The statements marked as statements by the authors (EU and US rules, DSO practice, pandapower and Power Grid Model
   as neighbouring tools) come from the owner and are not verified in this repository; source to be added before
   any of them is used in a paper. No citation or URL has been invented for them. The Bartecka reference and DISCO,
   earlier in this list, have since been read (`docs/LITERATURE.md`, 11.1 and 11.6).
