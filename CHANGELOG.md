# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the
project aims to follow [Semantic Versioning](https://semver.org/). The Python package
(`simulator/pyproject.toml`) is at `0.1.0`; no release has been tagged yet, so everything
below is listed by development phase under `Unreleased`. Dates are commit dates. Per-phase
details live in `docs/CHANGES_*.md`.

Frozen artefacts (`protocol/protocol-v1.json`, `protocol-v2.json`, `protocol-v3.json`,
`protocol-v4.json`, `protocol-v5.json`, `docs/HYPOTHESES.md` once frozen) are never edited; new experiments get a new protocol version.

## Release plan

Proposed tag: `v0.1.0`, matching `version = "0.1.0"` in `simulator/pyproject.toml` and
`version: "0.1.0"` in `CITATION.cff` (proposed, unreleased). Nothing is tagged yet apart from
`protocol-v1`, which marks a frozen protocol, not a software release.

Criteria for cutting `v0.1.0` (all must hold on the commit to be tagged):
- Gates G1 to G6 pass: tests green with no new skips, frozen protocol files untouched, no raw or
  licensed data committed, English-only text, lint clean, nothing pushed or tagged before the owner does it.
- Checklist item A2 (traceable numbers) is PASS:
  `python scripts/check_traceability.py --results data/protocol-v2 data/protocol-v3 data/protocol-v4 data/validation --docs docs --require-tags`
  exits 0.
- A4 (solver validation current) and M7 (release engineering) are PASS.
- This changelog has its `Unreleased` entries moved under a `## [0.1.0] - <date>` heading, and
  the `CITATION.cff` author and release metadata are filled in by the owner.

The owner creates the tag (for example `git tag -a v0.1.0 -m "GridSense 0.1.0"` on the verified
commit) and pushes it.

## [Unreleased]

### Added
- Protocol v7 draft: the benchmark evaluator (`v7-draft-2`) also reports, as a secondary exploratory metric, the capacity with only the voltage limits and with only the thermal limits enforced, each with its binding constraint and baseline status; the combined capacity is unchanged. Post hoc for the four v6 feeders.
- Protocol v6 results record (`docs/RESULTS_V6.md`) and the H-BR2 evaluator in `scripts/analyze_protocol.py` (DEV-24): g per feeder from the group R runs, replacing the fixed `untested` decision; H-BR6 stays untested. `check_traceability.py --strict-tables` no longer reads the digits of a SHA-256 or of a run name in inline code as an untagged number.
- Protocol v7 draft generator (`scripts/build_protocol_v7_draft.py`, `docs/PROTOCOL_V7_DRAFT.md`): verifies the v6 file hashes first, decides each European slot by readiness only (loader, licence manifest, OpenDSS cross-check at 1e-3 pu) with a pre-declared fallback, and writes `docs/drafts/protocol-v7-draft.md` and `docs/drafts/v7-freeze-checklist.md`. New origin-blind evaluator `benchmark_evaluator.evaluate_network(net, config)` (main 0.95-1.05 pu, S1 1.10 pu, S2 EN 50160 weekly, `to_verify`) with a test that fails on any origin branch; panel manifest `data-manifests/panel-v7.json`. No protocol file is touched.
- European single-transformer LV loaders (A4b, M9): SimBench `1-LV-rural2`, `rural3` and `semiurb5` (`--0-no_sw`) through the installed package, checked against OpenDSS at 1e-3 pu (largest difference about 3e-5 pu); loaders for the Porto XLSX (Zenodo 8274780; fails when the declared base differs from the transformer rated 420 V by more than 1 percent unless `base_verified`), the four Norwegian per-unit grids (Zenodo 14528192; refuses until `nominal_voltage_ll_v` and `base_verified` are set), the Mendeley 685vgp64sm OpenDSS system (median-customer transformer, neutral flattened) and a local ENWL copy (merged feeders, never downloaded or stored), in `eu_loaders.py`, `eu_dss.py` and `eu_manifest.py`. One licence manifest per source under `data-manifests/eu/` (ENWL `pending_permission`); `scripts/validate_eu_networks.py` writes the per-network maximum voltage difference with a fixed tolerance. The Porto, Norway, Mendeley and ENWL loaders were written without the real files and are tested on synthetic fixtures only; their manifests leave hashes, versions and licences for the owner (`docs/EU_NETWORKS.md`).
- European licence manifests readiness (A4b, M9): every `data-manifests/eu/` manifest now records owner, url, retrieval date (2026-12-23) and version from the package or the primary page; the licence is quoted as stated (SimBench `Open Database License`, Mendeley 685vgp64sm `CC BY 4.0`, the two Zenodo records CC BY 4.0) or recorded as not found with the pages checked and the access date, never inferred, redistribution `not_allowed` without a stated licence. The Oviedo slot of `data-manifests/panel-v7.json` now names the Mendeley 685vgp64sm record (`eu_mendeley_median`), so the primary is reported as missing files and the Schutterwald fallback applies; the owner regenerates `docs/drafts/`. Tests: `simulator/tests/test_eu_manifest_readiness.py`.
- LV network descriptors and provenance tables (A2, A8b): `gridsense_sim/descriptors.py` (`describe_network`, one entry point for a single-transformer network from the BDGD converter or any loader: topology, impedance path, Thevenin impedance and short-circuit figures at the highest-impedance bus, voltage sensitivity, phase and conductor shares, base case without generation; a loop is reported through the cyclomatic number and never raises) with `scripts/describe_networks.py`, and one schema-validated provenance table per data source under `docs/characterization/` (`gridsense_sim/characterization.py`; unknown classes and element types without a row fail validation; unconfirmed statements are `to_verify`). Descriptors of BDGD networks are written only under git-ignored `data/`. No solver, converter or evaluator behaviour changed (`docs/CHARACTERIZATION.md`).
- BDGD feeder cross-check against OpenDSS (A4b): `scripts/validate_bdgd_against_opendss.py` converts BDGD feeders with the loader (same `--bdgd-*` options as the study runner, now defined once in `gridsense_sim/bdgd/cli_options.py`), solves the balanced equivalent with pandapower, the batched solver and OpenDSS, and reports the largest bus-voltage difference and the percent difference of the deterministic hosting capacity as text and deterministic JSON (counts and metrics only; exit 0 when reported, 2 on invalid input; optional `--tolerance-pu` only adds a line); `hosting_capacity_with_opendss` gained `nominal_pair`. It validates the solver on the balanced equivalent, not the real feeder or the converter; the 1e-3 pu tolerance is a proposal for the owner and no feeder result exists yet (`docs/VALIDATION.md`, "BDGD feeders").
- QSTS series from typical curves (A8a, A10): `gridsense-bdgd series` writes a `--qsts-series` file (the Phase 7 series format: one aggregate `load_mult` plus the PV column of a `--pv-from` series; the per-consumer matrix goes to `<stem>.per_load.parquet`) from the `CRVCRG` curves of one explicit day type, each consumer scaled to a mean of its annual energy / 8760 h in per unit of the loader's nominal load. Consumers without a curve, an unknown day type and a duplicate, blank, negative or all-zero curve are refused (`--flat-without-curve` opts into a flat series), and only counts are reported. A result on it is a typical-curve sensitivity case, not a validation against measured load (`docs/BDGD.md`, "QSTS series from typical curves"; threats to validity in `docs/STUDY_DESIGN.md`).
- Nominal pair for every estimator and per-feeder series (A8c, A1): `scripts/run_hosting_capacity_study.py --nominal-pair` now also applies to the stochastic and the QSTS estimators, with the band of the pair entering their voltage limits as in the deterministic search (default none, so existing runs, frozen protocols and committed results are unchanged; still needs `--framework prodist_m8_bt` and is still rejected for three-phase networks); it does not choose a duration criterion, which `--qsts-criterion-file` still decides. A duration criterion keeps its name when the pair leaves its band unchanged and becomes `<name>@<pair>` when the band is replaced; `scripts/analyze_protocol.py` lists such rows under "Criterion with a replaced band" instead of leaving them out. `scripts/build_protocol_v6.py` accepts `qsts_series` as one path, null, or an object keyed by `transformer_id` with one series file per feeder (a feeder without an entry keeps group R unexpanded and listed in `groups_not_expanded`; an unknown key is an error). The builder does not pass the pair to stochastic and QSTS runs yet; `docs/PROTOCOL_V6_PLAN.md` gaps 2 and 4 to 9 now state what is implemented and what remains an owner decision.
- Protocol v6 builder (A8c, A1): `scripts/build_protocol_v6.py` expands the run templates of the partially filled `protocol/protocol-v6.json` over its feeders, with the owner's values read from a separate `--params` JSON file (schema in `docs/PROTOCOL_V6_PLAN.md`), into `protocol/protocol-v6.expanded.json` in the runs format of v5 (never over `protocol-v6.json`, refused while any `<OWNER` remains, `--check FILE` as in v5); every deterministic run gets the `--nominal-pair` of its feeder's secondary kV, and the criterion of the runs that cannot take it (stochastic, QSTS) is listed in `criteria_by_pair` and recorded as open points 7 to 11 of the plan, not chosen.
- BDGD voltage class per source (A8a, A8b): `docs/BDGD.md` documents that the shortlist no longer defaults the LV level to 0.38 kV; `lv_kv` comes from the sources file, `--lv-kv` or `--assume-lv-kv` (recorded as assumed), otherwise the source is refused and not ranked. The tool records `dominant_secondary_kv`, `dominant_secondary_share`, `transformers_read` and `lv_kv_source` per source, and a shortlist mixing 380/220 V and 220/127 V networks needs an explicit statement in the selection rule from the owner.
- BDGD consumer-voltage check (A8a, A8b): `bdgd/voltage.py` carries the `TTEN` code-to-volts table (BDGD manual revision 2, 2022; the 2025 edition was not read) and a consumer is consistent with a nominal system when its `TEN_FORN` volts equal the line-line or the phase-neutral voltage; other and unknown codes stay `CONSUMER_VOLTAGE_CODE_MISMATCH`, now listing the offending codes with their volts. The line-line/phase-neutral type per code is inferred (`docs/BDGD.md`).
- BDGD `TTEN` table against the current manual (A8a, A9): `bdgd/voltage.py` and `docs/BDGD.md` now cite revision 5 (in force 2026-03-01, Annex II 2.17.3, UCBT p. 44, item 2.2.6.14) instead of the 2022 copy (the current revision table lists the 2022 act as revision 1, so the earlier "revision 2" label is likely wrong); codes 0 to 23 are unchanged and the MV/HV codes 103 to 109 (11, 11.5, 13, 20, 68, 85, 440 kV) are added as `TEN_FORN_VOLTS_MV_HV`, rejected for LV consumers like any other non-system code. Still unverified: the line-line/phase-neutral type per code, the meaning of "when applicable", code 22 under 0.22 kV transformers, codes 24 to 102 (not compared) and code 110 (only in an ANEEL SQL script, not added).
- BDGD licence and data policy (M9): `docs/BDGD.md` records the ODbL 1.0 licence named on the ANEEL open-data page (read 2026-12-07), the project's own attribution notice and where it must appear, the manifest-only policy (no BDGD data, extracted feeder network files or vendor PDFs committed), the interpretation, not legal advice, that published feeder-level network files would likely be a derivative database, and five open points for the owner to verify.
- BDGD quality report (A8a): `ZERO_LOAD_CONSUMER` (warning), `MISSING_PHASE_CODE` (warning) and `UNDECODED_RATING_CODE` (error, the build still raises `BdgdBuildError`, now carrying the `report`) are reported instead of dropped or defaulted silently; the synthetic fixture gains opt-in `defects`, the clean fixture is unchanged.
- Brazilian feeder shortlist (A8b, DRAFT): `scripts/bdgd_shortlist.py` ranks candidate single-transformer LV networks of several BDGD releases by a draft rule (docs/BDGD.md, "Selection of the Brazilian feeders"; thresholds are proposals and CLI parameters, the rule is not adopted until the owner commits it and logs the deviation) and writes manifests only under `data-manifests/` (source, date, SHA-256, rank, pass/fail per criterion, quality counters; no data values); exits 1 when no valid shortlist exists. Tests use the synthetic fixture only.
- Study runner (A1): `scripts/run_hosting_capacity_study.py` gained `--nominal-pair` (`220/380`, `127/220`, `230/400`; default none, so existing runs and results are unchanged), which passes the `nominal_pair` band of `limits_for` to deterministic runs with `--framework prodist_m8_bt`, for the two bases of H-BR1; the row records `prodist_m8_bt@220/380` in `criterion_framework` and `params.nominal_pair`, with no new report column. Group Q of `protocol/protocol-v6.skeleton.json` uses it. No protocol was run.
- Protocol v6 skeleton (A1): `protocol/protocol-v6.skeleton.json` names the run groups Q to X for the frozen hypotheses H-BR1 to H-BR5 (H-BR6 listed as untested), with the feeder-dependent values as `<OWNER: ...>` placeholders, and `docs/PROTOCOL_V6_PLAN.md` gives the mapping, the open parameters, the freeze procedure and the runner gaps; it is a draft, nothing is frozen and no protocol v6 run or file exists.
- Ranking-stability wording (A5, DEV-19): `docs/SENSITIVITY_RESULTS.md` section 6 now states, per sweep and per level, whether the ranking is "stable" or "not stable" under the post hoc threshold 0.8, as an exploratory reading (DEV-16, DEV-17); wording only, no number or threshold changed, and `docs/HYPOTHESES.md` gained the deviation-log row DEV-19.
- H-BR freeze (A1, DEV-18): the hypotheses H-BR1 to H-BR6 were frozen on 2026-12-06 in `docs/HYPOTHESES.md` (commits 2994650 and 9bcd29a) before any protocol v6 file or Brazilian result exists; the v2 and v3 post hoc status (DEV-04) and the v5 post hoc rules (DEV-14 to DEV-17) are unchanged.
- CI coverage (M10): the simulator job collects branch data and, on every OS of the matrix, fails when either the line or the branch coverage of `gridsense_sim.hosting_capacity`, `gridsense_sim.bdgd` or `gridsense_sim.datasets` is below 80%, printing both figures per package to the log and the job summary; the global floor stays at 80% line coverage. New tests cover the validation, CLI and input-rejection paths that kept those packages under the branch floor.
- Study report (M2): `scripts/run_hosting_capacity_study.py --report-dir DIR` writes `report.csv` (one row per method: capacity, criterion framework and band, binding constraint, operating point, tolerance, existing-PV policy, network file SHA-256, git commit) and `report.html` (the same table plus the assumptions of each row) for any network, including a BDGD feeder from `--network-file`. Stochastic rows name the most frequent binding constraint; a run that reached no limit says so; failed methods keep their status. Files are byte-identical for the same records. Tests in `simulator/tests/test_study_report.py`.
- Ranking change under the sweeps (A5): `docs/SENSITIVITY_RESULTS.md` (Kendall tau-b of the network ranking by `lambda_max` against the v2 group A base, per level of groups N, O, P of protocol v5 and G, H of v3, from the committed provenance summary; tagged per-network values at the extreme levels; limits: n = 7, ties inside the 0.01 bisection tolerance, post hoc). Result: ranking unchanged under the operating point (tau-b 1.00 at every level), a change of ranking under the transformer limit (tau-b 0.71 to 0.81) and the power factor (0.71), and the largest change under the source voltage (tau-b from 0.81 down to -0.24). "Ranking unchanged" and "change of ranking" here describe tau-b values, not a verdict. A5 was NOT satisfied when this entry was written (the verdicts were added later: see the DEV-17 entry below). No ranking-stability threshold was set then (the owner set one afterwards, post hoc: see the DEV-16 entry below), and the analyzer report on the protocol-v5 results has not been regenerated on this machine (the protocol-v5 result directory is absent here). `docs/HYPOTHESES.md` gained the deviation-log row DEV-14 and the section "POST HOC: Sweep qualification rules for groups N, O, P" (written after the v5 results were seen; no numeric threshold at that date; no old row edited). The v5 tags of the new file (79) cannot be resolved by `scripts/check_traceability.py` without the protocol-v5 result directory; they were compared by hand with the committed provenance rows and all match.
- Protocol v5 hash (A5, DEV-14): the subject of the freeze commit f700c2c carries the placeholder `<paste the hash printed above>` instead of the hash. The SHA-256 of the committed `protocol/protocol-v5.json` is `bf1a29fe19f7d8c222e1abbef68ec9b8e52131eccd45c9f1964bacf5010e61c9`, the value recorded by every protocol-v5 result row. The commit message is not edited; this line and DEV-14 record the value.
- Methods mix in groups G and H (A5, DEV-15): the ranking is formed per method, each level against the baseline its run names. The G and H tau-b of `docs/SENSITIVITY_RESULTS.md` are those of the deterministic series (7 networks); the annual runs of the three SimBench networks at G 0.92, H 0.98 and H 1.02 are a separate 3-network series, and a mixed-method ranking is shown only as a labelled variant that is not used.
- Literature and regulation documents (A7, M6, M8): `docs/LITERATURE.md` (published LV hosting-capacity values against GridSense, with traced GridSense numbers and the limits of the comparison; the Wajahat et al. row is classified not comparable, with a qualitative explanation (performance-index limit with an unprinted threshold, different network) and no GridSense run on that network), `docs/STATE_OF_THE_FIELD.md` (open BDGD tools, inspected 2026-12-05) and `docs/REGULATORY_MAP.md` (features against REN 1.000/2021, Lei 14.300/2022 and PRODIST M3/M8 with the texts read and not read); `docs/BDGD.md` no longer calls 0.92 the PRODIST reference power factor of LV consumers.
- Study runner (A5, A6): `scripts/run_hosting_capacity_study.py` gained `--max-trafo-loading-percent` (default 100, the model's own value, so existing runs are unchanged; applied to every method; recorded in params and conditions only when changed) and every stochastic row now stores `scenario_lambdas`, one capacity per scenario (null = censored, read as +inf by `analysis/results.py`; no new `results.csv` column). The protocol-v5 skeleton no longer marks group N as needing the option. No protocol was run.
- Statistical reporting for checklist A6: `scripts/analyze_protocol.py` states n, seed, interval method and resamples for every reported capacity, adds iid percentile bootstrap intervals (`bootstrap_quantile_ci`) and a convergence curve (`convergence_curve`, `convergence.csv`), and `--check-n` fails on n < 100 (any group), n < 500 (headline group) or n < 30 without a caveat string. No existing output number changed; stochastic bootstrap intervals need `scenario_lambdas` in the payload, which the stored v2-v4 rows do not have.
- Ranking-stability threshold (A5, DEV-16): the owner set `rank_tau_threshold: 0.8` at the end of `docs/HYPOTHESES.md` (commit 696ca0a) post hoc, after the tau-b values of groups N, O, P, G and H had been seen; the deviation-log row DEV-16 records it and supersedes the paragraph "No numeric threshold is set" of the DEV-14 section, which is frozen text and is not edited. No protocol file changed. A verdict by this threshold is exploratory. The analyzer report with the threshold has not been regenerated on this machine, so A5 stayed NOT satisfied at that date (superseded by the DEV-17 entry below), and `docs/SENSITIVITY_RESULTS.md` still calls no level stable or unstable.
- Ranking-stability verdicts (A5, DEV-17): `docs/SENSITIVITY_RESULTS.md` now carries, next to each Kendall tau-b, an exploratory verdict worded "meets" or "does not meet" the post hoc threshold of DEV-16, with a legend, a small-n caveat and the levels of v3 groups I and J that have no tau-b in the file; `docs/EXPERIMENT_PROTOCOL.md` is aligned and `docs/HYPOTHESES.md` gained the deviation-log row DEV-17 (new row only; the threshold line is unchanged). The verdicts are the `ranking_stability.levels[].verdict` of the analyzer reports committed in 13b5e86 as `provenance/analysis/a5-v3-analysis.json` and `provenance/analysis/a5-v5-analysis.json` (threshold 0.8; "meets" is the analyzer's `stable`, "does not meet" its `not stable`). No level is called stable or unstable. No protocol file changed.
- Protocol v5 freeze order (A5, DEV-14): `protocol/protocol-v5.json` was frozen at commit f700c2c before the qualification rules of groups N, O, P and the threshold were written, so those rules are post hoc. Corrected in `docs/EXPERIMENT_PROTOCOL.md`, which said no `protocol-v5.json` existed and that the skeleton still had to be frozen.
- Protocol v5 skeleton (A5): `scripts/build_protocol_v5.py` writes `protocol/protocol-v5.skeleton.json` (`--check` compares an in-memory build with the committed file; sorted keys, LF), marked "skeleton / not frozen", with no results and no frozen hash. New groups N (transformer limit 100 to 180 %), O (operating point, load scale 0.10 to 0.50) and P (source voltage 1.05 pu); the PV power factor sweep and source voltages 1.00 to 1.04 pu are referenced from protocol v3 (groups G and H), not repeated. No run was made, `protocol-v5.json` did not exist at that date (it was frozen later at f700c2c, see the entry above), and the study option group N needs (`--max-trafo-loading-percent`) has since been added to the study runner (see the entry above). A5 stays open until the owner or judge freezes the protocol and the runs exist. Tests in `simulator/tests/test_protocol_v5_skeleton.py`.
- Reproducibility and traceability metadata (A2, A11, M7): `environment.lock.txt` pins the exact package
  versions of the environment that produced the results (`scripts/freeze_environment.py`, `make env-lock`;
  the closure of `simulator/pyproject.toml` runtime dependencies and extras, no paths, no timestamp).
  PyTorch is NOT pinned: it was not installed in that environment and every committed result row records
  `torch=None` and `device=cpu`, so protocol runs with `"backend": "torch"` are not covered; the lock header
  says so, and the script pins torch when it is installed.
  `provenance/results-summary.csv`, `provenance/validation-summary.csv` and
  `provenance/results-manifest.sha256` summarise the git-ignored `data/protocol-v2`, `-v3`, `-v4` and
  `data/validation` results: every row carries the git commit, protocol SHA-256 and device copied from the
  result row and run marker, and the manifest holds a SHA-256 for every result file
  (`scripts/build_results_summary.py`, `make results-summary`; `--check` verifies against a local `data/`).
  No result number and no frozen protocol file changed.
- `CITATION.cff` names the author (Luiz Rosa); version `0.1.0` stays proposed and no DOI is claimed.
  `CONTRIBUTING.md` states how to run the tests and the gate, the trace tags, the frozen-protocol rule,
  the English/ASCII rule and the no-secrets rule. `ruff.toml` mirrors the CI lint (E9 and pyflakes) so
  local `ruff check` agrees with `make lint`.
- BDGD loader hardening (A8a, A9): the build report carries a `QualityReport` (islands, self-loops,
  zero-length segments, null nodes, missing geometry read from a `.gdb`/`.gpkg` without keeping
  coordinates, unmatched consumers, flagged `EQTRMT` impedance), nulls are no longer read as the node
  `None`, the result does not depend on row order, 380/220 V and 220/127 V are detected and checked
  against `TEN_LIN_SE` with one Module 8 criterion per base (new `protocol/criteria/prodist_m8_380v.json`),
  and the balanced-equivalent limitation is stated in the report and in `docs/BDGD.md`. The synthetic
  fixture gains a `.gdb` writer; `pyogrio` is an optional `bdgd` extra and part of `dev`.
- Result rows record the network's default source voltage (`source_vm_pu_default`) and the
  compute `device`, so every baseline row states the operating condition it ran under.
- `scripts/check_traceability.py`: checks that numbers cited in documentation map to a result
  row carrying commit, protocol SHA-256 and device.
- `protocol/protocol-v4.json` (built by `scripts/build_readme_protocol.py`): the four README cases
  that no run of v2 or v3 covered (x1.0 deterministic EN 50160 and PRODIST M8 BT, stochastic p10 with
  40 scenarios, 60-day synthetic QSTS). v2 and v3 are unchanged; results go to `data/protocol-v4`.
- `check_traceability.py` accepts a number inside a text field (the voltage in the error of a
  `baseline_infeasible` row).
- PRODIST Module 8 criteria cleared for use (A3): `prodist_m8_drp_drc`, `prodist_m8_zero_tolerance`,
  `prodist_m8_drp_drc_127v` and `prodist_m8_drp_drc_380v` are `to_verify: false`, with the evidence in
  `verification` (REN 956/2021 Module 8 v13 read in the ANEEL file via an Internet Archive snapshot of
  2025-09-24: Annex 8.A tables 4 and 5, items 26.2, 26.5, 26.6, 28 and 87). Module 8 v14 (REN 1.137/2025)
  was NOT read and is inferred unchanged; the table column labels are inferred; `en50160_weekly` stays
  `to_verify` (EN 50160 not read). The inequality convention and the departures of the duration criterion
  from the text (worst-bus count, every window must comply, baseline relief, no purged intervals) are
  documented in `duration.py`; one test per criterion checks edges, 30 and 5 allowed of 1008 readings,
  source fields and the flag.
- `limits.py`: `prodist_m8_bt` cites Annex 8.A and states the known lower-edge deviation (0.92 against
  the regulation 202/220 = 0.9182, kept so frozen results stay reproducible); the 100 % line and
  transformer loading limits are labelled as engineering assumptions with no Module 8 source.

### Changed
- README: the "First real-data QSTS numbers" table (10 untraced numbers from a real-data run outside the
  frozen protocols) is replaced by a sentence pointing to `docs/CHANGES_phase7-real-datasets.md`, which
  keeps the numbers as historical, untraced records. The Ausgrid input file is not available locally.
- README "Current numbers", stochastic p10 row (`cigre_lv`, PRODIST M8 BT, x0.25, seed 42, n = 40):
  lambda 0.44 to 0.453, 95 % CI 0.28-0.53 to 0.305-0.547, total PV 0.30 to 0.311 MW. The old values
  were taken from `docs/archive/CODE_REVIEW_phase6-bugfix.md` (0.4375 [0.281; 0.531]); the new ones are
  the stored protocol-v4 run `L-cigre_lv-prodist-n40` (tolerance 0.01; its marker records commit
  a8b1731). Probable cause, not stored: a local re-run with `--tolerance 0.05` gave 0.4375
  [0.28125; 0.53125] (grid 1/32 against 1/128), but the review document does not state its
  tolerance. Also reported from a local session, not stored: the same command at 0063514, 22b70cf
  and faa0a3b gave 0.4531 at 0.01; the later commits that touch `stochastic.py` were not re-run one
  by one. The historical docs are not edited. The other three README rows reproduced and are unchanged.

### Phase 8.1 (2026-11-15 to 2026-11-21)
- Fixed inductive power factor for the study PV; source voltage as a study condition on balanced networks.
- Verification notes and a strict mode for cited duration criteria.
- Statistics, tables and figures generated straight from the results (`gridsense_sim.analysis`).
- Protocol v3, a sensitivity addendum to protocol v2.
- Cross-check of pandapower against OpenDSS (`docs/VALIDATION.md`).
- `CITATION.cff`, an environment lock target and wider provenance.
- Hypotheses document (`docs/HYPOTHESES.md`).
- AMD GPU (ROCm) support, a device override and an environment check (`scripts/check_environment.py`).

### Phase 8 (2026-11-11)
- Batched power flow in PyTorch (CPU or GPU), checked against pandapower.
- Duration-criterion QSTS on the batched solver.
- Networks and duration criteria as registered data.
- BDGD converter (`gridsense-bdgd`): low-voltage feeder of one transformer to pandapower; no data shipped.
- Benchmark script, protocol v2 on the batched solver, and a protocol comparison script.

### Fixed
- `kerber_vorstadt` is built with a fixed random seed (2026-11-11).
- Real-data loaders: missing Ausgrid reads, download validation, LCL household selection (2026-11-10).
- Hosting-capacity correctness review: non-convergence and isolated buses count as violations, three-phase PV
  split and censored Monte Carlo scenarios, duration windows (2026-11-10).
- Platform hardening: database URL construction, ports bound to 127.0.0.1, pinned image tags, split
  runtime and dev requirements, a simulator coverage floor of 80% in CI (2026-11-10).

## Phase 7 (2026-10-08 to 2026-10-12)

### Added
- 7: Real-data loaders for six sources, checksummed cache, quality control, and real-data QSTS series with a
  provenance manifest (`--qsts-series`).
- 7.1: Weekly duration criteria (PRODIST DRP/DRC, EN 50160) with PV attribution; snapshot operating point
  from the QSTS series; `uk_pv` loader.
- 7.2: Study design (E1-E4); weekday-aligned year transfer of load; block-average resolution experiment.
- 7.3: Single network registry and German LV panel; `--network`, `--existing-pv`, SimBench own profiles.
- 7.4: Three-phase hosting capacity on single-phase customers; `--phase-model`, `--source-vm-pu`;
  five generated Grafana dashboards.
- 7.5: Frozen protocol v1 (49 runs) and a resumable executor (`scripts/run_protocol.py`); `--run-label`.

## Phase 6 (2026-09-20 to 2026-10-07)

### Added
- Hosting-capacity methodologies: deterministic, stochastic (Monte Carlo) and QSTS.
- TimescaleDB loader, dbt staging and gold mart, `GET /api/v1/hosting-capacity/compare`, and a Hosting Capacity dashboard.

### Fixed
- 6.1: methodology review and bug fixes (baseline, conditions, errors, scope, search, time series, quantiles
  modules); unenergized buses reported as violations; stochastic results comparable only with a finite CI;
  runner records unexpected method errors and validates arguments up front.

### Security
- Hardening pass from a repository security review; literal password removed from `docker-compose.yml`.

## Phase 1 to 5 (2026-09-07 to 2026-09-20)

### Added
- 1: GridSense Simulator.
- 2: Kafka streaming and Bronze Parquet ingestion layer.
- 3: TimescaleDB and dbt transform layer (staging, silver, gold) with schema and business-rule tests.
- 4: FastAPI read layer and Grafana dashboards.
- 5: CIGRE LV network support.
