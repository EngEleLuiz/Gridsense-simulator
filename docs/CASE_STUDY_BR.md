# Brazilian case study (BDGD): four low-voltage feeders

## Summary for a distribution engineer

**Networks.** Four low-voltage feeders, each the network behind one distribution transformer, converted from ANEEL's
BDGD (edition V11, position date 2025-12-31) as balanced three-phase equivalents. The elektro feeders are Neoenergia
Elektro (220/127 V), the mux feeders Mux Energia (380/220 V).

**How much PV.** Hosting capacity here is installed PV as a multiple of the feeder's nominal load. These are the
snapshot (deterministic) values: load at 0.25 of nominal, existing PV removed, unity power factor, PRODIST Module 8
band of the feeder's voltage pair (`docs/RESULTS_V6.md`, sections 2 and 3).

| Feeder (transformer) | Rating (kVA) | Capacity | What limits it first |
|---|---|---|---|
| elektro-a (GUA04263) | 225.0 {{trace protocol=protocol-v6 run=S-elektro-a-prodist method=deterministic field=params.transformer_rating_kva}} | 0.609 {{trace protocol=protocol-v6 run=S-elektro-a-prodist method=deterministic field=lambda_max}} | loading of a line (`line_12`) |
| elektro-b (RIC08441) | 150.0 {{trace protocol=protocol-v6 run=S-elektro-b-prodist method=deterministic field=params.transformer_rating_kva}} | 0.922 {{trace protocol=protocol-v6 run=S-elektro-b-prodist method=deterministic field=lambda_max}} | loading of a line (`line_67`) |
| mux-a (1_156) | 112.5 {{trace protocol=protocol-v6 run=S-mux-a-prodist method=deterministic field=params.transformer_rating_kva}} | 0.844 {{trace protocol=protocol-v6 run=S-mux-a-prodist method=deterministic field=lambda_max}} | loading of the transformer |
| mux-b (1_43) | 75.0 {{trace protocol=protocol-v6 run=S-mux-b-prodist method=deterministic field=params.transformer_rating_kva}} | 0.781 {{trace protocol=protocol-v6 run=S-mux-b-prodist method=deterministic field=lambda_max}} | loading of the transformer |

**Read these with care.**

- The limit is thermal in all four, not voltage. The 100 % loading limit of lines and transformer is an engineering
  assumption with no Module 8 source.
- The balanced model over-estimates capacity, and nothing was compared with field measurements.
- The source voltage matters: with 1.05 pu at the source the four capacities fall to between 0.312 and 0.336
  (section 7).

**Hypotheses.** H-BR1, H-BR2, H-BR3 and H-BR4: **not supported**. H-BR5 (stable feeder ranking): **no result**.
H-BR6 (unbalance): **untested**. Numbers and caveats are in section 5.

**Solver check.** pandapower and OpenDSS agree within the 1e-3 pu tolerance fixed in advance (DEV-22): the largest
voltage difference ranges from 1.9e-05 to 4.8e-05 pu over the four feeders, and the deterministic hosting-capacity
difference is 0.0 % in each (`docs/VALIDATION.md`, "BDGD feeders"). **This validates the solver, not the BDGD data or
the converter.**

Derived from BDGD data (Neoenergia Elektro and Mux Energia, edition V11, position date 2025-12-31). Contains
information from the Base de Dados Geografica da Distribuidora (BDGD), ANEEL (STD/ANEEL),
<https://dadosabertos.aneel.gov.br/dataset/base-de-dados-geografica-da-distribuidora-bdgd>, made available under the
Open Database License (ODbL), <https://opendatacommons.org/licenses/odbl/1-0/>.

Every statement below points to the file that holds it; where the repository does not say, the text says "not stated
in the repository". The files cited are the authority, not this document.

## 1. Status and scope

Written against commit `2784814`.

- The hypotheses H-BR1 to H-BR6 are frozen (`docs/HYPOTHESES.md`, section "H-BR, the Brazilian BDGD case", DEV-18).
- Protocol v6 is **frozen** (commit `5b9ff77`; the SHA-256 of `protocol/protocol-v6.json` is in DEV-23).
- The protocol v6 runs are **recorded**: `provenance/results-summary.csv` has protocol v6 rows (commit `1901dbd`),
  made at commit `99480a7` from a clean tree and carrying the protocol SHA-256 of DEV-23. The results record is
  `docs/RESULTS_V6.md`; every result number of this file is taken from it, or from the BDGD table of
  `docs/VALIDATION.md`.
- The OpenDSS cross-check of the four feeders is recorded (`docs/VALIDATION.md`, "BDGD feeders").
- The frozen H-BR text still calls protocol v6 "not yet written" and says that the series of H-BR2 is not implemented.
  Both were written at the H-BR freeze. The frozen section is not edited; DEV-23 and DEV-24 record what changed.
