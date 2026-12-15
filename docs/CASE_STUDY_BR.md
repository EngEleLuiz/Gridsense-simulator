# Brazilian case study (BDGD): skeleton

This file is a skeleton. It records what the Brazilian case study is allowed to claim, what it depends on and how a
result will be traced, before any result exists. It states no result and no number of a result. Every statement
points to the file that holds it; where the repository does not say, the text says "not stated in the repository".
The files cited are the authority, not this summary.

## 1. Status and scope

Written at the time of writing against commit `b3bd003` of `origin/main`.

- No Brazilian result is recorded. No protocol v6 run exists in the repository (`provenance/results-summary.csv` has no
  protocol v6 row).
- The hypotheses H-BR1 to H-BR6 are frozen (`docs/HYPOTHESES.md`, section "H-BR, the Brazilian BDGD case", DEV-18).
- Protocol v6 is **not frozen and not runnable**. `protocol/protocol-v6.json` exists and says of itself that it is
  partially filled and not frozen (`frozen` is false, no frozen hash, no results). It was filled from the manifests of
  `data-manifests/` (commit `224ea4f`), which hold a shortlist of four feeders: its feeder list has those four, in
  rank order. The `selection_rule` and `exclusions` fields, the label and primary voltage of every feeder, the load
  factor, the short-circuit voltage, the operating point, the run times and the series of group R are still owner
  placeholders (the rule is adopted, see section 3, but the protocol field that names it is not yet filled). The steps to freeze it are in `docs/PROTOCOL_V6_PLAN.md` ("Freeze procedure"); the freeze and its
  deviation-log row are the owner's.
- Inconsistency between documents: the status line of `docs/PROTOCOL_V6_PLAN.md` says that
  `protocol/protocol-v6.json` is not written (only the skeleton), and `docs/HYPOTHESES.md` calls protocol v6 "not yet
  written". The file now exists in the partial state above. The frozen section of `docs/HYPOTHESES.md` is not edited
  here.
- Scope: the converter builds a balanced positive-sequence equivalent of the low-voltage network behind one
  distribution transformer (`docs/BDGD.md`). The study is about the feeders the selection rule picks, and about nothing
  else (section 7).

## 2. Data and licence

Detail is in `docs/BDGD.md`, "Licence, attribution and data policy"; only the points that bind this study are listed.

- Source: BDGD, published by ANEEL; the portal names the Open Data Commons Open Database License (ODbL) 1.0. The
  per-distributor files and their terms were not read (open point 1 of that section).
- Manifest-only policy: no BDGD data is in the repository. Committed are manifests (`data-manifests/`: source label,
  distributor, edition, position date, SHA-256 of the release, selection results, quality counts) and derived results.
  The manifests carry the transformer identifiers (`COD_ID`) of the selected feeders, and so does
  `protocol/protocol-v6.json`; no coordinate, load, energy, customer name or conductor or transformer parameter is
  stored (`data-manifests/README.md`). The feeder names in result rows are a hash of the identifier unless
  `--bdgd-keep-ids` is passed (`docs/PROTOCOL_V6_PLAN.md`, owner parameters; `simulator/gridsense_sim/bdgd/builder.py`).
  `docs/BDGD.md` lists identifiers among the committed manifest content; whether publishing the transformer identifiers
  of the selected feeders needs a separate decision is not stated in the repository.
- Never committed: geodatabases and layer exports, extracted feeder network files (pandapower, OpenDSS, node, line or
  load tables), vendor and regulatory PDFs. They stay under the git-ignored `data/`.
- Share-alike: by the project's own interpretation (not legal advice) a feeder-level network file extracted from the BDGD
  would likely be a derivative database under ODbL, which would have to be offered under ODbL or a compatible licence;
  such files are not published, and a reader rebuilds the network from the public data with the manifest and the
  converter. Capacity values and figures are produced works: they need the notice, not share-alike.
