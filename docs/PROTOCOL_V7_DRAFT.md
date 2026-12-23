# Protocol v7 draft generator

`scripts/build_protocol_v7_draft.py` builds two documents from a panel manifest and writes them to `docs/drafts/`, never to
`protocol/`: `protocol-v7-draft.md` (the draft) and `v7-freeze-checklist.md`. The owner moves, commits and tags. The builder
reads no hosting-capacity result, writes nothing else, and its output is deterministic (no clock).

```
python scripts/build_protocol_v7_draft.py --allow-pending-selection      # R-BR-10 not run yet
python scripts/build_protocol_v7_draft.py --run-tests --enwl-path data/enwl/<network>
```

## Order of work

1. The SHA-256 of every protocol v6 file listed in the panel manifest is verified; if one differs nothing else runs.
2. The panel manifest `data-manifests/panel-v7.json` is validated (10 Brazilian and 10 European slots).
3. Brazilian slots: the four feeders of `protocol/protocol-v6.json` plus the six of the R-BR-10 selection manifest
   (`data-manifests/br-panel-selection.json`, hash recorded in the panel manifest; without it the six are pending).
   Only identifiers appear; no BDGD file is read or committed.
4. European slots: each has a primary and a pre-declared fallback. A slot uses its primary when its loader exists, its licence
   manifest (`data-manifests/eu/`) is complete and its OpenDSS cross-check at 1e-3 pu has passed; otherwise its fallback. The
   builder records which one and why. The rule reads no hosting-capacity value.
5. The draft and the checklist are written.

Pairs: SimBench rural1, rural3, semiurb4, semiurb5, urban6 fall back to themselves; Norwegian 39 to Kerber dorfnetz;
Norwegian 50 to SimBench rural2; Porto 236 to Kerber vorstadt kabel 1; Oviedo to the Schutterwald substation with the median
transformer kVA (ties to the lowest index; extracted by `benchmark_panel.schutterwald_median_substation`); ENWL to the IEEE
European LV feeder. Moving the decision date in the manifest and rebuilding re-decides every slot.

## The evaluator

`gridsense_sim.benchmark_evaluator.evaluate_network(net, config)` is one function of a pandapower network and a
`CriterionConfig`, for both origins. `tests/test_benchmark_evaluator.py` parses the module and fails if any condition mentions
an origin or the module imports a loader. Main criterion 0.95 to 1.05 pu on the declared per-unit base; S1 hard upper limit
1.10 pu; S2 the EN 50160 weekly rule, `to_verify`, computed only for a series of at least 7 days, with the existing flag
`resolution_matches_criterion` reported next to it. Every result carries the control mode (unity power factor) and the source
voltage setpoint.

Secondary exploratory metric (`limit_families`, every network and criterion): the capacity with only the voltage limits and
with only the thermal limits enforced, each with its binding constraint and `baseline_infeasible` status. The combined
capacity stays the main result. It was added after the protocol v6 results were seen, so it is post hoc and exploratory for
the four v6 feeders, with no hypothesis or threshold. It costs two extra searches per run.

## Open items the builder cannot close

Brazilian cross-checks (BDGD data), the R-BR-10 manifest, incomplete licence manifests (for example `kerber`), the tests run
and the deviation numbers. They are `[ ]` in the checklist. Descriptors are descriptive and not predictors; no hypothesis is
confirmatory.