- Networks, as counted in the BDGD table of `docs/VALIDATION.md`: elektro-a 47 buses, 311 loads, 45 lines; elektro-b
  72, 303, 70; mux-a 187, 201, 185; mux-b 167, 167, 165.
- Scope: the converter builds a balanced positive-sequence equivalent of the low-voltage network behind one
  distribution transformer (`docs/BDGD.md`). The study is about the feeders the selection rule picks, and about nothing
  else (section 8).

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
  Protocol v6 does not pass it (`keep_bdgd_ids` is false); the table of `docs/VALIDATION.md` maps each hashed name to its
  transformer identifier.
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
  feeders are used, next to every derived value, and in the dissertation. Status: open. The notice is in the summary of
  this file; `README.md` does not carry it, although the Brazilian feeders are now used. Open points 1 to 5 of that
  section (per-distributor terms, the manual and Module 10 not searched for licence terms, the legal instruments not
  read, the legal judgement on a single feeder as a substantial part, personal-data statements) are open and are not
  resolved here.

## 3. Feeder selection and its limits

- The selection rule is **adopted** (`docs/BDGD.md`, "Selection of the Brazilian feeders", status ADOPTED: it is the
  selection rule of checklist item A8b from the commit that adds that text, recorded in the deviation log as DEV-21,
  commit `224ea4f`). The shortlist was produced with `--feeders 4 --min-per-class 2 --diversity-by distributor
  --mv-kv 13.8` and the default admission thresholds. Where a column or an option of that section still reads DRAFT,
  that label names the default value of the tool and is not a pending decision. Every threshold is a command-line
  parameter of `scripts/bdgd_shortlist.py`. The frozen `protocol/protocol-v6.json` carries the rule
  (`feeders.selection_rule`, "adopted at commit 24ab069 (DEV-21)") and states that no feeder was excluded by hand
  (`feeders.exclusions`; candidates that failed the thresholds are listed with reasons in
  `data-manifests/shortlist.json`). The per-feeder `rule` field of the committed manifests still reads "DRAFT" as
  written by the tool.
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

Run group of protocol v6 that tests each hypothesis (DEV-23; `protocol/protocol-v6.json`), with the decision of
`docs/RESULTS_V6.md`, section 2.

| Hypothesis | Group | How it was run | Decision |
|---|---|---|---|
| H-BR1 | Q_br_voltage_base | 380/220 V feeders only; two readings of the Module 8 band in a deterministic run, not the two duration criteria the frozen text names (DEV-20) | not supported |
| H-BR2 | R_br_qsts_duration | typical-curve series (DEV-22, DEV-24) | not supported |
| H-BR3 | S_br_binding_constraint | deterministic runs | not supported |
| H-BR4 | T_br_allocation | the two arms read different lower band edges (DEV-22) | not supported |
| H-BR5 | U_br_trafo_limit, V_br_operating_point, W_br_source_voltage, X_br_power_factor | ranked against the base of group S (`docs/PROTOCOL_V6_PLAN.md`, gap 5) | no result |
| H-BR6 | none | needs an unbalanced BDGD build, which does not exist; listed under `untested` in the protocol with no runs | untested |

H-BR2 differs between files. The frozen H-BR text and the group R note of the frozen protocol (`runnable_with_current_runner`
false) say that the construction of the series is not implemented, while the same protocol holds the group R runs, DEV-22
records the series and DEV-24 records that H-BR2 is evaluated with the metric and decision rule of the frozen text,
unchanged. DEV-24 says it was written before any H-BR2 result was read; it was committed (`5a267c1`) after the
provenance of the runs (`1901dbd`), so the git history alone does not show that order.

## 5. Results and where each is traced

All values are from `docs/RESULTS_V6.md`, which also lists every run, its result file and its SHA-256. Capacity is the
lower end of a bracket 0.01 wide; a difference at or below that width is a tie.

### Capacity per feeder

Snapshot and stochastic runs. The stochastic columns are the value with 60 scenarios, the upper end of its 95 %
interval, the value with 200 scenarios, and the values with the low and the high adoption range.