- Attribution notice: ANEEL prescribes no wording; the project's own wording is in `docs/BDGD.md`. The distributor,
  reference date and edition must be added, and the notice must appear in the README data section once Brazilian
  feeders are used, next to every derived value, and in the dissertation. Status: open. Open points 1 to 5 of that
  section (per-distributor terms, the manual and Module 10 not searched for licence terms, the legal instruments not
  read, the legal judgement on a single feeder as a substantial part, personal-data statements) are open and are not
  resolved here.

## 3. Feeder selection and its limits

- The selection rule is **adopted** (`docs/BDGD.md`, "Selection of the Brazilian feeders", status ADOPTED: it is the
  selection rule of checklist item A8b from the commit that adds that text, recorded in the deviation log as DEV-21,
  commit `224ea4f`). The shortlist was produced with `--feeders 4 --min-per-class 2 --diversity-by distributor
  --mv-kv 13.8` and the default admission thresholds. Where a column or an option of that section still reads DRAFT,
  that label names the default value of the tool and is not a pending decision. Every threshold is a command-line
  parameter of `scripts/bdgd_shortlist.py`. Still open: `feeders.selection_rule` and `feeders.exclusions` of
  `protocol/protocol-v6.json` are owner placeholders (the protocol does not yet carry the rule or the exclusions), and
  the per-feeder `rule` field of the committed manifests still reads "DRAFT" as written by the tool.
- The tool selects the number of feeders given by `--feeders` (default three; four were asked for) with pairwise
  different transformer ratings from at least `--min-groups` distributors or regions. `--min-per-class` (default 0,
  off) asks for a minimum number of feeders in each secondary voltage class; the committed manifests record it
  (`min_per_class`, minimum 2, met): two 0.22 kV feeders (Neoenergia Elektro) and two 0.38 kV feeders (Mux Energia)
  were selected. DEV-21 notes that the two 0.38 kV feeders come from one distributor, so H-BR1 compares two feeders of
  one distributor.
