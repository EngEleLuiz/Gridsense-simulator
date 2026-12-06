# Protocol v6: plan for the H-BR run groups

Status: **draft, nothing here is frozen.** `protocol/protocol-v6.skeleton.json` is a skeleton, not
`protocol/protocol-v6.json`, and no protocol v6 run exists. This file does not edit
`docs/HYPOTHESES.md`, the frozen protocol files or `provenance/`.

## Purpose

The hypotheses H-BR1 to H-BR6 were frozen in `docs/HYPOTHESES.md` at commit 2994650 (DEV-18), and the
section says their run groups "will be named" in protocol v6, which does not exist yet. Checklist item A1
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
| H-BR2 | R_br_qsts_duration | QSTS capacity under `prodist_m8_drp_drc` against `prodist_m8_zero_tolerance` | no, see gap 2 |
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

- The deterministic selection rule of checklist item A8b, the number of feeders it selects (at least three,
  or the section is withdrawn) and the feeders it excludes, with names.
- For every feeder: label, transformer id (`COD_ID`), primary kV, secondary kV, the BDGD source path
  and the origin text (distributor, release, position date). A8b asks for at least two distributors or regions, so
  the source path is per feeder.
- `--bdgd-load-factor` and `--bdgd-vk-percent`: neither has a default, and the load factor scales every capacity.
- The operating point (`--load-scale`) shared by groups S and T and by the sweeps. The v2 literature value is in
  `fixed_parameters`; the hypotheses do not say which point v6 uses.
- Whether to pass `--bdgd-keep-ids` (otherwise feeders carry a hash name and the label-to-id map stays off the repository).
- `estimate_min` of each run, from a timing run, and the series path of group R if a series is ever built.

## Freeze procedure

1. The owner fills every placeholder and keeps the BDGD files, vendor documents and regulatory PDFs out of the repository.
2. Expand the run templates (one per feeder, level and criterion) into a `runs` list with `name`, `group`, `args`,
   `estimate_min`, `backend` and, for sweeps, `factor` and `baseline`, as in `protocol/protocol-v5.json`.
3. Decide each runner gap below. A gap that changes what a frozen hypothesis tests is a new dated row of the deviation log, not an edit.
4. Save the file as `protocol/protocol-v6.json`, with `frozen` true and no `<OWNER` text left, and commit it alone (the freeze commit).
5. Record the SHA-256 of that file and the group mapping above in a new row DEV-20 of `docs/HYPOTHESES.md`. The owner writes
   the row; it names the freeze commit, because a commit cannot contain its own sha.
6. Only then run `python3 scripts/run_protocol.py --protocol protocol/protocol-v6.json --list`, then the runs.
7. Commit the provenance of the results (`scripts/build_results_summary.py`) in a separate commit.

## Runner gaps

The runner (`scripts/run_protocol.py`, which calls `scripts/run_hosting_capacity_study.py`) was read and not changed.
It does read a BDGD source (`--bdgd-source`, `--bdgd-transformer`, `--bdgd-mv-kv`, `--bdgd-lv-kv`, `--bdgd-load-factor`,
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
2. **H-BR2 has no series.** QSTS on a BDGD feeder needs `--qsts-series`; `--qsts-network-profiles` is for SimBench only, and a
   per-consumer series from the typical curves (`CRVCRG`) is not implemented. Group R stays in the skeleton and the result is "untested".
3. **Band edge.** `prodist_m8_bt` keeps the rounded lower edge of its built-in band (documented in `limits.py`), so group S reads the
   line-line column only approximately at the lower edge. For group Q only the phase-neutral run (no `--nominal-pair`) is affected: its
   lower edge is 0.92 pu instead of 202/220 = 0.9182; the line-line run computes 350/380 from volts.
4. **Feeder naming.** One run per feeder needs one `--bdgd-transformer`; the runner does not run `gridsense-bdgd build`, so the quality
   report and the transformer rating needed by H-BR3 come from that command. Whether the result row carries the rating was not checked.
5. **Analysis.** `scripts/analyze_protocol.py` has no H-BR evaluator, and its hypothesis checks are keyed to groups of v2 and v3. The
   ranking comparison uses the `factor` and `baseline` fields; a baseline inside the same protocol (group S) was not tested there.
6. **No builder script.** v3 to v5 were generated by scripts with `--check`; v6 is expanded by hand, so the owner should check
   the expansion against the skeleton.