| Feeder | Snapshot | Stochastic | Upper end | 200 scenarios | Low adoption | High adoption |
|---|---|---|---|---|---|---|
| elektro-a | 0.609 {{trace protocol=protocol-v6 run=S-elektro-a-prodist method=deterministic field=lambda_max}} | 0.266 {{trace protocol=protocol-v6 run=T-elektro-a-prodist-stoch method=stochastic field=lambda_max}} | 0.305 {{trace protocol=protocol-v6 run=T-elektro-a-prodist-stoch method=stochastic field=hc_lambda_ci_high}} | 0.250 {{trace protocol=protocol-v6 run=T-elektro-a-prodist-n200 method=stochastic field=lambda_max}} | 0.188 {{trace protocol=protocol-v6 run=T-elektro-a-prodist-adopt0.1-0.4 method=stochastic field=lambda_max}} | 0.406 {{trace protocol=protocol-v6 run=T-elektro-a-prodist-adopt0.7-1.0 method=stochastic field=lambda_max}} |
| elektro-b | 0.922 {{trace protocol=protocol-v6 run=S-elektro-b-prodist method=deterministic field=lambda_max}} | 0.438 {{trace protocol=protocol-v6 run=T-elektro-b-prodist-stoch method=stochastic field=lambda_max}} | 0.523 {{trace protocol=protocol-v6 run=T-elektro-b-prodist-stoch method=stochastic field=hc_lambda_ci_high}} | 0.469 {{trace protocol=protocol-v6 run=T-elektro-b-prodist-n200 method=stochastic field=lambda_max}} | 0.305 {{trace protocol=protocol-v6 run=T-elektro-b-prodist-adopt0.1-0.4 method=stochastic field=lambda_max}} | 0.672 {{trace protocol=protocol-v6 run=T-elektro-b-prodist-adopt0.7-1.0 method=stochastic field=lambda_max}} |
| mux-a | 0.844 {{trace protocol=protocol-v6 run=S-mux-a-prodist method=deterministic field=lambda_max}} | 0.844 {{trace protocol=protocol-v6 run=T-mux-a-prodist-stoch method=stochastic field=lambda_max}} | 0.844 {{trace protocol=protocol-v6 run=T-mux-a-prodist-stoch method=stochastic field=hc_lambda_ci_high}} | 0.844 {{trace protocol=protocol-v6 run=T-mux-a-prodist-n200 method=stochastic field=lambda_max}} | 0.852 {{trace protocol=protocol-v6 run=T-mux-a-prodist-adopt0.1-0.4 method=stochastic field=lambda_max}} | 0.844 {{trace protocol=protocol-v6 run=T-mux-a-prodist-adopt0.7-1.0 method=stochastic field=lambda_max}} |
| mux-b | 0.781 {{trace protocol=protocol-v6 run=S-mux-b-prodist method=deterministic field=lambda_max}} | 0.781 {{trace protocol=protocol-v6 run=T-mux-b-prodist-stoch method=stochastic field=lambda_max}} | 0.781 {{trace protocol=protocol-v6 run=T-mux-b-prodist-stoch method=stochastic field=hc_lambda_ci_high}} | 0.781 {{trace protocol=protocol-v6 run=T-mux-b-prodist-n200 method=stochastic field=lambda_max}} | 0.773 {{trace protocol=protocol-v6 run=T-mux-b-prodist-adopt0.1-0.4 method=stochastic field=lambda_max}} | 0.781 {{trace protocol=protocol-v6 run=T-mux-b-prodist-adopt0.7-1.0 method=stochastic field=lambda_max}} |

Time-series (QSTS) runs, on typical-curve series of four weeks; the value is the minimum over the weeks.

| Feeder | DRP and DRC allowance | Zero tolerance |
|---|---|---|
| elektro-a | 1.555 {{trace protocol=protocol-v6 run=R-elektro-a-drp-drc method=qsts field=lambda_max}} | 1.555 {{trace protocol=protocol-v6 run=R-elektro-a-tau0 method=qsts field=lambda_max}} |
| elektro-b | 1.695 {{trace protocol=protocol-v6 run=R-elektro-b-drp-drc method=qsts field=lambda_max}} | 1.695 {{trace protocol=protocol-v6 run=R-elektro-b-tau0 method=qsts field=lambda_max}} |
| mux-a | 0.906 {{trace protocol=protocol-v6 run=R-mux-a-drp-drc method=qsts field=lambda_max}} | 0.906 {{trace protocol=protocol-v6 run=R-mux-a-tau0 method=qsts field=lambda_max}} |
| mux-b | 0.820 {{trace protocol=protocol-v6 run=R-mux-b-drp-drc method=qsts field=lambda_max}} | 0.820 {{trace protocol=protocol-v6 run=R-mux-b-tau0 method=qsts field=lambda_max}} |

The time-series values are not comparable with the snapshot values as measurements of the same thing: the load and PV
are different inputs (threat (b)).

### Limiting criterion

- Snapshot runs: line loading on `line_12` (elektro-a) and `line_67` (elektro-b), transformer loading on mux-a and
  mux-b (summary table).
- QSTS runs: a PV-attributable overload in all eight. The voltage duration allowance never sets the capacity.
- Stochastic runs: the record does not state a binding constraint.

