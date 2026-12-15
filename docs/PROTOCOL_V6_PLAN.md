# Protocol v6: plan for the H-BR run groups

Status: **draft, nothing here is frozen.** `protocol/protocol-v6.json` exists, partially filled: its `status` reads
"partially filled from data-manifests / not frozen" and its `frozen` is false, with owner placeholders still in it. It
holds per-feeder run templates, not runs, and no protocol v6 run has been expanded for the freeze or executed. Its feeder
list is the shortlist of four feeders recorded at commit `224ea4f` (selection rule adopted for checklist item A8b,
`docs/BDGD.md`, DEV-21), in rank order; with the dummy parameters of the dry check it expands to 112 runs (4 in group Q,
for the two 380/220 V feeders).
`protocol/protocol-v6.skeleton.json` is the earlier skeleton. This file does not edit `docs/HYPOTHESES.md`, the frozen
protocol files or `provenance/`.

## Purpose

The hypotheses H-BR1 to H-BR6 were frozen in `docs/HYPOTHESES.md` at commit 2994650 (DEV-18), and the
section says their run groups "will be named" in protocol v6, which was not a file when this plan was written
(it exists now, partially filled and not frozen). Checklist item A1
asks for the hypotheses to be in the git history before the runs that test them. This plan names the
groups now, so that the groups exist before any v6 run, and lists what only the owner can supply: the
repository has a synthetic BDGD fixture and nothing else, so feeder identities, paths and electrical
values are not invented here. The skeleton copies the metric and the decision rule of each hypothesis from
the frozen section and adds no threshold. Seeds, tolerance, scenarios, adoption ranges and sweep levels
come from protocols v2, v3, v4 and v5, whose SHA-256 values are recorded in the skeleton.

## Mapping from hypothesis to run group

Group letters continue after P of protocol v5. Each group runs once per selected feeder.

| Hypothesis | Group | What is compared | Runnable with the current runner |
|---|---|---|---|
| H-BR1 | Q_br_voltage_base | `prodist_m8_drp_drc` against `prodist_m8_drp_drc_380v`, per 380/220 V feeder | yes, with `--nominal-pair` (gap 1) |
| H-BR2 | R_br_qsts_duration | QSTS capacity under `prodist_m8_drp_drc` against `prodist_m8_zero_tolerance` | not until a series file is supplied, see gap 2 |
| H-BR3 | S_br_binding_constraint | binding constraint of the deterministic run against transformer rating | yes |
| H-BR4 | T_br_allocation | stochastic against deterministic at one operating point, plus the adoption ranges and 200 scenarios of group J of v3 | yes |
| H-BR5 | U_br_trafo_limit, V_br_operating_point, W_br_source_voltage, X_br_power_factor | feeder ranking under one factor per group, against the base of group S | yes, see gap 5 |
| H-BR6 | none | unbalanced build against the balanced equivalent | untested: not runnable with the balanced-equivalent loader |

H-BR6 is listed in the skeleton under `untested` with no runs. It is reported as untested with that
reason, as the frozen section says; it is not dropped.

Sweep levels, taken from the earlier protocols and not chosen here:

<!-- trace: parameters -->

| Group | Option | Levels | Source |
|---|---|---|---|
| U_br_trafo_limit | `--max-trafo-loading-percent` | 120, 140, 160, 180 (base 100) | v5 group N |
| V_br_operating_point | `--load-scale` | 0.10 to 0.50 in steps of 0.05, without the level equal to the base | v5 group O |
| W_br_source_voltage | `--source-vm-pu` | 0.98, 1.00, 1.02, 1.04, 1.05 | v3 group H, v5 group P |
| X_br_power_factor | `--pv-power-factor` | 0.92, 0.95 (base 1.00) | v3 group G |
| T_br_allocation | `--mc-adoption-min/max`, `--mc-n-scenarios` | 0.1 to 0.4, 0.7 to 1.0, 200 scenarios | v3 group J |