- What this means for inference, with n per voltage class small by construction:
  - no sampling claim: feeders are chosen by a deterministic rule among the candidates of the releases the owner
    holds, not drawn from a population;
  - no statistical generalisation: "Three feeders give a count, not a significance level" (`docs/HYPOTHESES.md`;
    that sentence was written for three feeders and is not edited here, the selected number is now four);
  - a statement about a voltage class rests on very few feeders (two per class in the committed shortlist);
    H-BR1 is evaluated per 380/220 V feeder only, so its support depends on how many of the selected feeders are in that
    class (`protocol/protocol-v6.json`: group Q is expanded for 380/220 V feeders only);
  - the shortlist can mix 220/127 V and 380/220 V systems; the owner must state, when committing the rule, either one
    system only or both with a reason, and the tool does not decide it (`docs/BDGD.md`, "A shortlist that mixes
    systems"). The committed shortlist holds both: two 0.22 kV and two 0.38 kV feeders (DEV-21). A reason for mixing
    the systems is not worded in `docs/BDGD.md` or in DEV-21: not stated in the repository.
- Who the distributors are: they are the releases available to the owner as exports; the selection is by availability,
  not by sampling, and no argument for their representativeness is stated in the repository. The diversity rule asks
  for at least two distributors or regions, and a region is a label the owner writes in the sources file, not a BDGD
  field.
- Excluded feeders are those whose quality report shows a condition that makes the network unreliable; the exclusion is
  reported with the feeder name (`docs/HYPOTHESES.md`, H-BR section). If fewer than three feeders remain, the section is
  withdrawn, not rewritten.

## 4. The hypotheses as frozen

As frozen in `docs/HYPOTHESES.md`, H-BR section; that file is the authority. The statements, metrics and decision rules
are reproduced from the frozen table without change, including its last column, the run design; none is reinterpreted, extended or softened here. Common rules of
the frozen section: capacities are lower ends of a bracket of the width given in "Measurement resolution" of that file; a
difference at or below that width is a tie and counts as no support; a hypothesis that cannot be tested stays frozen and
is reported as untested with its reason, not replaced by a weaker claim.

| Id | Statement (falsifiable) | Metric | Threshold | Protocol run group (planned) |
|---|---|---|---|---|
| H-BR1 | On a 380/220 V feeder, reading the Module 8 band on the 220 V phase-neutral base instead of the 380 V line-line base changes the deterministic capacity | difference of the capacity under `prodist_m8_drp_drc` and `prodist_m8_drp_drc_380v`, per feeder | supported if the difference exceeds the resolution in every 380/220 V feeder; reported with its sign | deterministic runs, both criteria, per feeder (group to be named in the Brazilian protocol). Depends on an inference that is not confirmed: the assignment of the Table 5 columns to line-line and phase-neutral is inferred from the nominal designation, the tables do not label them (DEV-08). If the assignment were reversed, the 380 V criterion would not be the line-line reading and H-BR1 would not test what it states |
| H-BR2 | Allowing DRP and DRC within the Module 8 limits raises the QSTS capacity above the zero-tolerance capacity on Brazilian feeders, as H1 states for the SimBench grids | g as defined in H1, per feeder, on the documented series | supported if g exceeds the resolution in every feeder; if in some feeders only, those are named | QSTS runs with `prodist_m8_drp_drc` and `prodist_m8_zero_tolerance`, per feeder |
| H-BR3 | The binding constraint depends on the transformer rating: the feeder with the smallest transformer is thermally bound and the feeder with the largest is voltage bound | kind of binding constraint of the deterministic run, against transformer rating, per feeder | supported only if both ends of the ordering hold; any other pattern is reported as not supported, with the rating and constraint of every feeder | deterministic runs under the Module 8 framework on the right base, per feeder |
| H-BR4 | Load-proportional allocation is not conservative on Brazilian feeders either: the stochastic capacity at alpha equal to the H3 value is below the deterministic one at the same operating point | as H3: relative difference of both rows, and the upper end of the 95 % interval of the stochastic one | supported if the stochastic capacity is lower by more than the resolution and the upper end of its interval is below the deterministic capacity, in every feeder | deterministic and stochastic runs at one operating point, per feeder, with the adoption-range check of group J of v3 repeated |
| H-BR5 | The ranking of the Brazilian feeders by capacity is stable under the sensitivities of checklist A5 | rank of each feeder under the transformer-limit, operating-point, source-voltage and power-factor sweeps | the conclusion is qualified if the ranking changes in any sweep; a change of level alone is reported as the cost of the assumption | sweeps added to the Brazilian protocol, one factor per group as in v3 |
| H-BR6 | Single-phase and two-phase connections change the capacity relative to the balanced equivalent | capacity of an unbalanced build against the balanced equivalent | not testable with the current loader; kept so that it is not added after seeing a result | none until an unbalanced BDGD build exists |

Run group of protocol v6 that tests each hypothesis (`docs/PROTOCOL_V6_PLAN.md`, "Mapping from hypothesis to run group";
`protocol/protocol-v6.json`). Every group runs once per selected feeder.

| Hypothesis | Group | Status of the test |
|---|---|---|
| H-BR1 | Q_br_voltage_base | runnable with the study option `--nominal-pair`; executed as two readings of the Module 8 band in a deterministic run, not as the two duration criteria the frozen text names (DEV-20; PLAN gap 1); the deviation-row decision is the owner's |
| H-BR2 | R_br_qsts_duration | **untested**: needs a documented series; no series file exists for any feeder; the builder leaves group R unexpanded for a feeder without one, and the evaluator reports H-BR2 as untested |
| H-BR3 | S_br_binding_constraint | runnable |
| H-BR4 | T_br_allocation | runnable; whether both arms read the same band depends on an owner choice before the freeze (PLAN gaps 7 to 9) |
| H-BR5 | U_br_trafo_limit, V_br_operating_point, W_br_source_voltage, X_br_power_factor | runnable; ranked against the base of group S (PLAN gap 5) |
| H-BR6 | none | **untested**: needs an unbalanced BDGD build, which does not exist; listed under `untested` in the protocol with no runs |

Inconsistency between documents on the series of H-BR2: the frozen text and the group R note of the protocol say that
the construction of the series is not implemented; `docs/BDGD.md` ("QSTS series from typical curves") and
`docs/PROTOCOL_V6_PLAN.md` (gap 2) say that `gridsense-bdgd series` is implemented, was only exercised on the
synthetic fixture, and that no series has been built from real data. The test status is the same in both readings:
untested, and the frozen text is not changed.

## 5. Where each result will be traced

- **Trace tags.** A number cited as a result carries a tag right after it,
  `{{trace protocol=<id> run=<run> method=<method> field=<field>}}`. `scripts/check_traceability.py` resolves it to a
  result row (latest by run timestamp), requires the git commit and device in the row, the protocol id, protocol SHA-256
  and commit in the run marker, and that the SHA-256 equals that of the protocol file as it is now. A second kind,
  `source=validation`, cites an OpenDSS cross-check report. The checker has no `source=protocol` attribute: protocol rows
  are identified by `protocol=`, `run=`, `method=` and `field=`. Command:
  `python3 scripts/check_traceability.py --results data/protocol-v6 --require-tags --strict-tables`. With
  `--strict-tables` a decimal in a table row without a tag fails; a table of inputs is excepted by the comment
  `<!-- trace: parameters -->`. This file therefore keeps no decimal in any table.
- **Analysis.** `python3 scripts/analyze_protocol.py data/protocol-v6 --out reports/protocol-v6` (the default output is
  `reports/<results directory name>`, which is git-ignored) adds the section "H-BR checks (protocol v6)" when the
  protocol names groups Q to X. Per hypothesis it reports a decision, one of `supported`, `not supported`, `no result`
  (a needed run is missing or has no capacity), `indeterminate` (the frozen text leaves the case open) or `untested`
  (H-BR2 and H-BR6), with the numbers behind it, in `tables.md`, in `analysis.json` under `hypotheses_br`, and as one line
  per hypothesis on stdout. The metric and the decision rule are those of the frozen section. Rows that are not citable
  (dirty tree, failed or censored search, criterion still `to_verify`) are listed with the reason.
- **Manifest and hash chain.** Inputs: `data-manifests/` (release SHA-256, edition, date). Runs: `protocol/protocol-v6.json`
  once frozen, its SHA-256 recorded in a new deviation-log row. Outputs: `data/protocol-v6` (git-ignored), summarised in
  `provenance/results-summary.csv` and `provenance/results-manifest.sha256` by `scripts/build_results_summary.py`,
  committed separately. The network file of a run is hashed in the row (`params.network_source`).
- **Changes after the freeze.** The H-BR text is never edited; any change after the freeze commit (a statement, a metric,
  a threshold, the selection rule, a hypothesis added or removed) is a new dated row of the deviation log in
  `docs/HYPOTHESES.md`. The same applies to a change of how a frozen hypothesis is run (DEV-20 is the example).

Results table skeleton. It holds no result; every status is "pending" until a run exists and its number carries a tag.

| Hypothesis | Run group | Metric | Trace tag | Status |
|---|---|---|---|---|
| H-BR1 | Q_br_voltage_base | | | pending |
| H-BR2 | R_br_qsts_duration | | | pending |
| H-BR3 | S_br_binding_constraint | | | pending |
| H-BR4 | T_br_allocation | | | pending |
| H-BR5 | U_br_trafo_limit, V_br_operating_point, W_br_source_voltage, X_br_power_factor | | | pending |
| H-BR6 | none | | | pending |

## 6. Threats to validity

Each threat gives what it affects, the direction of the bias, and the mitigation or the explicit limit. "Unknown" means
the repository does not state a direction.

**(a) Balanced positive-sequence equivalent.** Affects every capacity of the study (all groups) and makes H-BR6
untestable. The converter spreads each load over three phases; single-phase and two-phase connections are counted
(`net.load.phases`, issue `PHASE_SHARE`) but not represented, and the neutral is not a conductor. Direction: the voltage
rise on the loaded phase is under-estimated, so hosting capacity is over-estimated (`docs/BDGD.md`, "The balanced-model
limitation"). Size: measured once, on one three-phase feeder that is not Brazilian, as an order of magnitude only; it is
not transferred and not applied as a correction (`docs/STUDY_DESIGN.md`). The limited unbalanced module is not
cross-validated against OpenDSS (`docs/POSITIONING.md`, section (b), item 1; `docs/VALIDATION.md`, "Limits of this
validation"). Limit: results are stated as balanced-equivalent capacities.

**(b) Typical load curves, not measurements.** Affects every QSTS result (group R). BDGD has no measured load series
and no measured series is used. The series of
`gridsense-bdgd series` comes from the `CRVCRG` typology curves of one explicit day type, scaled by annual energy:
one day type, no seasonality, one day repeated, the same shape for every consumer of a class, and the unit and time axis
of `POT_xx` unverified (`docs/BDGD.md`, assumptions 1 to 6). The study applies one aggregate multiplier to every load, so
the diversity between consumers is lost; the per-load matrix is written next to it and the study does not read it. The
duration criteria count readings per window; what a load series without day-to-day variation and without diversity does
to those counts is not stated in the repository, so the direction of the bias is unknown. Limit: a result on this series
is a typical-curve sensitivity case, not a validation against measured load, and no claim about the QSTS capacity of a
real feeder rests on it alone. Mitigation: compare it with the snapshot run of the same feeder at the nominal load.

**(c) `TEN_FORN` code 22.** Affects the voltage-class guard of the converter and therefore the quality report and the
selection. Known: the manual (revision 5) defines code 22 as 1 kV and states no restriction; the converter accepts
only the codes of the selected system, so a consumer with code 22 on a 380/220 V or 220/127 V network is reported as
`CONSUMER_VOLTAGE_CODE_MISMATCH`, and the share of such consumers is one of the admission thresholds of the shortlist
(`max_voltage_mismatch_share`, DRAFT). The owner saw code 22 under transformers of 0.22 kV secondary in one local V11
edition; those files are not committed. Unverified: whether that is a real 1 kV supply or an entry error, and whether
a distributor fills the field with a placeholder; only a per-distributor cross-tab of `UNTRMT.TEN_LIN_SE` and
`UCBT_tab.TEN_FORN` can show it, and the repository does not record that it was done. `docs/BDGD.md` says the effect on
which candidates pass is not known until the shortlist is rerun; the manifests were regenerated at `a49a913` with the
explicit voltage level and again at `224ea4f` (shortlist of four feeders), and whether that closes the point is not
stated in the repository. Direction of the bias on the selection: unknown. Research notes
(`research/`) are not in the repository. Mitigation: the code is not silently accepted; the check names the mismatch.

**(d) The rounded lower band edge.** Affects deterministic runs read on the framework band `prodist_m8_bt` and the
phase-neutral arm of group Q (H-BR1). The lower edge of the low-voltage band is a rounding of 202 V over 220 V, kept for
continuity with frozen results (DEV-10; `docs/REGULATORY_MAP.md`, section 3; `criteria/jurisdictions/README.md`, status
vocabulary). Direction: slightly stricter on the lower side (DEV-10). In the expanded protocol every other deterministic
run carries the band of its own nominal pair, computed from volts (`docs/PROTOCOL_V6_PLAN.md`, gap 3). What was read:
PRODIST Module 8 v13 (REN 956/2021, Annex 8.A, Tables 4 and 5). What was not: a consolidated v14 was not found and not
read; `docs/REGULATORY_MAP.md` reports the amending act REN 1.137/2025 as read and as not touching Annex 8.A, while
DEV-08 and `docs/BDGD.md` say the amending resolution was not read: the repository words this point in two ways, and the
safe wording of `docs/REGULATORY_MAP.md` is "v13 plus the REN 1.137/2025 amendments". What is inferred: which table column
is line-line and which is phase-neutral (DEV-13), and the 127 V criterion file, which is unvalidated (`docs/BDGD.md`).

**(e) Post hoc rules of protocol v5 and earlier.** Affects how the Brazilian results may be read, not their values. The
hypotheses H1 to H5 and the rules for protocols v2 and v3 were written after the runs had been seen (`docs/HYPOTHESES.md`, "Freeze date"; DEV-04 records only that the file was committed as a draft while its own rule, to be frozen before v2 and v3 run on a clean tree, was not met), and the qualification
rules of groups N, O and P and the ranking-stability threshold after the v5 results (DEV-14 to DEV-17, DEV-19); they are
exploratory. H-BR1 to H-BR6 are the confirmatory part only because they were frozen before any protocol v6 run (DEV-18),
and only if protocol v6 is frozen before its first run. The repository records no v6 run; a run made on the owner's
machine and not recorded is outside what the repository can show. Direction of the bias: not applicable to the values;
the risk is a rule shaped by a result. Mitigation: the freeze order and the dated deviation log.

**(f) Further threats documented elsewhere in the repository.**

- Primary voltage and source voltage. The primary voltage of each feeder is a required build input given on the command
  line (`docs/BDGD.md`, workflow); in `protocol/protocol-v6.json` it is an owner placeholder, and the command examples
  use one example value. That the value is an owner assumption not present in the data is not stated in the repository in
  those words. The per-unit voltage of the source is a build option with a default in the converter
  (`BuildOptions.source_vm_pu`), which `docs/BDGD.md` does not discuss for Brazilian feeders; group W (H-BR5) sweeps it,
  and the fixed-tap threat of `docs/STUDY_DESIGN.md` applies. Direction of the bias: unknown.
- Load factor, short-circuit voltage and power factor. The load factor has no default and scales every capacity
  (`docs/BDGD.md`, modelling choices); the short-circuit voltage is a build input used when the data has none; the load
  power factor is an assumption for low-voltage consumers with no PRODIST reference found. In the one release inspected the
  transformer impedance in `EQTRMT` looked like catalogue defaults, and the builder still prefers it (flagged in the
  report). The owner's values for the first two are open parameters of protocol v6. Direction: unknown.
- No regulatory source for two limits: the PV power factor is a study parameter and the transformer loading limit is an
  engineering assumption; it binds on several networks and decides some capacities (`docs/BDGD.md`, `docs/REGULATORY_MAP.md`).
  It bears directly on H-BR3.
- Existing PV. Protocol v6 fixes `existing_pv` to `remove`: the empty feeder is studied; `keep` studies additional
  capacity (`docs/BDGD.md`, modelling choices). The capacity is that of an empty feeder, not of the feeder as built.
- The thresholds of the shortlist are the default values of the tool, adopted with the rule (`docs/BDGD.md`); the
  preference for larger networks has no regulatory source. A different threshold can select other feeders; direction
  unknown.
- Transformer rating for H-BR3 is read from the network of the run, and a network with more than one transformer was not
  exercised; the three-phase path of `--nominal-pair` was not run; the mapping of secondary kV to nominal pair is not
  checked against `--bdgd-lv-kv` by the study script (`docs/PROTOCOL_V6_PLAN.md`, gaps 4, 10 and 11).
- Time resolution. The QSTS series has quarter-hour steps, and the duration criteria are defined on ten-minute readings
  (`docs/STUDY_DESIGN.md`, threat "10-minute criterion on 15-minute data"); the effect is recorded for the main case
  only, and not for the Brazilian feeders.
- Anticipated objection on balanced modelling. ENWL / University of Manchester LVNS Deliverable 3.6, as read in
  `docs/LITERATURE.md`, section 11.2, states that "Utilization of single-phase (balanced) network and load
  representations underestimates the impacts of LCT" and that low-resolution data also underestimate the impacts. It
  applies to the balanced core of this study, which inherits the direction of the underestimation of impact (no magnitude
  is claimed there). Reply: the study does not deny it; it states balanced-equivalent capacities (threat (a)) and does not
  test unbalance (H-BR6 untested).
- Connection mix. Most consumer rows of the one distributor file inspected were single-phase plus neutral, "observed in
  one distributor's file, not generalised" (`docs/BDGD.md`); other distributors may differ, and the share of connections
  that the equivalent hides is per feeder (threat (a)).
- Execution of H-BR1. The two band readings share the upper edge, so the capacities can be equal where the upper edge
  binds, and H-BR1 may be reported as "no difference" for some or all feeders; that is a result and not a failure of the
  run (DEV-20).

## 7. What is not claimed

- Not a compliance or interconnection-approval study (`docs/POSITIONING.md`, section (b), item 2; level 6, out of scope).
  Capacity here is not the regulatory no-flow-inversion limit (`docs/REGULATORY_MAP.md`).
- No claim about real Brazilian feeders as a population: the feeders are chosen by a rule (adopted, DEV-21) from the releases
  available; a statement is about the selected feeders only (`docs/HYPOTHESES.md`, "What is not claimed").
- No validation against field measurements. The OpenDSS comparison is a solver check on the same balanced network; it
  does not validate the BDGD data or the converter (`docs/VALIDATION.md`, "BDGD feeders" and "Limits of this validation").
  No BDGD feeder has a row there yet.
- No statement that criteria readings are final. EN 50160 and ANSI C84.1 are provisional (`to_verify`); the PRODIST
  reading is Module 8 v13 with the caveats of threat (d).
- No claim of priority or exclusivity. The only sentence of contribution is the one in `README.md` and in
  `docs/POSITIONING.md`, section (f), which covers three SimBench networks and no Brazilian feeder; this file adds no
  other sentence of contribution and does not use "first", "only" or "unique" as a claim.
- No causal claim from a comparison of H1 type: a difference between two criteria on the same series is a measured
  difference under named criteria, not an explanation.
- Results, when they exist, are exploratory unless produced by a frozen protocol under its frozen hypotheses; anything
  else, including every post hoc reading, is reported as exploratory.

## 8. Open items for the owner

Only items the repository itself lists as open.

- The selection rule is adopted (DEV-21). Open: fill `feeders.selection_rule` and `feeders.exclusions` of
  `protocol/protocol-v6.json`, and state the reason for using both voltage systems in the shortlist (`docs/BDGD.md`).
- Supply the open parameters of protocol v6: exclusions with names, label and primary voltage of every feeder, load
  factor, short-circuit voltage, the operating point shared by groups S and T and the sweeps, whether to keep ids, and
  the run time of each run (`docs/PROTOCOL_V6_PLAN.md`, "Open parameters the owner must supply").
- Decide each runner gap that changes what a frozen hypothesis tests, including the band reading of H-BR1 and the pair for
  the stochastic and QSTS runs (gaps 1 and 7 to 9), and the three-phase and kV-to-pair points (gaps 10 and 11).
- Build a series per feeder for group R and decide whether a typical-curve series is acceptable for H-BR2; without it H-BR2
  stays untested (gap 2). H-BR6 stays untested until an unbalanced build exists.
- Freeze `protocol/protocol-v6.json` in its own commit and write the next free deviation-log row (its SHA-256, the group
  mapping and the freeze commit); only then run, and commit the provenance of the results separately.
- Attribution notice and the open points 1 to 5 of "Licence, attribution and data policy" in `docs/BDGD.md`; the notice in
  the README data section once Brazilian feeders are used.
- The per-distributor cross-tab for `TEN_FORN` code 22 (`docs/BDGD.md`); the shortlist was rerun for DEV-21.
- The proposed OpenDSS tolerance for BDGD feeders is a proposal until the owner records it (`docs/VALIDATION.md`).
- Sources still to be added or read: the statements by the authors in `docs/POSITIONING.md` (Notes, item 1); the works
  of `docs/LITERATURE.md`, section 11.10 ("To read before citing"), in particular the BDGD-to-OpenDSS work read only as a
  snippet, before any sentence about a gap in BDGD-to-power-flow work; PRODIST Module 8 v14, Module 10 and the BDGD manual
  (`docs/REGULATORY_MAP.md`, sections 6 and 7).