### Decisions on H-BR1 to H-BR6

The metric and decision rule of each are those of section 4. The percentages below are derived figures quoted from the
analyzer output in `docs/RESULTS_V6.md`, section 2.

- **H-BR1: not supported.** On both 380/220 V feeders the two readings of the band give the same capacity: mux-a
  0.844 {{trace protocol=protocol-v6 run=Q-mux-a-m8-phase-neutral method=deterministic field=lambda_max}} (phase-neutral) and 0.844 {{trace protocol=protocol-v6 run=Q-mux-a-m8-line-line method=deterministic field=lambda_max}} (line-line), mux-b
  0.781 {{trace protocol=protocol-v6 run=Q-mux-b-m8-phase-neutral method=deterministic field=lambda_max}} and 0.781 {{trace protocol=protocol-v6 run=Q-mux-b-m8-line-line method=deterministic field=lambda_max}}. The snapshot runs of these feeders are bound by
  transformer loading, not by voltage. Caveats: which column of Table 5 is line-line is inferred (DEV-08, DEV-13); the
  arms differ through `--nominal-pair` (DEV-20); both feeders are from one distributor (DEV-21).
- **H-BR2: not supported.** Allowance and zero tolerance give the same capacity on all four feeders (g = +0.0 %).
  Caveats: this is about typical-curve series, not measurements; four weeks is below the sample-size floor of
  `--check-n`, so no conclusion about a distribution is drawn; the series step is 15 min and the criterion reading
  10 min, so the counts are per step; and an overload binds in every row, so the voltage allowance that the hypothesis
  is about was never what set the capacity.
- **H-BR3: not supported.** The smallest transformer (mux-b) is thermally bound, but the largest (elektro-a) is bound
  by a line, not by voltage. No feeder is voltage bound in the snapshot runs. The thermal limits that decide this are
  an engineering assumption.
- **H-BR4: not supported.** The stochastic capacity is well below the snapshot one on elektro-a (-56.4 %) and
  elektro-b (-52.5 %), and equal to it on mux-a and mux-b (+0.0 %); the rule asks for every feeder. Caveats: the two
  arms differ in the lower band edge as well as in the method (DEV-22); 60 scenarios is below the sample-size floor of
  `--check-n`, so no conclusion about a distribution is drawn.
- **H-BR5: no result.** Five load levels of the operating-point sweep overload a line or the transformer before any PV
  and have no capacity, so the sweep cannot be ranked and the hypothesis has no decision. Of the other sweeps, the
  ranking changes with the transformer loading limit (120, 140, 160 and 180 %) and with the source voltage (1.04 and
  1.05 pu), and does not change with the power factor.
- **H-BR6: untested.** It needs an unbalanced BDGD build, which does not exist.

### Where the numbers come from

- **Trace tags.** A number cited as a result carries a tag right after it,
  `{{trace protocol=<id> run=<run> method=<method> field=<field>}}`. `scripts/check_traceability.py` resolves it to a
  result row (latest by run timestamp), requires the git commit and device in the row, the protocol id, protocol SHA-256
  and commit in the run marker, and that the SHA-256 equals that of the protocol file as it is now. A second kind,
  `source=validation`, cites an OpenDSS cross-check report. The checker has no `source=protocol` attribute: protocol rows
  are identified by `protocol=`, `run=`, `method=` and `field=`. Command:
  `python3 scripts/check_traceability.py --results data/protocol-v6 --docs docs/CASE_STUDY_BR.md --require-tags
  --strict-tables`. With `--strict-tables` a decimal in a table row without a tag fails; a table of inputs is excepted by
  the comment `<!-- trace: parameters -->`.
- **Analysis.** `python3 scripts/analyze_protocol.py data/protocol-v6 --check-n` prints the decisions above. The
  `--check-n` floors fail for groups R and T, and the command exits with status 1 because of them.
- **Manifest and hash chain.** Inputs: `data-manifests/` (release SHA-256, edition, date). Runs: the frozen
  `protocol/protocol-v6.json`, its SHA-256 recorded in DEV-23. Outputs: `data/protocol-v6` (git-ignored), summarised in
  `provenance/results-summary.csv` and `provenance/results-manifest.sha256` by `scripts/build_results_summary.py`,
  committed separately. The network file of a run is hashed in the row (`params.network_source`).
- **Changes after the freeze.** The H-BR text is never edited; any change after the freeze commit (a statement, a metric,
  a threshold, the selection rule, a hypothesis added or removed) is a new dated row of the deviation log in
  `docs/HYPOTHESES.md`. The same applies to a change of how a frozen hypothesis is run (DEV-20 is the example).