## Open parameters the owner must supply

The skeleton lists them in `open_parameters`, each as `<OWNER: ...>`.

- The deterministic selection rule of checklist item A8b is adopted (`docs/BDGD.md`, DEV-21) and selected four feeders
  (at least three, or the section is withdrawn); the protocol fields `feeders.selection_rule` (the rule and the commit
  that fixes it) and `feeders.exclusions` (the feeders it excludes, with names) are still for the owner to fill.
- For every feeder: label and primary kV. The transformer id (`COD_ID`), secondary kV, BDGD source path and origin
  text (distributor, release, position date) are filled from the manifests; A8b asks for at least two distributors or
  regions, so the source path is per feeder.
- `--bdgd-load-factor` and `--bdgd-vk-percent`: neither has a default, and the load factor scales every capacity.
- The operating point (`--load-scale`) shared by groups S and T and by the sweeps. The v2 literature value is in
  `fixed_parameters`; the hypotheses do not say which point v6 uses.
- Whether to pass `--bdgd-keep-ids` (otherwise feeders carry a hash name and the label-to-id map stays off the repository).
- `estimate_min` of each run, from a timing run, and, for group R, one series file per feeder (gap 2).

## Freeze procedure

1. The owner fills every placeholder and keeps the BDGD files, vendor documents and regulatory PDFs out of the repository.
2. Expand the run templates (one per feeder, level and criterion) into a `runs` list with `name`, `group`, `args`,
   `estimate_min`, `backend` and, for sweeps, `factor` and `baseline`, as in `protocol/protocol-v5.json`:
   `python3 scripts/build_protocol_v6.py --params <owner params file>` (see "Builder and params file" below).
3. Decide each runner gap below. A gap that changes what a frozen hypothesis tests is a new dated row of the deviation log, not an edit.
4. Run the pre-freeze dry check: `python3 scripts/check_protocol_v6_ready.py --params owner_params.json`. It must exit 0
   (see "Dry check before the freeze" below). It runs no power flow and writes nothing unless `--out FILE` is given.
5. Save the file as `protocol/protocol-v6.json`, with `frozen` true and no `<OWNER` text left, and commit it alone (the freeze commit).
6. Record the SHA-256 of that file and the group mapping above in the next free DEV row of `docs/HYPOTHESES.md`; check the last
   row of the log at freeze time rather than relying on a number written here. The owner writes the row; it names the freeze
   commit, because a commit cannot contain its own sha. The hash is not written into the protocol file itself.
7. Only then run `python3 scripts/run_protocol.py --protocol protocol/protocol-v6.json --list`, then the runs.
8. Commit the provenance of the results (`scripts/build_results_summary.py`) in a separate commit.

## Dry check before the freeze

`scripts/check_protocol_v6_ready.py --params owner_params.json` expands the protocol through the builder (read only) and
lists every reason it could not be frozen and run. Exit 0: ready; 1: not ready (the reasons are listed); 2: invalid input
(the params file or the protocol cannot be read, or an unknown option). `--out FILE` also writes the result as
deterministic JSON. The output has counts and names only: runs and `estimate_min` per group, no transformer id, no data
value. Reason codes:

- `expansion_error`: the builder refused the protocol or the params (its message is given).
- `owner_placeholder`: a `<OWNER` text remains (JSON path and kind: params, protocol, merged feeders, expanded runs or groups).
- `cli_parse_error`: the study parser rejects the arguments of a run (run name and the parser's message).
- `criterion_refused`: a duration criterion cannot take the run's `--nominal-pair` (every refused run is listed).
- `required_path_missing`: a path of a run's `requires` does not exist (run name and path).
- `manifest_missing`, `manifest_mismatch`, `manifest_source_hash_invalid`, `manifest_unreadable`: the manifests under
  `data-manifests/` disagree with what the protocol records (transformer id, distributor, secondary kV, source file name).
- `manifest_hash_not_recorded`: `protocol-v6.json` records no SHA-256 of the feeder manifests (its feeder entries hold only
  `bdgd_source`, `transformer_id`, `lv_kv` and `source_label`), so the byte-level match cannot be checked. To make it
  checkable, add `manifest_sha256` to each entry of `feeders.list` (SHA-256 of the manifest file, `\r\n` read as `\n`). The
  flag `--allow-unrecorded-manifest-hash` turns this reason into a "not checkable" line of the report: use it only as a
  conscious decision.

A missing data path is a finding on a machine without the BDGD files, not an error. A `<OWNER` placeholder inside a run
template that the params fill is not a finding; one that remains after the expansion is.

## Builder and params file

`scripts/build_protocol_v6.py` expands the per-feeder run templates of `protocol/protocol-v6.json` (groups Q to X)
over its feeder list into a runs list in the format of `protocol/protocol-v5.json` (plus `requires`, as in the
templates). It reads the owner's values from a separate JSON file and never writes `protocol/protocol-v6.json`:

```bash
python3 scripts/build_protocol_v6.py --params owner_params.json                      # writes protocol/protocol-v6.expanded.json
python3 scripts/build_protocol_v6.py --params owner_params.json --check protocol/protocol-v6.expanded.json
```

Exit 0: built (or equal to the `--check` file); 1: `--check` differs; 2: invalid input, or a `<OWNER` placeholder remains
in the result (they are listed, and nothing is written). The output also holds `criteria_by_pair`, `groups_not_expanded`,
the SHA-256 of both inputs and the owner's values. `{feeder}` is the label of the params file and `{level}` a level of the
group's `factor.levels`, without the level equal to `factor.base_level` (two decimals for floats, as in v5).

Params file (a JSON object; every key below is required except `pair_for_estimators`, an unknown or missing key is an error naming it, nothing else has a default):

| Key | Value | Fills |
|---|---|---|
| `schema_version` | `1` | |
| `selection_rule`, `exclusions` | non-empty strings | `feeders.selection_rule`, `feeders.exclusions` |
| `feeders` | object keyed by every `transformer_id` of the protocol's feeder list, each `{"label": str, "mv_kv": number}` | `label` (also the `{feeder}` of the names; unique, letters, digits, `.`, `_`, `-`) and `mv_kv` (`--bdgd-mv-kv`) |
| `bdgd_load_factor` | number in (0, 1] | `--bdgd-load-factor` |
| `bdgd_vk_percent` | number > 0 | `--bdgd-vk-percent` |
| `load_scale` | number > 0 | `--load-scale` of groups Q to X, and the base level of group V |
| `keep_bdgd_ids` | true or false | true adds `--bdgd-keep-ids` after `--bdgd-source-label` |
| `qsts_series` | path string, null, or an object keyed by `transformer_id` | `--qsts-series` of group R, also added to `requires`. A path: the same file for every feeder. Null: group R is not expanded and listed under `groups_not_expanded` (untested). An object: one series file per feeder; a feeder without an entry, or with null, has its group R runs not expanded and listed under `groups_not_expanded`; a key that is not a `transformer_id` of the protocol's feeder list is an error |
| `estimate_min` | object keyed by the `name_template` of every expanded template, each a number > 0 or `{label: number > 0}` per feeder | `estimate_min` |
| `pair_for_estimators` (optional) | true or false; default false, absent means false | true adds the feeder's `--nominal-pair` to the stochastic runs (group T) and the QSTS runs (group R); false or absent leaves the expansion unchanged. Owner decision before the freeze (gaps 7 to 9); recorded in `owner_parameters` only when true |

A value already filled in the protocol (a label, say) is never overridden by the params: a difference is an error.
`bdgd_source`, `transformer_id`, `lv_kv` and `source_label` come from the protocol's feeder list, filled from the manifests.

Voltage band of the deterministic runs. The builder gives every deterministic run of a feeder `--nominal-pair` with the pair
of that feeder's secondary kV (0.22 kV: `127/220`, 0.38 kV: `220/380`; any other kV is refused, not guessed), except the
phase-neutral arm of group Q, whose template says `"nominal_pair": null` and is kept as it is. Group Q is expanded for the
380/220 V feeders only. Stochastic and QSTS runs could not take the option when the builder was written. The study script now accepts
`--nominal-pair` for those estimators too (gaps 7 and 8), and the builder has the optional params key
`pair_for_estimators` (true or false, default false; absent means false, any other value is an error). With false or absent the
expansion is unchanged and the builder gives those runs no band: it lists in `criteria_by_pair`, per pair, the criterion each of
them applies. With true the builder adds `--nominal-pair` of the feeder (the value the deterministic runs have) to the stochastic
runs of group T and the QSTS runs of group R, and nothing else changes: names, order and count stay the same, and a template
with `"nominal_pair": null` is still left without it. A QSTS run whose duration criterion cannot take the pair is a build error
naming the run and the criterion (gap 8), not a silent omission. Turning the key on is an owner decision, because it changes the
runs of a protocol: it belongs before the freeze, and a change after the freeze is a dated row of the deviation log.

## Runner gaps

The runner (`scripts/run_protocol.py`, which calls `scripts/run_hosting_capacity_study.py`) is not changed by the plan.
It reads a BDGD source (`--bdgd-source`, `--bdgd-transformer`, `--bdgd-mv-kv`, `--bdgd-lv-kv`, `--bdgd-load-factor`,
`--bdgd-vk-percent`, `--bdgd-source-label`), builds one balanced network per transformer in process and supports the
`requires` field for input paths.

1. **H-BR1 base of the band (solved by an option, deviation row still open).** The duration criteria (`--qsts-criterion`,
   `--qsts-criterion-file`) enter QSTS runs only, and a deterministic run uses the band of `--framework`, so two deterministic
   runs under the two criteria would return the same capacity. The study CLI now has `--nominal-pair` (default none, so every
   existing run is unchanged), which passes the `nominal_pair` argument of `limits_for` to the deterministic search and needs
   `--framework prodist_m8_bt` and `--methods deterministic`. Group Q uses it as follows: the phase-neutral run has no option
   (band 0.92-1.05 pu, the 220 V column with its lower edge rounded) and the line-line run has `--nominal-pair 220/380`
   (350-399 V over 380 V = 0.9211-1.05 pu); the `--qsts-criterion*` arguments were removed from both runs because they
   do nothing in a deterministic run. The row records `prodist_m8_bt@220/380` in `criterion_framework` and the band in
   `v_min_pu` and `v_max_pu`. Limits to state with the result: the two bands share the upper edge 1.05 pu, so the capacities
   differ only where the lower edge binds or the baseline is infeasible (on the synthetic test feeder both are bound by
   overvoltage and equal). The frozen text names the capacity under `prodist_m8_drp_drc` and `prodist_m8_drp_drc_380v`,
   which are duration criteria; whether the two band readings stand in for them is a deviation-row decision for the owner.
2. **H-BR2 series (tool implemented, series not built).** QSTS on a BDGD feeder needs `--qsts-series`; `--qsts-network-profiles`
   is for SimBench only. `gridsense-bdgd series` now builds a typical-curve series from the `CRVCRG` curves of one explicit day
   type: the aggregate in the `--qsts-series` Parquet format (one `load_mult` column plus the PV column of a `--pv-from` series) and
   a per-load sidecar `<stem>.per_load.parquet` that the study does not read yet (`docs/BDGD.md`, "QSTS series from typical
   curves"). Still open: no series file exists for any feeder, the owner must build one per feeder from the real export and
   decide that a typical-curve series is acceptable for H-BR2 (it is not a measured load profile); the study runs QSTS on the
   aggregate only, so the diversity between consumers kept in the sidecar is not used. The builder accepts one series path for
   all feeders or one per feeder (params table above); a feeder without a series keeps group R unexpanded and untested, and the
   H-BR evaluator reports H-BR2 as untested.
3. **Band edge.** `prodist_m8_bt` keeps the rounded lower edge of its built-in band (documented in `limits.py`), so group S reads the
   line-line column only approximately at the lower edge. For group Q only the phase-neutral run (no `--nominal-pair`) is affected: its
   lower edge is 0.92 pu instead of 202/220 = 0.9182; the line-line run computes 350/380 from volts.
   In the expanded protocol every other deterministic run (groups S, T-det, U to X) carries its feeder's `--nominal-pair`, so it
   reads the band of its pair instead of the rounded edge.
4. **Feeder naming and transformer rating.** One run per feeder needs one `--bdgd-transformer`; the runner does not run
   `gridsense-bdgd build`, so the quality report comes from that command. The rating that H-BR3 needs is now carried by the
   result row: `transformer_rating_kva`, the last key of the row `params`, taken from the network the run builds. Still open: rows
   written before the field existed do not have it (the evaluator says so), and a network with more than one transformer was not
   exercised.
5. **Analysis.** `scripts/analyze_protocol.py` now has an H-BR evaluator (`hypotheses_br`): per hypothesis a decision and the
   numbers behind it, in `tables.md`, `analysis.json` and on stdout; H-BR2 and H-BR6 are reported as untested. Still open: no v6
   run exists, and the ranking comparison uses the `factor` and `baseline` fields with a baseline inside the same protocol
   (group S), a case the v2 to v5 checks did not cover.
6. **Builder script.** `scripts/build_protocol_v6.py` expands the templates (section above), with a single or a per-feeder
   `qsts_series`; the owner checks the expansion against the skeleton and the templates. The option `pair_for_estimators` (default
   false, expansion unchanged) passes the pair to stochastic and QSTS runs; whether to turn it on is open (gaps 7 to 9).

Open points on the voltage band, found when every deterministic run was given its feeder's `--nominal-pair`. The sources are named
by function, not by line, because the study script changes. The builder makes no choice on any of them; each is for the owner to
accept or resolve, and a change of what a frozen hypothesis tests is a deviation row.

7. **Stochastic runs and the pair (group T, H-BR4).** `--nominal-pair` now also applies to the stochastic estimator, and the
   band of the pair enters its voltage limits exactly as in the deterministic search (default none, so existing runs, frozen
   protocols and committed results are unchanged). It still needs `--framework prodist_m8_bt` and is still rejected for
   three-phase networks. With it, the two arms of H-BR4 (`T-<feeder>-prodist-det` and the stochastic run) can read the same
   band (127/220: 202-231 V over 220 V = 0.9182-1.05 pu; 220/380: 350-399 V over 380 V = 0.9211-1.05 pu). Remaining decision for
   the owner: the builder passes the pair to the stochastic runs only when the params key `pair_for_estimators` is true (default
   false). With false the expanded protocol has the stochastic arm at the framework band 0.92-1.05 pu and the deterministic arm
   at the band of its pair, which differ by the lower edge as well as by the method. With true both arms read the pair's band.
   The choice changes the runs, so it is made before the freeze; after it, a change is a dated deviation row.
8. **QSTS runs and the pair (group R, H-BR2).** `--nominal-pair` now also applies to the QSTS estimator: the band of the pair
   enters its voltage limits as in the deterministic search. The tool does not choose a duration criterion per pair, and
   `--qsts-criterion-file` stays usable: the criterion file decides the duration criterion, the pair decides only the voltage band.
   Remaining owner decisions: (a) which duration criterion file applies to which pair (`--qsts-criterion-file`); (b) which reading
   of the band the frozen H-BR2 text intends. A duration criterion carries a band of its own in pu of 220 V (202/220 to 231/220),
   whatever the pair: for a 127/220 feeder that is the line-line column of Table 4, for a 220/380 feeder it is the phase-neutral
   column of Table 5 in pu, on a network whose bus scale is line-line 380 V (gap 3 and `docs/BDGD.md`). How the two combine in one
   run is defined by `for_nominal_pair` (`simulator/gridsense_sim/hosting_capacity/duration.py`):
   * The pair replaces the adequate band of the criterion (both edges); allowances, reading length, window and thermal share stay.
   * A side with a precarious band (critical edge different from the adequate one) is kept only when its adequate edge already is
     the pair's edge. Otherwise the pair does not store the outer edge and the combination is refused before any power flow:
     `prodist_m8_drp_drc` under 220/380 (its edge 202/220 = 0.9182 is not 350/380 = 0.9211), and
     `protocol/criteria/prodist_m8_127v.json` under 127/220 (its edge 117/127 = 0.9213 is not the pair's line-line edge
     202/220 = 0.9182). The 380 V file (`prodist_m8_380v.json`) under 220/380 passes, as `prodist_m8_drp_drc` does under 127/220.
   * Criterion name: when the pair leaves the band unchanged (all adequate edges equal, for example `prodist_m8_drp_drc` or
     `prodist_m8_zero_tolerance` under 127/220, which is 202/220-231/220), the criterion is returned as it is, name included, so the
     row stays in the tables that match on the name (`payload['criterion']`, `conditions.framework`, the H4 and criterion tables of
     `scripts/analyze_protocol.py`). When the band is replaced the name becomes `<name>@<pair>`, because the row is not the named
     criterion any more; `analyze_protocol.py` lists those rows under "Criterion with a replaced band" and does not include them
     in the tables that match the exact name. The owner may add one line stating this rule to `protocol/criteria/README.md`
     (not edited here).

   The builder passes the pair to QSTS runs only when `pair_for_estimators` is true (default false). It then checks the criterion
   of each QSTS run with `for_nominal_pair` and refuses a combination the function refuses, with an error that names the run and
   the criterion. Read from the code for the group R templates of the protocol: `prodist_m8_zero_tolerance` has no precarious band
   and takes both pairs (the band is replaced, so under 220/380 its name becomes `<name>@220/380`); `prodist_m8_drp_drc` takes
   127/220 and is refused under 220/380. The group T templates carry no criterion and take both pairs. So with the key true, the
   `R-<feeder>-drp-drc` run of a 220/380 feeder stops the expansion until the owner changes the criterion of that template or leaves
   the key false. Group R is also untested while a feeder has no series (gap 2).
9. **Band of the phase-neutral arm of group Q.** The arm has no option by its template, so it applies the framework band
   0.92-1.05 pu (gap 3), not the 202-231 V band over 220 V. It is listed in `criteria_by_pair` with the stochastic and QSTS runs, which carry no pair unless `pair_for_estimators` is true
   (gaps 7 and 8). Unresolved as stated in gap 1 (deviation row).
10. **Three-phase networks.** `_reject_unsupported_three_phase` raises "nominal_pair is not supported for three-phase networks"
    (`_reject_unsupported_three_phase` in the study script; reached from `_run_deterministic` and, before any power flow, from
    the run setup of the estimators that take the pair). The BDGD
    converter builds a balanced positive-sequence equivalent (`fixed_parameters.bdgd_converter`), so no feeder is expected to take that
    path, but this was not run: if one did, every deterministic run of it, now carrying a pair, would fail. Unverified.
11. **Mapping of secondary kV to pair.** 0.22 kV is read as 127/220 and 0.38 kV as 220/380 (the keys of
    `limits.PRODIST_M8_BT_BY_NOMINAL`, `scripts/run_hosting_capacity_study.py` `NOMINAL_PAIRS`); the study script does not check the pair
    against `--bdgd-lv-kv`. A feeder with another secondary kV is refused by the builder until the owner adds its pair.
