# Hypotheses and decision rules

**Status: frozen (post hoc for protocols v2 and v3; see "Freeze date" below).
The Brazilian BDGD hypotheses H-BR1 to H-BR6 are frozen separately, on
2026-12-06, before any run of a protocol v6 (see "H-BR, the Brazilian BDGD case
(frozen 2026-12-06)" at the end of the file).**
Hypotheses H1 to H5 and the sensitivity rules of protocol v3 are frozen from the
date below. A change to a rule is a new, dated entry in the deviation log at the
end of the file, never an edit of the rule. The same holds for H-BR from its own
freeze date: any change to H-BR after the commit that froze it is a new dated
row of the deviation log, never an edit of the section.

## Freeze date

| | |
|---|---|
| Frozen on | 2026-12-05 |
| Frozen at commit | a684eb9 (recorded by the following commit, see DEV-12 of the deviation log) |
| Parent of the freeze commit | 1ed84b2 |
| Agreed with the advisor | not recorded; this freeze is by the author alone |

This freeze is **post hoc** for everything protocol v2 and protocol v3 produce.
The runs of both protocols had already been executed and their results had
already been seen by the author before 2026-12-05, so the rules H1 to H5 and the
sensitivity rules were not written blind. The draft of 2026-11-15 said they
would be frozen before v2 and v3 ran on a clean tree; that did not happen
(DEV-04). What the freeze does give: from 2026-12-05 the rules are fixed in the
git history, the way each one is checked is stated, and any later change is
logged with its reason. It does not turn the v2 and v3 results into
confirmatory tests. Only a hypothesis written after the freeze date and before
the runs that test it is confirmatory; that can only be the H-BR section, which
is frozen in its own dated entry (2026-12-06, at the end of the file), before
any protocol v6 file or result exists.

No result files are committed in this repository at the freeze (`data/` is not
tracked), so "committed before the first results commit" holds only in the sense
that no results commit exists. It says nothing about what the author had seen.

The rules below were proposals when written. They are stated so that
`scripts/analyze_protocol.py` can check them without a judgement call; the
"Hypothesis checks" table of its report is the evidence for each one.

## What had already been seen when this was written

A rule written after looking at the answer is not a test. For the record:

* Protocol v1, group A (deterministic panel) and run `D-simbench_lv_rural1-tau0`
  had been run on the author's machine.
* While the analysis script was developed, a reduced battery was run to produce
  real payloads: three networks of group A, one stochastic run and ten weeks
  (2016-05-02 + 70 days) of the SimBench rural and semi-urban grids under the
  three duration criteria. Its numbers were visible to whoever wrote this file.
* At the freeze date (2026-12-05) the results of protocols v2 and v3 had been
  seen. Protocol v4 (the README cases) was written after v2 and v3 and is not
  mapped to any hypothesis.

Hypotheses H1, H3 and H4 are therefore *not* blind for those two SimBench
grids over those ten weeks, and, as stated in "Freeze date", not blind for
protocols v2 and v3 as a whole. Nothing in this file is blind with respect to
them.

## Hypothesis to protocol run group

Run groups of H1 to H5 are those of `protocol/protocol-v2.json`,
`protocol-v3.json` and `protocol-v4.json`; the run names are in the Response of
each hypothesis. The run groups of H-BR1 to H-BR6 come from protocol v6, which
does not exist yet: it will be written and frozen in its own commit before its
first run, and the group letters will be named there. The kind of run that would
test each H-BR hypothesis is listed below, taken from the H-BR section.

| Hypothesis | Protocol | Run groups |
|---|---|---|
| H1 duration allowance | v2 | D (`-drp-drc` against `-tau0`) |
| H2 operating point | v2 | A (`prodist_m8_bt`) and D (`-tau0`, deterministic row) |
| H3 load-proportional allocation | v2, v3 | D (`-tau0`, stochastic and deterministic rows); J (adoption range) |
| H4 coarse data | v2, v3 | E (hourly) against D; I (resolution curve, London) |
| H5 binding constraint | v2 | A (`prodist_m8_bt` and `en50160_envelope`) |
| Sensitivity G, H, I, J | v3 | G, H, I, J as listed in the sensitivities table |
| none | v4 | K, L, M (README cases; no hypothesis) |
| H-BR1 (frozen 2026-12-06) | v6, not yet written | deterministic runs, both criteria (`prodist_m8_drp_drc` and `prodist_m8_drp_drc_380v`), per 380/220 V feeder |
| H-BR2 (frozen 2026-12-06) | v6, not yet written | QSTS runs with `prodist_m8_drp_drc` and `prodist_m8_zero_tolerance`, per feeder; needs a documented series, which is not implemented |
| H-BR3 (frozen 2026-12-06) | v6, not yet written | deterministic runs under the Module 8 framework on the right base, per feeder |
| H-BR4 (frozen 2026-12-06) | v6, not yet written | deterministic and stochastic runs at one operating point, per feeder, with the adoption-range check of group J of v3 repeated |
| H-BR5 (frozen 2026-12-06) | v6, not yet written | sweeps added to the protocol, one factor per group as in v3 (transformer limit, operating point, source voltage, power factor) |
| H-BR6 (frozen 2026-12-06) | none | no run until an unbalanced BDGD build exists; stays frozen and is reported as untested |

## Measurement resolution

Every capacity is the lower end of a bisection bracket of width
`tolerance = 0.01` (in λ). Two capacities whose difference is at or below
0.01 are a tie. No rule below counts a tie as support.

## Hypotheses

Capacities are λ = installed PV / nominal load. "Main case" means the three
SimBench grids with their own profiles over the annual window (group D).

### H1 — the duration allowance matters

*Claim.* Under PRODIST, allowing DRP ≤ 3 % and DRC ≤ 0.5 % raises the QSTS
capacity above the zero-tolerance capacity.

*Response.* g = (λ[DRP/DRC] − λ[τ = 0]) / λ[τ = 0], per network (runs
`D-<net>-drp-drc` and `D-<net>-tau0`, method `qsts`). g ≥ 0 holds by
construction and is tested in the code; the hypothesis is about its size.

*Rule.* Supported if the difference exceeds the resolution in all three main-case
networks. Reported with it: the median and the range of g. If g exceeds the
resolution in one or two networks only, the result is "depends on the network"
and the networks are named.

### H2 — the operating point of a snapshot study matters

*Claim.* The deterministic capacity at the literature point (load × 0.25, full PV
output) differs from the deterministic capacity at the point taken from the
series (maximum PV with minimum load).

*Response.* Relative difference between `A-<net>-prodist_m8_bt` and the
deterministic row of `D-<net>-tau0`, per network.

*Rule.* Supported if the difference exceeds the resolution in all three networks.
The sign is reported, not hypothesised: the two capacities do not measure the
same quantity (the series point scales PV by its output at that step, so its λ
is installed capacity), and the text must say so next to the number.

### H3 — load-proportional allocation is not conservative

*Claim.* At the same operating point, the stochastic capacity at α = 0.10
(uncoordinated adoption) is lower than the deterministic capacity
(load-proportional allocation).

*Response.* (λ[stochastic p10] − λ[deterministic]) / λ[deterministic], both rows
of `D-<net>-tau0`.

*Rule.* Supported if the stochastic capacity is lower by more than the resolution
**and** the upper end of its 95 % confidence interval is below the deterministic
capacity, in all three networks. The second condition is not in the report's
count; read it from the "Methods on the same data" table. This claim depends on
the adoption model: it is only made together with group J of protocol v3, and it
is withdrawn if the high-adoption range (0.7 to 1.0) reverses the sign.

### H4 — coarse data overstate the capacity

*Claim.* Under a duration criterion, hourly block averages give a higher capacity
than the native series.

*Response.* (λ[60-min blocks] − λ[native]) / λ[native]: `E-<net>-drp-drc-hourly`
against `D-<net>-drp-drc`; and, in protocol v3, the London curve b(w) for
w = 15, 30, 60 min against the 10-min reference.

*Rule.* Supported if the difference is positive and above the resolution in at
least two of the three SimBench grids **and** b(60) > 0 above the resolution on
the London series. A negative difference above the resolution in any network is
reported as a counter-example, with the binding constraint of both runs (a
thermally bound week can move either way under averaging).

*Use of b(15).* The main case applies a 10-minute criterion to 15-minute data.
b(15) measured on the London series is reported as the order of magnitude of
that error. It is not applied as a correction: it comes from another network
and another climate.

### H5 — the regulation changes what limits the network

*Claim.* The binding constraint changes between the PRODIST adequate band and
the EN 50160 envelope.

*Response.* Kind of binding constraint (voltage or thermal) of
`A-<net>-prodist_m8_bt` and `A-<net>-en50160_envelope`, per network, for the
networks where both runs give a capacity.

*Rule.* Reported as a count over the panel ("k of n networks"). Supported as a
general statement if k ≥ n − 1; otherwise the networks are named.

## Sensitivities (protocol v3): what would change a conclusion

These are not hypotheses. Each states what result would force a conclusion of
the main case to be qualified (written before the freeze date but after the
results of v2 and v3 were seen, see "Freeze date").

<!-- trace: parameters -->

| Group | Factor | The conclusion is qualified if |
|---|---|---|
| G | PV power factor 0.95 / 0.92 | the *ranking* of the networks by capacity changes, or the binding constraint changes kind in the main case. A change of level alone is reported as the cost of the unity-power-factor assumption. With reactive absorption, `verification.lower_side_compliant` must be true at the capacity; if it is false the capacity is not reported for that power factor |
| H | Source voltage 0.98 to 1.04 pu | the capacity changes by more than 20 % per 0.02 pu in a main-case network: then every capacity is stated together with the source voltage it assumes, in the abstract as well |
| I | Temporal resolution | see H4 |
| J | Adoption range; 200 scenarios | H3 changes sign under an adoption range; or the 200-scenario estimate falls outside the 95 % interval of the 60-scenario estimate (then 60 scenarios were not enough and group C is re-run with 200) |

## What is not claimed

* Nothing about other weather years: the SimBench profiles cover one year, and
  the within-year interval of a weekly quantile says nothing about the next year.
* Nothing about unbalanced operation in the main case: the networks are balanced.
  Group B measures the effect on one three-phase feeder, as an order of magnitude.
* No significance language for comparisons across three or seven networks. The
  report prints the smallest p-value the sample size can attain next to every
  Wilcoxon p-value for that reason.

## Deviation log

Every change that touches what the frozen protocols or the rules above rest on,
in date order. Entries before 2026-12-05 are reconstructed from the git history
and the phase notes `docs/CHANGES_phase8.md` and `docs/CHANGES_phase8.1-rigor.md` (the "rigor note" below); none is invented. "Effect" names the frozen files
(`protocol/protocol-v1.json` to `protocol-v4.json`, this file's rules). New rows
go at the end of the table; an old row is never edited.

| Id | Date | What changed | Why | Effect on frozen protocol files |
|---|---|---|---|---|
| DEV-01 | 2026-11-11 | Protocol v2 derived from v1: identical runs, but the duration-QSTS runs use the batched torch solver (commit 536719e; `docs/CHANGES_phase8.md`) | the annual duration runs are too slow on pandapower (the phase note reports over an hour for one annual reference) | new file `protocol-v2.json`, which records the SHA-256 of v1; v1 untouched |
| DEV-02 | 2026-11-11 | `kerber_vorstadt` is built with a fixed seed (commit cc1b92f; `docs/CHANGES_phase8.md`) | the factory drew the service-cable types from the global random state, so two builds were different networks | no protocol file edited. The stochastic run C on this network was computed on a draw that cannot be reproduced; its re-run is listed as not done in the rigor note, and this log does not claim it was done |
| DEV-03 | 2026-11-15 | Protocol v3 added as a sensitivity addendum of v2 (commit 1066303), with the options it needs (`--pv-power-factor`, `--source-vm-pu`; commits 648c8d4, 1b9604b), defaulting to the previous behaviour (the rigor note) | repeating the base runs under a new id would produce two sets of "the same" numbers | new file `protocol-v3.json` that points at v2; v1 and v2 untouched |
| DEV-04 | 2026-11-15 | This file committed as a draft (commit f0dd9ac) while its own rule, to be frozen before v2 and v3 run on a clean tree, was not met | the reduced battery and the first v2 and v3 runs came first (see "What had already been seen") | none edited; the consequence is the post hoc status stated under "Freeze date" |
| DEV-05 | 2026-12-04 | Result rows record the network's default source voltage and the compute device, also in failed rows (commits 41b7095, 2410000; `CHANGELOG.md`) | every baseline row must state the operating condition and device it ran under (traceability, checklist A2) | none edited; the result schema gained fields |
| DEV-06 | 2026-12-04 | Protocol v4 added (commit a8b1731; `CHANGELOG.md`, `docs/EXPERIMENT_PROTOCOL.md`) | four README cases had no run in v2 or v3 and could not be traced | new file `protocol-v4.json` that records the SHA-256 of v2; v1 to v3 untouched |
| DEV-07 | 2026-12-05 | The README stochastic p10 row was replaced by the stored v4 run `L-cigre_lv-prodist-n40` (commits 630771c, 64aac97; `CHANGELOG.md`) | the earlier values came from a review note, not from a stored run; the cause of the difference is recorded there as probable, not stored | none; historical notes are not edited |
| DEV-08 | 2026-12-05 | The PRODIST Module 8 criteria are cleared for use (`to_verify` false) with the evidence read in REN 956/2021, Module 8 v13; v14 (the 2025 amending resolution) was not read (commits 8b7e9dd, 4c208dd, fc20c8c; `CHANGELOG.md`) | checklist A3: a criterion in a headline result needs a source; the EN 50160 criteria stay `to_verify` | no `protocol-v*.json` edited. Criterion files and definitions gained reference text and the cleared flag; no band edge or allowance of an existing criterion was edited in those commits |
| DEV-09 | 2026-12-05 | A 380 V line-line criterion file added and the BDGD default base set to line-line (commits 13394f9, eac2f67) | bands per nominal voltage for Brazilian feeders (checklist A9) | none; no frozen protocol uses the 127 V or 380 V criterion files |
| DEV-10 | 2026-12-05 | Departure kept as it is: the adequate-band lower edge of `prodist_m8_bt` is a rounding of the regulation's ratio of 202 V to 220 V, so it is slightly stricter on the lower side (commit 13c2a7d; first noted in the rigor note) | changing it changes published numbers; the phase note calls that a decision, not a fix | none; recorded so a later change is a new row, not a silent edit |
| DEV-11 | 2026-12-05 | EN 50160 rows moved from the headline tables to a provisional section of the README and `docs/VALIDATION.md` (commits 104615a, 1ed84b2) | the EN 50160 criteria are still `to_verify` (secondary source, standard not read) | none; numbers and trace tags unchanged. H5 reads the EN 50160 envelope, so its result is provisional until that flag is cleared |
| DEV-12 | 2026-12-05 | Freeze of this file; the next commit fills the freeze commit sha in the table under "Freeze date" | a commit cannot contain its own sha | none; no rule is changed by filling the sha |
| DEV-13 | 2026-12-05 | Clarification of DEV-08 and H-BR1, added as a new row because a frozen row is never edited. For `prodist_m8_drp_drc_380v` (and the 127 V file) which table column is line-line and which is phase-neutral is inferred from the nominal designation; the Module 8 tables do not label the columns (see the `verification` text of `protocol/criteria/prodist_m8_380v.json`). The cleared flag (DEV-08) covers the numeric bands read in Annex 8.A, not that column assignment. H-BR1 depends on the inference. DEV-08 was briefly edited in e20ca78 and restored to its text at a684eb9 by the commit that adds this row | checklist A1 and A3: a cleared flag must not be read as more than the evidence | none; no flag, criterion file or protocol changed, and the H-BR1 caveat is kept |
| DEV-14 | 2026-12-05 | Protocol v5 (groups N, O, P: transformer limit, operating point, source voltage at the upper band edge) was frozen at commit f700c2c, whose file `protocol/protocol-v5.json` has SHA-256 `bf1a29fe19f7d8c222e1abbef68ec9b8e52131eccd45c9f1964bacf5010e61c9`. The subject line of that commit carries the placeholder `<paste the hash printed above>` instead of the hash, and a commit message is not edited here. It was frozen before any hypothesis or qualification rule for N, O and P, and before any ranking-stability threshold, had been written in this file, although the freeze checklist of the protocol asks for the rules first. The rules in the section "POST HOC: Sweep qualification rules for groups N, O, P" were therefore written after the results of v5 had been seen, and the v5 runs on all seven networks, together with groups G and H of v3, are not a confirmatory test of any rule | checklist A1 and A5: the order of freeze, rules and results must be stated as it happened, and a rule written after the answer is not a test | none; no `protocol-v*.json` and no earlier row or rule of this file edited. The new section is appended above the H-BR draft and sets no numeric threshold |
| DEV-15 | 2026-12-05 | Clarification of the comparison stated in the post hoc section of DEV-14, added as a new row because that section is not edited after its commit. The ranking comparison is made per method: each level is compared with the baseline that its run names in `protocol/protocol-v3.json` or `protocol/protocol-v5.json`, and only runs of the same method are ranked together (this is how `scripts/analyze_protocol.py` forms a level). For groups N, O, P and for the deterministic runs of G and H the baseline is the v2 group A deterministic run. The annual (qsts) runs that v3 adds for three SimBench networks at some levels of G and H name the v2 group D annual run as baseline and form a separate series of three networks; they are not ranked together with the deterministic runs of the other networks | checklist A5 and A6: a ranking of seven networks must not mix capacities of different methods, and a series of three networks carries the small-n caveat | none; no rule, protocol file or earlier row edited, no threshold set. The values are in `docs/SENSITIVITY_RESULTS.md`, sub-section "Methods mix in groups G and H" |
| DEV-16 | 2026-12-06 | The owner set the ranking-stability threshold, the `rank_tau_threshold` line at the end of this file (the value is the one written on that line), in commit 696ca0a. The value was chosen post hoc, after the tau-b values of groups N, O, P, G and H had been seen. It supersedes the paragraph "No numeric threshold is set" in the post hoc section of DEV-14, which is frozen text and is not edited here and which therefore still reads as it did on the date of DEV-14. The threshold is a decision and not a result; it is not a confirmatory test of any rule, and the stable or unstable reading it gives to a level is exploratory | checklist A5: a threshold chosen after the values had been seen must be logged as post hoc, and the file must not appear to have a threshold that predates the results | none; no `protocol-v*.json`, no earlier row and no earlier paragraph of this file edited. The threshold line was added by 696ca0a, not by this row |
| DEV-17 | 2026-12-06 | Wording of the ranking-stability results in `docs/SENSITIVITY_RESULTS.md`, added as a new row because the rows above are not edited. Each level is reported with a verdict that reads "meets" or "does not meet" the post hoc threshold of DEV-16 (the value written on the `rank_tau_threshold` line). The wording is exploratory and was chosen after the tau-b values had been seen. It does not call any level stable or unstable. A level with fewer than the minimum number of ranked networks (two) is reported as undefined | checklist A5: a verdict worded after the values had been seen must be logged as post hoc, and a threshold must not be read as a statement that a ranking is stable | none; no `protocol-v*.json`, no earlier row and no earlier paragraph of this file edited, and the threshold line is unchanged |
| DEV-18 | 2026-12-06 | The H-BR hypotheses (H-BR1 to H-BR6) were frozen at commit 2994650 (`docs(A1): freeze the H-BR hypotheses before any protocol v6 run`), before any protocol v6 file or any Brazilian result exists in the repository. The wording, metrics and thresholds are those of the earlier draft; the commit changes the status, the header and the hypothesis-to-run-group table, and adds the rule that any later change to H-BR is a new dated row. A1 for protocols v2 and v3 remains a documented post hoc limitation (DEV-04); the post hoc rules of DEV-14 to DEV-17 are unchanged. H-BR2 and H-BR6 stay frozen although they cannot be tested yet, and are reported as untested, not dropped | checklist A1: a hypothesis can be confirmatory only if it is fixed in the git history before the runs that test it | none; no `protocol-v*.json`, no `provenance/` file and no earlier row or rule edited, and no protocol v6 file or result created |
| DEV-19 | 2026-12-06 | Wording of the ranking-stability reading in `docs/SENSITIVITY_RESULTS.md`, added as a new row because the rows above are not edited. Section 6 of that file now states, per sweep and per level, whether the ranking is stable under the threshold of DEV-16 (the value on the `rank_tau_threshold` line). The statement is an exploratory post hoc reading. "Stable" is the analyzer's word for the rule worded "meets" in DEV-17, and "not stable" is its word for "does not meet"; the comparison is the same, only the word changes. The threshold is post hoc (DEV-16), the sweeps were run before the rule (DEV-14), and the small series (n = 3 and n = 6) limit what a verdict means, as the file already says. Nothing here is a confirmatory test | checklist A5: the report must say whether the ranking is stable, and a reading made after the values had been seen must be logged as post hoc | none; wording only, no number and no threshold changed, no `protocol-v*.json`, no `provenance/` file and no earlier row or rule edited |
| DEV-20 | 2026-12-06 | Clarification of how H-BR1 is executed, added as a new row because the frozen H-BR text (DEV-18, freeze at 2994650) is not edited; no protocol v6 file and no Brazilian result exists yet. (1) The frozen text names the criteria `prodist_m8_drp_drc` and `prodist_m8_drp_drc_380v`. Those are duration criteria, and a duration criterion enters QSTS runs only. The study CLI option `--nominal-pair` (commit 4fe69ee, branch `cycle/hbr1-nominal-pair`, group Q of the v6 skeleton) instead runs the deterministic capacity under two readings of the PRODIST Module 8 low-voltage band: the line-line base of the 380/220 V pair, and the legacy band that is used by default for the phase-neutral reading. (2) The lower edge of the legacy band is the rounded value in `limits.py`, not the value computed from 202 V over 220 V. The difference between the two lower edges is small, and the upper edges of the two readings coincide. (3) Consequence stated in advance: where the upper edge binds, the two readings give the same capacity, so H-BR1 may be reported as "no difference" for some or all feeders. That outcome is a result and not a failure of the run. (4) The statement, the metric and the decision rule of H-BR1 in the frozen section are unchanged; only the execution is described | checklist A1: a change in how a frozen hypothesis is run must be written down before the runs, and the frozen text must not be edited to match it | none; no `protocol-v*.json`, no `provenance/` file, no earlier row and no frozen H-BR text edited, and no protocol v6 file or result created |
| DEV-21 | 2026-12-15 | The A8b selection rule of `docs/BDGD.md` is adopted as run: `scripts/bdgd_shortlist.py --sources <owner sources file> --mv-kv 13.8 --feeders 4 --min-per-class 2 --diversity-by distributor` on the V11 releases (position date 2025-12-31) of Energisa MS, Mux Energia, Neoenergia Elektro and Sulgipe, with the default admission thresholds: 193 candidates evaluated, 118 admitted, four selected, GUA04263 and RIC08441 (Elektro, 0.22 kV) and 1_156 and 1_43 (Mux Energia, 0.38 kV); both voltage classes meet the minimum of 2. The two 0.38 kV feeders come from one distributor, so H-BR1 compares two feeders of one distributor and is reported as such | checklist A8b and A1: the rule is committed before any protocol v6 run and before any Brazilian result is read | none; no `protocol-v*.json` other than the partial `protocol-v6.json` (not frozen), no `provenance/` file and no frozen H-BR text edited |
| DEV-22 | 2026-12-16 | Execution decisions of protocol v6, written before the freeze and before any v6 run or OpenDSS cross-check result is read: --bdgd-load-factor 0.45 and --bdgd-vk-percent 4.5 are required by the protocol schema but unused, because all consumers of the four feeders have a typical curve and all four transformers take R and XHL from the equipment layer (the impedance of the equipment layer looked like catalogue defaults in the quality report); --load-scale 0.25; primary voltage 13.8 kV for the four feeders; typical-curve QSTS series for group R (not measured load) from CRVCRG of day type DU, with one INMET PV series per feeder from the nearest of the five nearest stations whose yearly file passes the loader quality checks without errors and has at least 90 percent of the best count of daylight hours among them (GUA04263: A771, RIC08441: A739, 1_156: A844, 1_43: A844), 28 days from 2025-01-06; the load column of the series file comes from the bundled SimBench profile only because the data tool requires one and is replaced by the CRVCRG curves in gridsense-bdgd series, which keeps only the PV column and the calendar; band reading: pair_for_estimators is false: the deterministic runs read the voltage band of the feeder's nominal pair, while the stochastic runs of group T and the QSTS runs of group R read the framework band 0.92-1.05 pu, so the two arms of H-BR4 differ in the lower band edge as well as in the method (stated as a limitation); duration criterion: the QSTS runs carry no nominal pair and use the duration criterion file named by their own template; H-BR6 is not tested; the OpenDSS cross-check of the four feeders (scripts/validate_bdgd_against_opendss.py) uses the tolerance 1e-3 pu on max_abs_dv_pu proposed in docs/VALIDATION.md | checklist A1, A4b and A8c: the open points 7 to 11 of docs/PROTOCOL_V6_PLAN.md, the owner parameters and the tolerance are decided and recorded before the runs | none; protocol-v6.json is frozen in a later commit and no frozen H-BR text, earlier row or provenance/ file is edited |
| DEV-23 | 2026-12-16 | Protocol v6 frozen in commit 5b9ff77; SHA-256 of protocol/protocol-v6.json is 0c2dec8412ba76aea9d1019cf5adb51caf6a27abba50af6a24a0a54d68565398. Group mapping: Q is H-BR1, R is H-BR2, S is H-BR3, T is H-BR4, U to X are H-BR5; H-BR6 is untested | checklist A1 and A8c: the hash of the frozen protocol is recorded before the first run, and a commit cannot contain its own sha | none; the frozen H-BR text, earlier rows and provenance/ are not edited |
| DEV-24 | 2026-12-16 | H-BR2 is evaluated on protocol v6. When H-BR was frozen (DEV-18) no per-consumer series existed and H-BR2 was reported as untested. Group R of the frozen protocol v6 now runs the QSTS arms under prodist_m8_drp_drc and prodist_m8_zero_tolerance (runs R-{feeder}-drp-drc and R-{feeder}-tau0) on the typical-curve series recorded in DEV-22, so the analyzer's fixed untested decision for H-BR2 is replaced by the metric and the decision rule of the frozen text, with no change to either. This is written before any H-BR2 result was read. The series are typical curves and not measurements, which limits what a decision means. H-BR6 stays untested | checklist A1: a change in how a frozen hypothesis is evaluated must be written down before its result is read, and the frozen text must not be edited to match it | none; no frozen H-BR text, earlier row, protocol file or provenance/ file is edited |

## POST HOC: Sweep qualification rules for groups N, O, P

**Status: POST HOC. Written after the results of protocol v5 (and of groups G and H of v3) had been seen
(DEV-14). These rules are not confirmatory and are not frozen predictions. They state what each sweep
tests and how the result is compared, so that `scripts/analyze_protocol.py` and
`docs/SENSITIVITY_RESULTS.md` use one definition.**

Protocol v5 was frozen at commit f700c2c (file SHA-256
`bf1a29fe19f7d8c222e1abbef68ec9b8e52131eccd45c9f1964bacf5010e61c9`) before this section existed. The subject
line of that commit holds a placeholder instead of the hash; the value above is the hash of the committed
file, and is the one the result rows record.

**Comparison made for every sweep.** At each level of a sweep, the networks are ordered by deterministic
`lambda_max` under `prodist_m8_bt` (largest first). That order is compared with the base ranking, which is
the same order for the v2 group A runs (deterministic, `prodist_m8_bt`, load scale 0.25, transformer limit
100 %, unity power factor, each network at its own default source voltage). The statistic is Kendall tau-b
(range -1 to 1; 1 means the same order). The set of networks at a level is the networks with a feasible
baseline at that level (a `baseline_infeasible` row drops out, and the base ranking is then restricted to the
same networks). Because the tests are deterministic rows, no interval is attached.

<!-- trace: parameters -->

| Group | Protocol | Factor and levels | What the sweep tests |
|---|---|---|---|
| N | v5 | Transformer loading limit 120, 140, 160, 180 % of the rating (base 100 %) | Whether the ranking of the networks, and the kind of binding constraint, depend on the 100 % transformer limit; which networks are transformer-bound |
| O | v5 | Load scale 0.10 to 0.50 in steps of 0.05, 0.25 excluded because it is the v2 base | Whether the ranking depends on the minimum-load operating point of the snapshot study (see H2) |
| P | v5 | Source voltage 1.05 pu on every network | Closes the source-voltage range 1.00 to 1.05 pu with group H of v3, which stops at 1.04 pu |
| G | v3 | PV power factor 0.92 and 0.95 | Read with the same comparison; its qualification rule above (ranking changes) is unchanged |
| H | v3 | Source voltage 0.98, 1.00, 1.02, 1.04 pu | Read with the same comparison; its rule above (capacity change per 0.02 pu) is unchanged |

**No numeric threshold is set.** The tau-b value above which a ranking would be called stable is the
owner's decision and has not been taken. No threshold line is written in this file, so the analyzer prints
"stability rule not frozen" and gives no stable/unstable verdict until the owner sets one (a line in this
file, or the `--rank-tau-threshold` option of the analyzer). Any threshold set after today's results is post
hoc as well and must be recorded as a new row of the deviation log.

Until then a level is reported with its tau-b, its number of networks and the networks that change rank. A
level with tau-b equal to 1 is reported as "ranking unchanged"; any other value is reported as a change of
ranking, which is what the existing rule of group G above (qualify when the ranking changes) already reads.

## H-BR, the Brazilian BDGD case (frozen 2026-12-06)

**Status: FROZEN on 2026-12-06, before any run of a protocol v6. This section
pre-registers H-BR only.**
The statements, metrics and thresholds of H-BR1 to H-BR6 below are the text of
the draft of this section, unchanged by the freeze. The commit that froze them
is recorded in the deviation log (DEV-18), because a commit cannot contain its
own sha. This freeze does not touch anything else: the post hoc status of the
v2 and v3 results (DEV-04) and the post hoc rules written after the v5 results
(DEV-14 to DEV-17) are unchanged, and A1 for v2 and v3 remains a documented post
hoc limitation. No protocol v6 file and no Brazilian result exists at this
freeze, and none is quoted here. The statements are written so that each can be
wrong.

*Rule from this freeze.* Any change to H-BR after the commit that froze it (a
statement, a metric, a threshold, the feeder selection rule, an added or removed
hypothesis) is a new dated row of the deviation log. The text of this section is
never edited after the freeze commit. Protocol v6 will be written and frozen in
its own commit, before its first run.

*An untestable hypothesis stays frozen.* H-BR2 needs a per-consumer series that
is not implemented, and H-BR6 is not testable with the current loader (both
limits are stated below and are not changed). Where the text below says such a
statement is "dropped" or the section "withdrawn", read it as: the statement is
not replaced by a weaker claim and is not counted as support, but it is not
removed from this file either. It is reported as untested, with the reason, in
the results and in any text that cites this section.

*Protocol.* The runs belong to a new protocol file, not yet written, built the
way v3 and v4 are (it records the SHA-256 of its base). It cannot be an edit of
v1 to v4. The feeders are the ones chosen by the deterministic selection rule of
checklist item A8b; the rule is fixed before the first run and a feeder is not
added or dropped after seeing a capacity. A feeder whose quality report shows a
condition that makes the network unreliable (an island, a null node or a
flagged transformer impedance) is excluded by that rule, and the exclusion is
reported with the feeder name.

*Limits that hold for all of H-BR.* The loader builds a balanced equivalent of
the feeder (`docs/BDGD.md`), so nothing here says anything about unbalance. BDGD
has no measured load series, and turning the typical curves into a per-consumer
series is not implemented. Statements that need a time series (H-BR2) cannot be
tested until such a series exists and its construction is documented; if it does
not, they are dropped, not replaced by a weaker claim. Capacities are lower ends
of a bracket of the same width as in "Measurement resolution", and a difference
at or below that width is a tie and counts as no support. Three feeders give a
count, not a significance level.

| Id | Statement (falsifiable) | Metric | Threshold | Protocol run group (planned) |
|---|---|---|---|---|
| H-BR1 | On a 380/220 V feeder, reading the Module 8 band on the 220 V phase-neutral base instead of the 380 V line-line base changes the deterministic capacity | difference of the capacity under `prodist_m8_drp_drc` and `prodist_m8_drp_drc_380v`, per feeder | supported if the difference exceeds the resolution in every 380/220 V feeder; reported with its sign | deterministic runs, both criteria, per feeder (group to be named in the Brazilian protocol). Depends on an inference that is not confirmed: the assignment of the Table 5 columns to line-line and phase-neutral is inferred from the nominal designation, the tables do not label them (DEV-08). If the assignment were reversed, the 380 V criterion would not be the line-line reading and H-BR1 would not test what it states |
| H-BR2 | Allowing DRP and DRC within the Module 8 limits raises the QSTS capacity above the zero-tolerance capacity on Brazilian feeders, as H1 states for the SimBench grids | g as defined in H1, per feeder, on the documented series | supported if g exceeds the resolution in every feeder; if in some feeders only, those are named | QSTS runs with `prodist_m8_drp_drc` and `prodist_m8_zero_tolerance`, per feeder |
| H-BR3 | The binding constraint depends on the transformer rating: the feeder with the smallest transformer is thermally bound and the feeder with the largest is voltage bound | kind of binding constraint of the deterministic run, against transformer rating, per feeder | supported only if both ends of the ordering hold; any other pattern is reported as not supported, with the rating and constraint of every feeder | deterministic runs under the Module 8 framework on the right base, per feeder |
| H-BR4 | Load-proportional allocation is not conservative on Brazilian feeders either: the stochastic capacity at alpha equal to the H3 value is below the deterministic one at the same operating point | as H3: relative difference of both rows, and the upper end of the 95 % interval of the stochastic one | supported if the stochastic capacity is lower by more than the resolution and the upper end of its interval is below the deterministic capacity, in every feeder | deterministic and stochastic runs at one operating point, per feeder, with the adoption-range check of group J of v3 repeated |
| H-BR5 | The ranking of the Brazilian feeders by capacity is stable under the sensitivities of checklist A5 | rank of each feeder under the transformer-limit, operating-point, source-voltage and power-factor sweeps | the conclusion is qualified if the ranking changes in any sweep; a change of level alone is reported as the cost of the assumption | sweeps added to the Brazilian protocol, one factor per group as in v3 |
| H-BR6 | Single-phase and two-phase connections change the capacity relative to the balanced equivalent | capacity of an unbalanced build against the balanced equivalent | not testable with the current loader; kept so that it is not added after seeing a result | none until an unbalanced BDGD build exists |

*What would count against the whole section.* If the quality reports force the
exclusion of so many feeders that fewer than three remain, no H-BR statement is
tested and the section is withdrawn, not rewritten around the feeders that are
left. The same holds if the series needed by H-BR2 cannot be built from the
documented typical curves.

*What is not claimed.* Nothing about distribution networks outside the selected
feeders, nothing about measured field behaviour (BDGD holds registers and
typical curves, not measurements), and no validation of the capacities against
field data.

rank_tau_threshold: 0.8