- **Solver cross-check.** Its trace is the SHA-256 of each result file in the table of `docs/VALIDATION.md`. The files
  are untracked, carry no git commit and no timestamp, and do not record the primary voltage, load factor or transformer
  impedance options; no trace-tag resolver exists for them (same section). DEV-22 sets no threshold for the
  hosting-capacity difference. `provenance/validation-summary.csv` does not hold these results.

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
and no measured series is used. The series of protocol v6 (DEV-22) use the `CRVCRG` curves of day type DU, with one
INMET PV series per feeder from a nearby station chosen by loader quality checks and daylight coverage, over 28 days from
2025-01-06; the load column of the bundled SimBench profile only satisfies the data tool and is replaced. The series of
`gridsense-bdgd series` comes from the `CRVCRG` typology curves of one explicit day type, scaled by annual energy:
one day type, no seasonality, one day repeated, the same shape for every consumer of a class, and the unit and time axis
of `POT_xx` unverified (`docs/BDGD.md`, assumptions 1 to 6). The study applies one aggregate multiplier to every load, so
the diversity between consumers is lost; the per-load matrix is written next to it and the study does not read it. The
duration criteria count readings per window; what a load series without day-to-day variation and without diversity does
to those counts is not stated in the repository, so the direction of the bias is unknown. Limit: a result on this series
is a typical-curve sensitivity case, not a validation against measured load, and no claim about the QSTS capacity of a
real feeder rests on it alone. Mitigation: compare it with the snapshot run of the same feeder at the nominal load;
protocol v6 has no snapshot run at the nominal load (its highest load level is 0.50).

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
stated in the repository. The manifests of the four selected feeders (`data-manifests/feeders/`) carry no
`CONSUMER_VOLTAGE_CODE_MISMATCH` issue. Direction of the bias on the selection: unknown. Research notes
(`research/`) are not in the repository. Mitigation: the code is not silently accepted; the check names the mismatch.

**(d) The rounded lower band edge.** Affects deterministic runs read on the framework band `prodist_m8_bt`, the
phase-neutral arm of group Q (H-BR1), and the stochastic runs of group T and QSTS runs of group R, which protocol v6 runs
without a nominal pair (DEV-22; for group R, `protocol/protocol-v6.json` records the duration criterion's own band, with
the framework limits also read). The lower edge of the low-voltage band is a rounding of 202 V over 220 V, kept for
continuity with frozen results (DEV-10; `docs/REGULATORY_MAP.md`, section 3; `criteria/jurisdictions/README.md`, status
vocabulary). Direction: slightly stricter on the lower side (DEV-10). In the expanded protocol every other deterministic
run carries the band of its own nominal pair, computed from volts (`docs/PROTOCOL_V6_PLAN.md`, gap 3). What was read:
PRODIST Module 8 v13 (REN 956/2021, Annex 8.A, Tables 4 and 5). What was not: a consolidated v14 was not found and not
read; `docs/REGULATORY_MAP.md` reports the amending act REN 1.137/2025 as read and as not touching Annex 8.A, while
DEV-08 and `docs/BDGD.md` say the amending resolution was not read: the repository words this point in two ways, and the
safe wording of `docs/REGULATORY_MAP.md` is "v13 plus the REN 1.137/2025 amendments". What is inferred: which table column
is line-line and which is phase-neutral (DEV-13), and the 127 V criterion file, which is unvalidated (`docs/BDGD.md`).

Two consequences for protocol v6. The deterministic runs read the band of the feeder's nominal pair and the stochastic
runs do not, so the two arms of H-BR4 differ in the lower band edge as well as in the method (DEV-22, stated there as a
limitation). The duration criterion of the group R runs carries its own band on a 220 V base whatever the pair
(`protocol/protocol-v6.json`, `criteria_by_pair`); for a 380/220 V feeder that is the phase-neutral column applied on a
line-line bus scale (`docs/PROTOCOL_V6_PLAN.md`, gap 8).

**(e) Post hoc rules of protocol v5 and earlier.** Affects how the Brazilian results may be read, not their values. The
hypotheses H1 to H5 and the rules for protocols v2 and v3 were written after the runs had been seen (`docs/HYPOTHESES.md`,
"Freeze date"; DEV-04 records only that the file was committed as a draft while its own rule, to be frozen before v2 and
v3 run on a clean tree, was not met), and the qualification rules of groups N, O and P and the ranking-stability threshold
after the v5 results (DEV-14 to DEV-17, DEV-19); they are exploratory. H-BR1 to H-BR6 are the confirmatory part only
because they were frozen before any protocol v6 run (DEV-18), and only if protocol v6 is frozen before its first run. The
recorded rows come from commit `99480a7`, which contains the freeze commit `5b9ff77`; a run made on the owner's machine and
not recorded is outside what the repository can show. For H-BR2 see also the order of DEV-24 in section 4. Direction of the
bias: not applicable to the values; the risk is a rule shaped by a result. Mitigation: the freeze order and the dated
deviation log.

**(f) Further threats documented elsewhere in the repository.**

- Primary voltage and source voltage. The primary voltage of each feeder is a required build input given on the command
  line (`docs/BDGD.md`, workflow); protocol v6 uses 13.8 kV for the four feeders (DEV-22), the value the command examples
  also use. That the value is an owner assumption not present in the data is not stated in the repository in
  those words. The per-unit voltage of the source is a build option with a default in the converter
  (`BuildOptions.source_vm_pu`), which `docs/BDGD.md` does not discuss for Brazilian feeders; group W (H-BR5) sweeps it
  (section 7), and the fixed-tap threat of `docs/STUDY_DESIGN.md` applies. The actual source voltage of these feeders is
  not known, so the direction of the bias is unknown.
- Load factor, short-circuit voltage and power factor. The load factor has no default and scales every capacity of a
  feeder with a consumer that has no typical curve (`docs/BDGD.md`, modelling choices); the short-circuit voltage is a build
  input used when the data has none; the load power factor is an assumption for low-voltage consumers with no PRODIST
  reference found. In the one release inspected the transformer impedance in `EQTRMT` looked like catalogue defaults, and
  the builder still prefers it (flagged in the report). DEV-22 states that protocol v6 passes the load factor and the
  short-circuit voltage because the schema requires them and that neither is used: every consumer of the four feeders has a
  typical curve and all four transformers take their impedance from the equipment layer, which looked like catalogue
  defaults in the quality report. Direction: unknown.
- Sample size. Group R gives four weekly windows and group T 60 scenarios (200 in the `n200` runs), below the floors of
  `--check-n` for both groups: no conclusion about a distribution should be drawn from them.
- What binds in the QSTS runs. All eight rows of group R are bound by a PV-attributable overload, so they say nothing
  about how a duration allowance on voltage changes a capacity that voltage limits.
- Missing operating points. Five load levels of group V overload a line or the transformer before any PV
  (`baseline_infeasible`) and have no capacity, which leaves H-BR5 with no result.
- Thermal limits. The 100 % limits of lines and transformer are an engineering assumption with no Module 8 source
  (`hosting_capacity/limits.py`), and they bind results here.
- Flagged transformer impedance. The four selected manifests carry the warning `TRANSFORMER_IMPEDANCE_FROM_EQUIPMENT`
  (`data-manifests/feeders/`). The frozen H-BR section names "a flagged transformer impedance" among the conditions that
  exclude a feeder; no feeder was excluded, and whether this warning is that flag is not stated in the repository.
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
  (`docs/STUDY_DESIGN.md`, threat "10-minute criterion on 15-minute data"). The counts of the eight QSTS rows are per
  step (`resolution_matches_criterion` false); the size of the effect on these feeders was not measured.
- Anticipated objection on balanced modelling. ENWL / University of Manchester LVNS Deliverable 3.6, as read in
  `docs/LITERATURE.md`, section 11.2, states that "Utilization of single-phase (balanced) network and load
  representations underestimates the impacts of LCT" and that low-resolution data also underestimate the impacts. It
  applies to the balanced core of this study, which inherits the direction of the underestimation of impact (no magnitude
  is claimed there). Reply: the study does not deny it; it states balanced-equivalent capacities (threat (a)) and does not
  test unbalance (H-BR6 untested).
- Connection mix. Most consumer rows of the one distributor file inspected were single-phase plus neutral, "observed in
  one distributor's file, not generalised" (`docs/BDGD.md`); other distributors may differ, and the share of connections
  that the equivalent hides is per feeder (threat (a)).
- Execution of H-BR1. The two band readings share the upper edge, so DEV-20 noted that the capacities can be equal and
  that "no difference" is a result and not a failure of the run. They are equal on both feeders, whose snapshot runs are
  bound by transformer loading: the test says little about which reading would matter where voltage binds.

## 7. What would change the answer

"The answer" is the capacities, the limiting criterion and the hypothesis decisions of section 5. A change of any
assumption below could alter them. Protocol v6 varied some of them (third column); for those marked "no", no size or
direction of the change is claimed.

| Assumption as run | What could be different | Swept in protocol v6 | Source |
|---|---|---|---|
| Balanced three-phase equivalent | an unbalanced build with the real phase connections and a neutral | no (H-BR6 untested) | `docs/BDGD.md`, "The balanced-model limitation" |
| Conductors, ratings and topology as the BDGD records them | data corrected by the distributor or by a field check | no | `docs/VALIDATION.md`, "BDGD feeders" |
| Transformer impedance from the equipment layer | nameplate or test-report impedance | no | DEV-22; `docs/BDGD.md` |
| Typical curves, one day type, four weeks, one station per feeder | measured load, other day types and seasons, other irradiance | no | DEV-22; `docs/BDGD.md`, "QSTS series from typical curves" |
| One load multiplier (operating point) | another operating point | group V | DEV-22; `protocol/protocol-v6.json` |
| Transformer loading limit, an engineering assumption | a limit set by the distributor or a regulation | group U | `docs/BDGD.md`; `docs/REGULATORY_MAP.md` |
| Line loading limit of the study | another limit | no | `docs/VALIDATION.md`, run settings; `protocol/protocol-v6.json`, `groups` |
| Source voltage (tap position) | another voltage at the transformer primary | group W | `docs/STUDY_DESIGN.md`; `protocol/protocol-v6.json` |
| Primary voltage given on the command line | the actual primary voltage of each feeder | no | DEV-22 |
| PV power factor, a study parameter | another inverter setting | group X | `docs/BDGD.md`; `docs/REGULATORY_MAP.md` |
| Reading of the Module 8 columns as line-line and phase-neutral | a confirmed or reversed assignment | group Q, for the two readings only | DEV-08, DEV-13 |
| Band of the stochastic and QSTS runs | the band of the feeder's nominal pair | no | DEV-22; `docs/PROTOCOL_V6_PLAN.md`, gaps 7 to 9 |
| Stochastic allocation: quantile, adoption range, scenario count | other values | group T, adoption range and scenario count only | `protocol/protocol-v6.json`, `fixed_parameters` |
| Existing PV removed | the feeder as built, studying additional capacity | no | `docs/BDGD.md`, modelling choices |
| Four feeders under the default admission thresholds | other thresholds, distributors or feeders | no | `docs/BDGD.md`, "Selection of the Brazilian feeders" |

### What the sweeps showed

One factor at a time against the snapshot base (load 0.25 of nominal). Columns, left to right: transformer loading limit
raised to 180 %; lowest load level, 0.10; highest load level that still has a capacity (0.30 for elektro-a, 0.45 for
mux-b, 0.50 for the other two); source voltage 1.05 pu; PV power factor 0.92.

| Feeder | Base | Transformer limit | Lowest load | Highest load | Highest source voltage | Lowest power factor |
|---|---|---|---|---|---|---|
| elektro-a | 0.609 {{trace protocol=protocol-v6 run=S-elektro-a-prodist method=deterministic field=lambda_max}} | 0.609 {{trace protocol=protocol-v6 run=U-elektro-a-prodist-180 method=deterministic field=lambda_max}} | 0.469 {{trace protocol=protocol-v6 run=V-elektro-a-prodist-x0.10 method=deterministic field=lambda_max}} | 0.648 {{trace protocol=protocol-v6 run=V-elektro-a-prodist-x0.30 method=deterministic field=lambda_max}} | 0.312 {{trace protocol=protocol-v6 run=W-elektro-a-prodist-1.05 method=deterministic field=lambda_max}} | 0.461 {{trace protocol=protocol-v6 run=X-elektro-a-prodist-0.92 method=deterministic field=lambda_max}} |
| elektro-b | 0.922 {{trace protocol=protocol-v6 run=S-elektro-b-prodist method=deterministic field=lambda_max}} | 0.922 {{trace protocol=protocol-v6 run=U-elektro-b-prodist-180 method=deterministic field=lambda_max}} | 0.781 {{trace protocol=protocol-v6 run=V-elektro-b-prodist-x0.10 method=deterministic field=lambda_max}} | 1.141 {{trace protocol=protocol-v6 run=V-elektro-b-prodist-x0.50 method=deterministic field=lambda_max}} | 0.320 {{trace protocol=protocol-v6 run=W-elektro-b-prodist-1.05 method=deterministic field=lambda_max}} | 0.758 {{trace protocol=protocol-v6 run=X-elektro-b-prodist-0.92 method=deterministic field=lambda_max}} |
| mux-a | 0.844 {{trace protocol=protocol-v6 run=S-mux-a-prodist method=deterministic field=lambda_max}} | 1.172 {{trace protocol=protocol-v6 run=U-mux-a-prodist-180 method=deterministic field=lambda_max}} | 0.711 {{trace protocol=protocol-v6 run=V-mux-a-prodist-x0.10 method=deterministic field=lambda_max}} | 1.062 {{trace protocol=protocol-v6 run=V-mux-a-prodist-x0.50 method=deterministic field=lambda_max}} | 0.336 {{trace protocol=protocol-v6 run=W-mux-a-prodist-1.05 method=deterministic field=lambda_max}} | 0.688 {{trace protocol=protocol-v6 run=X-mux-a-prodist-0.92 method=deterministic field=lambda_max}} |
| mux-b | 0.781 {{trace protocol=protocol-v6 run=S-mux-b-prodist method=deterministic field=lambda_max}} | 0.922 {{trace protocol=protocol-v6 run=U-mux-b-prodist-180 method=deterministic field=lambda_max}} | 0.641 {{trace protocol=protocol-v6 run=V-mux-b-prodist-x0.10 method=deterministic field=lambda_max}} | 0.953 {{trace protocol=protocol-v6 run=V-mux-b-prodist-x0.45 method=deterministic field=lambda_max}} | 0.320 {{trace protocol=protocol-v6 run=W-mux-b-prodist-1.05 method=deterministic field=lambda_max}} | 0.625 {{trace protocol=protocol-v6 run=X-mux-b-prodist-0.92 method=deterministic field=lambda_max}} |

- Transformer limit: no change on the elektro feeders, which are bound by a line; higher capacity on the mux feeders.
- Load level: capacity rises with the load, until the load alone overloads an element.
- Source voltage: much lower capacity at the highest level on all four feeders.
- Power factor 0.92: lower capacity on all four, ranking unchanged.

## 8. What is not claimed

- Not a compliance or interconnection-approval study (`docs/POSITIONING.md`, section (b), item 2; level 6, out of scope).
  Capacity here is not the regulatory no-flow-inversion limit (`docs/REGULATORY_MAP.md`).
- No claim about real Brazilian feeders as a population: the feeders are chosen by a rule (adopted, DEV-21) from the releases
  available; a statement is about the selected feeders only (`docs/HYPOTHESES.md`, "What is not claimed").
- No validation against field measurements. The OpenDSS comparison is a solver check on the same balanced network; it
  does not validate the BDGD data or the converter (`docs/VALIDATION.md`, "BDGD feeders" and "Limits of this validation").
  It covers deterministic snapshots, not the QSTS or stochastic estimators.
- No statement that criteria readings are final. EN 50160 and ANSI C84.1 are provisional (`to_verify`); the PRODIST
  reading is Module 8 v13 with the caveats of threat (d).
- No claim of priority or exclusivity. The only sentence of contribution is the one in `README.md` and in
  `docs/POSITIONING.md`, section (f), which covers three SimBench networks and no Brazilian feeder; this file adds no
  other sentence of contribution and does not use "first", "only" or "unique" as a claim.
- No causal claim from a comparison of H1 type: a difference between two criteria on the same series is a measured
  difference under named criteria, not an explanation.
- Only the frozen metrics and decision rules of H-BR1 to H-BR6, run under the frozen protocol, are confirmatory; every
  other reading of these results, including the comparisons of sweep values in sections 5 and 7, is exploratory.
- No conclusion about a distribution is drawn from groups R and T (sample-size floors).

## 9. Open items for the owner

Only items the repository itself lists as open, or that this file found missing when checked against it.

- A new protocol, if wanted, for what protocol v6 could not settle: more weeks and scenarios than the `--check-n`
  floors (groups R and T), operating points that have a capacity (H-BR5), and an unbalanced build (H-BR6).
- `README.md` still says BDGD support is tested on a synthetic export only, and item 12 of "QSTS series from typical
  curves" in `docs/BDGD.md` says the series tool has not been run on real data.
- `docs/RESULTS_V6.md` and the BDGD table of `docs/VALIDATION.md` show derived values without the attribution notice.
- State the reason for using both voltage systems in the shortlist (`docs/BDGD.md`).
- State whether the `TRANSFORMER_IMPEDANCE_FROM_EQUIPMENT` warning is the flagged impedance of the frozen exclusion text.
- Attribution notice and the open points 1 to 5 of "Licence, attribution and data policy" in `docs/BDGD.md`; the notice in
  the README data section.
- The per-distributor cross-tab for `TEN_FORN` code 22 (`docs/BDGD.md`); the shortlist was rerun for DEV-21.
- A trace-tag resolver for the BDGD cross-check files (`docs/VALIDATION.md`, "BDGD feeders").
- Sources still to be added or read: the statements by the authors in `docs/POSITIONING.md` (Notes, item 1); the works
  of `docs/LITERATURE.md`, section 11.10 ("To read before citing"), in particular the BDGD-to-OpenDSS work read only as a
  snippet, before any sentence about a gap in BDGD-to-power-flow work; PRODIST Module 8 v14, Module 10 and the BDGD manual
  (`docs/REGULATORY_MAP.md`, sections 6 and 7).
