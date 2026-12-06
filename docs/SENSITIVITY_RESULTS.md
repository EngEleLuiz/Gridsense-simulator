# Sensitivity of the network ranking (checklist A5)

**Status: indicative, post hoc, n = 7 networks (CAVEAT n = 7, below 30). The verdicts are exploratory:**
next to each tau-b the tables carry a verdict, "meets" or "does not meet" the post hoc threshold, which the
owner set after the tau-b values below had been seen (`docs/HYPOTHESES.md`, deviation-log rows DEV-16 and
DEV-17; the qualification rules of groups N, O, P are post hoc as well, DEV-14). The verdicts are the
`ranking_stability.levels[].verdict` of the committed analyzer reports `provenance/analysis/a5-v3-analysis.json`
and `provenance/analysis/a5-v5-analysis.json` (commit 13b5e86), read with the threshold 0.8 (section 6).
Section 6 states, per sweep and per level, whether the ranking is "stable" or "not stable" under that threshold
(DEV-19); the reading is exploratory and post hoc, and nothing in this file is a confirmatory test. The file
also records what the committed result rows say about the ranking and what they do not say.

## 1. What was computed

Question: does the ordering of the seven panel networks by hosting capacity survive the assumptions that
dominate the capacity (transformer limit, operating point, source voltage, PV power factor)?

* Inputs: the deterministic `lambda_max` rows under `prodist_m8_bt` of protocol-v2 group A (the base),
  protocol-v3 groups G and H, and protocol-v5 groups N, O and P. Every v5 row records commit f700c2c,
  `git_dirty` false, device `cpu` and protocol SHA-256
  `bf1a29fe19f7d8c222e1abbef68ec9b8e52131eccd45c9f1964bacf5010e61c9` (`provenance/results-summary.csv`,
  91 v5 rows: N 28, O 56 of which 2 `baseline_infeasible`, P 7). The v3 rows record commit f4f05b5.
* Ranking: networks ordered by `lambda_max`, largest first. Ranks and Kendall tau-b against the base ranking
  are **derived by us** from those rows (tau-b of the two orders, n networks per level, networks with an
  infeasible baseline at that level left out of both orders). They are not result rows and carry no trace
  tag; the `lambda_max` values they come from are tagged in section 3.
* Like for like: every level is compared with the baseline that the protocol names for that run
  (`baseline` field of `protocol/protocol-v3.json`), and only runs of the same method are ranked together.
  This is what `scripts/analyze_protocol.py` does (its level key contains the method of the baseline).
  For N, O, P and for the deterministic series of G and H, the baseline is the v2 group A deterministic
  `prodist_m8_bt` run. For the annual (`qsts`) runs that protocol v3 adds for the three SimBench networks at
  some levels of G and H, the named baseline is the v2 group D annual run (`-drp-drc`), a different method and
  criterion; those runs form their own series of 3 networks (section 2.1) and are never ranked together with
  the deterministic rows of the other networks.
* The base ranking is the v2 group A order at each network's default source voltage. In group H the base is
  therefore not the 1.00 pu row: a network whose default source voltage is not 1.00 pu (`lv_schutterwald`
  0.965 pu, the three SimBench grids 1.025 pu, per the v5 rows) changes capacity between the base and the
  H row at 1.00 pu, and that is part of the 1.00 pu line below.
* The comparison rule is post hoc (DEV-14), and so is the threshold 0.8 (DEV-16), chosen after these tau-b
  values had been seen. The verdict column of section 2 compares each tau-b with that threshold (DEV-17) and
  is exploratory: it is the reading that section 6 words "stable" or "not stable" (DEV-19). This file reports
  tau-b, the verdict wording and which networks change rank.

## 2. Result: tau-b of the ranking against the base ranking, by level

The table holds levels and derived values (rank changes and tau-b computed by us, not result rows), hence the
marker below. Rank changes read "rank in base to rank at the level".

Legend of the verdict column (exploratory, post hoc): "meets" means the tau-b of the row is at or above the
post hoc threshold (0.8, DEV-16, DEV-17), "does not meet" means it is below, and "undefined (n = 1)" means a
ranking of fewer than two networks has no tau-b. The threshold was chosen after the tau-b values had been
seen, and so was the wording; neither is a test of any rule. "Meets" is the analyzer's `stable` and "does not
meet" is its `not stable`; section 6 uses those two words per sweep and level as an exploratory reading
(DEV-19), not as a confirmatory conclusion. The verdicts
are the owner's reading of the analyzer run on the machine that holds `data/protocol-v3` and
`data/protocol-v5` (section 6); each verdict in a table row agrees with the tau-b printed in the same row.

<!-- trace: parameters -->

| Sweep | Group | Protocol | Level | n networks | tau-b | Networks that change rank | Exploratory verdict |
|---|---|---|---|---|---|---|---|
| Transformer limit | N | protocol-v5 | 120 % | 7 | 0.81 | lv_schutterwald 6 to 4; simbench_lv_semiurb4 4 to 5; kerber_landnetz 5 to 6 | meets |
| Transformer limit | N | protocol-v5 | 140 % | 7 | 0.71 | lv_schutterwald 6 to 3; simbench_lv_urban6 3 to 4; simbench_lv_semiurb4 4 to 5; kerber_landnetz 5 to 6 | does not meet |
| Transformer limit | N | protocol-v5 | 160 % | 7 | 0.71 | lv_schutterwald 6 to 3; simbench_lv_urban6 3 to 4; simbench_lv_semiurb4 4 to 5; kerber_landnetz 5 to 6 | does not meet |
| Transformer limit | N | protocol-v5 | 180 % | 7 | 0.71 | lv_schutterwald 6 to 3; simbench_lv_urban6 3 to 4; simbench_lv_semiurb4 4 to 5; kerber_landnetz 5 to 6 | does not meet |
| Operating point (load scale) | O | protocol-v5 | x0.10 | 7 | 1.00 | none | meets |
| Operating point (load scale) | O | protocol-v5 | x0.15 | 7 | 1.00 | none | meets |
| Operating point (load scale) | O | protocol-v5 | x0.20 | 7 | 1.00 | none | meets |
| Operating point (load scale) | O | protocol-v5 | x0.30 | 7 | 1.00 | none | meets |
| Operating point (load scale) | O | protocol-v5 | x0.35 | 7 | 1.00 | none | meets |
| Operating point (load scale) | O | protocol-v5 | x0.40 | 7 | 1.00 | none | meets |
| Operating point (load scale) | O | protocol-v5 | x0.45 | 6 | 1.00 | none | meets |
| Operating point (load scale) | O | protocol-v5 | x0.50 | 6 | 1.00 | none | meets |
| PV power factor | G | protocol-v3, deterministic | 0.92 | 7 | 0.71 | simbench_lv_semiurb4 4 to 3; kerber_landnetz 5 to 4; simbench_lv_urban6 3 to 5; cigre_lv 7 to 6; lv_schutterwald 6 to 7 | does not meet |
| PV power factor | G | protocol-v3, deterministic | 0.95 | 7 | 0.71 | simbench_lv_semiurb4 4 to 3; kerber_landnetz 5 to 4; simbench_lv_urban6 3 to 5; cigre_lv 7 to 6; lv_schutterwald 6 to 7 | does not meet |
| Source voltage | H | protocol-v3, deterministic | 0.98 pu | 7 | 0.71 | simbench_lv_semiurb4 4 to 3; kerber_landnetz 5 to 4; simbench_lv_urban6 3 to 5; cigre_lv 7 to 6; lv_schutterwald 6 to 7 | does not meet |
| Source voltage | H | protocol-v3, deterministic | 1.00 pu | 7 | 0.81 | simbench_lv_semiurb4 4 to 3; simbench_lv_urban6 3 to 4; lv_schutterwald 6 to 5; kerber_landnetz 5 to 6 | meets |
| Source voltage | H | protocol-v3, deterministic | 1.02 pu | 7 | 0.81 | simbench_lv_rural1 2 to 1; kerber_vorstadt 1 to 2; lv_schutterwald 6 to 5; kerber_landnetz 5 to 6 | meets |
| Source voltage | H | protocol-v3, deterministic | 1.04 pu | 7 | 0.14 | lv_schutterwald 6 to 1; kerber_vorstadt 1 to 5; cigre_lv 7 to 6; kerber_landnetz 5 to 7 | does not meet |
| Source voltage | P | protocol-v5 | 1.05 pu | 7 | -0.24 | lv_schutterwald 6 to 1; simbench_lv_urban6 3 to 2; simbench_lv_semiurb4 4 to 3; simbench_lv_rural1 2 to 4; cigre_lv 7 to 5; kerber_landnetz 5 to 6; kerber_vorstadt 1 to 7 | does not meet |

Small-n caveat for the verdicts: with seven networks there are 21 pairs and, without ties, tau-b falls by
2 / 21 for each swapped pair. Two swapped pairs still meet the threshold, by a small margin, and three
swapped pairs do not. With n = 3 there are three pairs and any swap does not meet it. With n = 1 the verdict
is undefined. The verdicts for group O at x0.45 and x0.50 are on six networks (`lv_schutterwald` is missing
there), not seven.

Reading of the tau-b values (the verdicts are in the last column of the tables). The words "ranking unchanged"
and "change of ranking" below describe tau-b values (tau-b equal to 1, or not); they are not verdicts.

* **Operating point (O): ranking unchanged** at every level from 0.10 to 0.50 (tau-b 1.00). At 0.45 and
  0.50 the comparison has n = 6 because `lv_schutterwald` is `baseline_infeasible` there (its baseline
  already violates the lower voltage limit, undervoltage at bus_1354); the six remaining networks keep the
  base order.
* **Transformer limit (N): ranking changes.** tau-b 0.81 at 120 % and 0.71 at 140, 160 and 180 %. Only
  `kerber_vorstadt` and `lv_schutterwald` are transformer-bound at 100 %. The other five networks are
  overvoltage-bound and their `lambda_max` is identical from 100 to 180 %. `kerber_vorstadt` is still
  transformer-bound at 120 % and overvoltage-bound from 140 % (its capacity does not change between 140 and
  180 %). `lv_schutterwald` stays transformer-bound at every level and its capacity rises with the limit,
  from rank 6 in the base to rank 4 at 120 % and rank 3 from 140 %. The other rank changes in the table
  (`simbench_lv_urban6`, `simbench_lv_semiurb4`, `kerber_landnetz`) are the one-place shifts that
  follow from `lv_schutterwald` passing them. The transformer limit matters for 2 of 7 networks.
* **Power factor (G, deterministic series): ranking changes.** tau-b 0.71 at 0.92 and at 0.95, with the same
  rank changes.
* **Source voltage (H deterministic series and P): the ranking changes most.** tau-b 0.71 at 0.98 pu, 0.81 at 1.00 and
  1.02 pu, 0.14 at 1.04 pu and -0.24 at 1.05 pu (group P). At 1.05 pu every one of the seven networks
  changes rank. `kerber_vorstadt` goes from first to last and `lv_schutterwald` from sixth to first.
  Cross-network statements about capacity hold only at a stated source voltage.

Verdicts for levels whose tau-b is not reported in this file (exploratory; the owner's reading of the
analyzer run, so they cannot be checked against this document, and these groups are not in the tables above):

* v3 group I (resolution, annual `qsts` runs): 15 min undefined (n = 1), 30 min meets, 60 min undefined
  (n = 1).
* v3 group J (adoption, stochastic): both adoption ranges meet; n_scenarios 200 meets.

### 2.1 Methods mix in groups G and H

Protocol v3 runs, for the three SimBench networks, an annual (`qsts`, `-drp-drc`) run at some levels in
addition to the deterministic run, and names the v2 group D annual run as its baseline. The method of each
level run and of its named baseline, from `protocol/protocol-v3.json` and the method column of the committed
provenance rows (every deterministic run of G and H has the v2 group A deterministic run as its baseline):

<!-- trace: parameters -->

| Group | Level | Deterministic level runs (baseline: v2 A, deterministic) | Annual level runs (baseline: v2 D `-drp-drc`, annual) |
|---|---|---|---|
| G | 0.92 | 7 networks | 3 (simbench_lv_rural1, simbench_lv_semiurb4, simbench_lv_urban6) |
| G | 0.95 | 7 networks | none |
| H | 0.98 pu | 7 networks | 3 (same three) |
| H | 1.00 pu | 7 networks | none |
| H | 1.02 pu | 7 networks | 3 (same three) |
| H | 1.04 pu | 7 networks | none |

Decision: the like-for-like comparison is each level against its own named baseline, in a series of one
method. The tau-b of section 2 for G and H are those of the deterministic series (n = 7, all runs
deterministic `prodist_m8_bt`, baseline v2 A). The annual runs give a separate series of n = 3 (verdict wording as in the legend of section 2; with n = 3
any swap does not meet the threshold):

<!-- trace: parameters -->

| Group | Level | n networks | tau-b (annual series) | Networks that change rank | Exploratory verdict |
|---|---|---|---|---|---|
| G | 0.92 | 3 | 0.33 | simbench_lv_semiurb4 3 to 2; simbench_lv_urban6 2 to 3 | does not meet |
| H | 0.98 pu | 3 | 0.33 | simbench_lv_semiurb4 3 to 2; simbench_lv_urban6 2 to 3 | does not meet |
| H | 1.02 pu | 3 | 0.33 | simbench_lv_semiurb4 3 to 2; simbench_lv_urban6 2 to 3 | does not meet |

With three networks one swap is tau-b 0.33 (1 of 3 pairs), and the swapped pair is a near-tie in the base:
the two annual baselines `D-simbench_lv_semiurb4-drp-drc` and `D-simbench_lv_urban6-drp-drc` differ by less
than the 0.01 resolution. This series is not evidence of a change of ranking; it is too small to say anything.

A third variant, not used in section 2, replaces for the three SimBench networks both the level value and
the baseline value (the deterministic pair) with the annual pair wherever one exists, and ranks the
resulting seven networks together. Both replacements are needed: replacing only the level values and keeping
the deterministic v2 A baseline gives 0.52 at each of G 0.92, H 0.98 and H 1.02. With both replaced it gives tau-b 0.81 at G 0.92 (instead of 0.71) and 0.81 at H 0.98 (instead of 0.71). At H 1.02 it also
gives 0.81, the same as section 2, and the levels without annual runs (G 0.95, H 1.00, H 1.04) are the same by
construction. It is not like for like across networks: the annual lambda of a SimBench network (drp-drc criterion, annual
time series) is ranked against the deterministic `prodist_m8_bt` lambda of the four other networks, two
different quantities. Every network is compared with its own baseline of the same method, but the order
between networks mixes methods. It is listed only so a reader who computes it this way can see why the
number differs.

<!-- trace: parameters -->

| Group | Level | Variant | n | tau-b |
|---|---|---|---|---|
| G | 0.92 | deterministic series (used) | 7 | 0.71 |
| G | 0.92 | mixed-method ranking (not used) | 7 | 0.81 |
| H | 0.98 pu | deterministic series (used) | 7 | 0.71 |
| H | 0.98 pu | mixed-method ranking (not used) | 7 | 0.81 |
| H | 1.02 pu | deterministic series (used) | 7 | 0.81 |
| H | 1.02 pu | mixed-method ranking (not used) | 7 | 0.81 |

Computed with `scipy.stats.kendalltau(variant="b")` from the committed provenance rows, by us.

## 3. Per-network values at the extreme levels

Every `lambda_max` and every binding-constraint value below is tagged to its result row (protocol-v5 rows
from `data/protocol-v5`, the base from protocol-v2 group A). The rank columns are derived by us (integers).
Binding constraint is read as printed in the row: kind, element, and the value at the first failing step.

### 3.1 Group N: transformer limit 120 % and 180 % against the 100 % base

| Network | Base 100 % (v2 A): lambda_max | Base binding constraint | N 120 %: lambda_max | N 120 % binding constraint | N 180 %: lambda_max | N 180 % binding constraint | Rank base / 120 % / 180 % |
|---|---|---|---|---|---|---|---|
| cigre_lv | 1.164 {{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=lambda_max}} | overvoltage@bus_16 (1.0504 {{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=binding_constraint}} pu) | 1.164 {{trace protocol=protocol-v5 run=N-cigre_lv-prodist-trafo120 method=deterministic field=lambda_max}} | overvoltage@bus_16 (1.0504 {{trace protocol=protocol-v5 run=N-cigre_lv-prodist-trafo120 method=deterministic field=binding_constraint}} pu) | 1.164 {{trace protocol=protocol-v5 run=N-cigre_lv-prodist-trafo180 method=deterministic field=lambda_max}} | overvoltage@bus_16 (1.0504 {{trace protocol=protocol-v5 run=N-cigre_lv-prodist-trafo180 method=deterministic field=binding_constraint}} pu) | 7 / 7 / 7 |
| kerber_landnetz | 1.297 {{trace protocol=protocol-v2 run=A-kerber_landnetz-prodist_m8_bt method=deterministic field=lambda_max}} | overvoltage@bus_14 (1.0502 {{trace protocol=protocol-v2 run=A-kerber_landnetz-prodist_m8_bt method=deterministic field=binding_constraint}} pu) | 1.297 {{trace protocol=protocol-v5 run=N-kerber_landnetz-prodist-trafo120 method=deterministic field=lambda_max}} | overvoltage@bus_14 (1.0502 {{trace protocol=protocol-v5 run=N-kerber_landnetz-prodist-trafo120 method=deterministic field=binding_constraint}} pu) | 1.297 {{trace protocol=protocol-v5 run=N-kerber_landnetz-prodist-trafo180 method=deterministic field=lambda_max}} | overvoltage@bus_14 (1.0502 {{trace protocol=protocol-v5 run=N-kerber_landnetz-prodist-trafo180 method=deterministic field=binding_constraint}} pu) | 5 / 6 / 6 |
| kerber_vorstadt | 2.453 {{trace protocol=protocol-v2 run=A-kerber_vorstadt-prodist_m8_bt method=deterministic field=lambda_max}} | trafo_loading@trafo_0 (100.3 {{trace protocol=protocol-v2 run=A-kerber_vorstadt-prodist_m8_bt method=deterministic field=binding_constraint}} %) | 2.898 {{trace protocol=protocol-v5 run=N-kerber_vorstadt-prodist-trafo120 method=deterministic field=lambda_max}} | trafo_loading@trafo_0 (120.0 {{trace protocol=protocol-v5 run=N-kerber_vorstadt-prodist-trafo120 method=deterministic field=binding_constraint}} %) | 2.906 {{trace protocol=protocol-v5 run=N-kerber_vorstadt-prodist-trafo180 method=deterministic field=lambda_max}} | overvoltage@bus_285 (1.0501 {{trace protocol=protocol-v5 run=N-kerber_vorstadt-prodist-trafo180 method=deterministic field=binding_constraint}} pu) | 1 / 1 / 1 |
| lv_schutterwald | 1.289 {{trace protocol=protocol-v2 run=A-lv_schutterwald-prodist_m8_bt method=deterministic field=lambda_max}} | trafo_loading@trafo_3 (100.7 {{trace protocol=protocol-v2 run=A-lv_schutterwald-prodist_m8_bt method=deterministic field=binding_constraint}} %) | 1.500 {{trace protocol=protocol-v5 run=N-lv_schutterwald-prodist-trafo120 method=deterministic field=lambda_max}} | trafo_loading@trafo_3 (120.5 {{trace protocol=protocol-v5 run=N-lv_schutterwald-prodist-trafo120 method=deterministic field=binding_constraint}} %) | 2.148 {{trace protocol=protocol-v5 run=N-lv_schutterwald-prodist-trafo180 method=deterministic field=lambda_max}} | trafo_loading@trafo_3 (180.3 {{trace protocol=protocol-v5 run=N-lv_schutterwald-prodist-trafo180 method=deterministic field=binding_constraint}} %) | 6 / 4 / 3 |
| simbench_lv_rural1 | 2.266 {{trace protocol=protocol-v2 run=A-simbench_lv_rural1-prodist_m8_bt method=deterministic field=lambda_max}} | overvoltage@bus_4 (1.0501 {{trace protocol=protocol-v2 run=A-simbench_lv_rural1-prodist_m8_bt method=deterministic field=binding_constraint}} pu) | 2.266 {{trace protocol=protocol-v5 run=N-simbench_lv_rural1-prodist-trafo120 method=deterministic field=lambda_max}} | overvoltage@bus_4 (1.0501 {{trace protocol=protocol-v5 run=N-simbench_lv_rural1-prodist-trafo120 method=deterministic field=binding_constraint}} pu) | 2.266 {{trace protocol=protocol-v5 run=N-simbench_lv_rural1-prodist-trafo180 method=deterministic field=lambda_max}} | overvoltage@bus_4 (1.0501 {{trace protocol=protocol-v5 run=N-simbench_lv_rural1-prodist-trafo180 method=deterministic field=binding_constraint}} pu) | 2 / 2 / 2 |
| simbench_lv_semiurb4 | 1.422 {{trace protocol=protocol-v2 run=A-simbench_lv_semiurb4-prodist_m8_bt method=deterministic field=lambda_max}} | overvoltage@bus_42 (1.0501 {{trace protocol=protocol-v2 run=A-simbench_lv_semiurb4-prodist_m8_bt method=deterministic field=binding_constraint}} pu) | 1.422 {{trace protocol=protocol-v5 run=N-simbench_lv_semiurb4-prodist-trafo120 method=deterministic field=lambda_max}} | overvoltage@bus_42 (1.0501 {{trace protocol=protocol-v5 run=N-simbench_lv_semiurb4-prodist-trafo120 method=deterministic field=binding_constraint}} pu) | 1.422 {{trace protocol=protocol-v5 run=N-simbench_lv_semiurb4-prodist-trafo180 method=deterministic field=lambda_max}} | overvoltage@bus_42 (1.0501 {{trace protocol=protocol-v5 run=N-simbench_lv_semiurb4-prodist-trafo180 method=deterministic field=binding_constraint}} pu) | 4 / 5 / 5 |
| simbench_lv_urban6 | 1.570 {{trace protocol=protocol-v2 run=A-simbench_lv_urban6-prodist_m8_bt method=deterministic field=lambda_max}} | overvoltage@bus_18 (1.0501 {{trace protocol=protocol-v2 run=A-simbench_lv_urban6-prodist_m8_bt method=deterministic field=binding_constraint}} pu) | 1.570 {{trace protocol=protocol-v5 run=N-simbench_lv_urban6-prodist-trafo120 method=deterministic field=lambda_max}} | overvoltage@bus_18 (1.0501 {{trace protocol=protocol-v5 run=N-simbench_lv_urban6-prodist-trafo120 method=deterministic field=binding_constraint}} pu) | 1.570 {{trace protocol=protocol-v5 run=N-simbench_lv_urban6-prodist-trafo180 method=deterministic field=lambda_max}} | overvoltage@bus_18 (1.0501 {{trace protocol=protocol-v5 run=N-simbench_lv_urban6-prodist-trafo180 method=deterministic field=binding_constraint}} pu) | 3 / 3 / 4 |

### 3.2 Group O: load scale 0.10 and 0.50 against the 0.25 base

At x0.50 `lv_schutterwald` has no `lambda_max`: its baseline is infeasible and the row says so.

Rank column: the first number is the base rank among all 7 networks, the second the rank at the lowest
load among 7, the third the rank at the highest load among the 6 networks that are feasible there. The
number in parentheses is the base rank among those same 6 networks (without `lv_schutterwald`), which is
what the highest-load rank is compared with; for `lv_schutterwald` the third entry is n/a.

| Network | Base (v2 A): lambda_max | Base binding constraint | x0.10 {{trace protocol=protocol-v5 run=O-cigre_lv-prodist-x0.10 method=deterministic field=params.load_scale}}: lambda_max | Lowest-load binding constraint | x0.50 {{trace protocol=protocol-v5 run=O-cigre_lv-prodist-x0.50 method=deterministic field=params.load_scale}}: lambda_max | Highest-load binding constraint | Rank: base (7) / lowest load (7) / highest load (6; base rank among the 6 in parentheses) |
|---|---|---|---|---|---|---|---|
| cigre_lv | 1.164 {{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=lambda_max}} | overvoltage@bus_16 (1.0504 {{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=binding_constraint}} pu) | 0.969 {{trace protocol=protocol-v5 run=O-cigre_lv-prodist-x0.10 method=deterministic field=lambda_max}} | overvoltage@bus_16 (1.0500 {{trace protocol=protocol-v5 run=O-cigre_lv-prodist-x0.10 method=deterministic field=binding_constraint}} pu) | 1.477 {{trace protocol=protocol-v5 run=O-cigre_lv-prodist-x0.50 method=deterministic field=lambda_max}} | overvoltage@bus_16 (1.0503 {{trace protocol=protocol-v5 run=O-cigre_lv-prodist-x0.50 method=deterministic field=binding_constraint}} pu) | 7 / 7 / 6 (base 6) |
| kerber_landnetz | 1.297 {{trace protocol=protocol-v2 run=A-kerber_landnetz-prodist_m8_bt method=deterministic field=lambda_max}} | overvoltage@bus_14 (1.0502 {{trace protocol=protocol-v2 run=A-kerber_landnetz-prodist_m8_bt method=deterministic field=binding_constraint}} pu) | 1.148 {{trace protocol=protocol-v5 run=O-kerber_landnetz-prodist-x0.10 method=deterministic field=lambda_max}} | overvoltage@bus_14 (1.0503 {{trace protocol=protocol-v5 run=O-kerber_landnetz-prodist-x0.10 method=deterministic field=binding_constraint}} pu) | 1.547 {{trace protocol=protocol-v5 run=O-kerber_landnetz-prodist-x0.50 method=deterministic field=lambda_max}} | overvoltage@bus_14 (1.0502 {{trace protocol=protocol-v5 run=O-kerber_landnetz-prodist-x0.50 method=deterministic field=binding_constraint}} pu) | 5 / 5 / 5 (base 5) |
| kerber_vorstadt | 2.453 {{trace protocol=protocol-v2 run=A-kerber_vorstadt-prodist_m8_bt method=deterministic field=lambda_max}} | trafo_loading@trafo_0 (100.3 {{trace protocol=protocol-v2 run=A-kerber_vorstadt-prodist_m8_bt method=deterministic field=binding_constraint}} %) | 2.297 {{trace protocol=protocol-v5 run=O-kerber_vorstadt-prodist-x0.10 method=deterministic field=lambda_max}} | trafo_loading@trafo_0 (100.0 {{trace protocol=protocol-v5 run=O-kerber_vorstadt-prodist-x0.10 method=deterministic field=binding_constraint}} %) | 2.703 {{trace protocol=protocol-v5 run=O-kerber_vorstadt-prodist-x0.50 method=deterministic field=lambda_max}} | trafo_loading@trafo_0 (100.3 {{trace protocol=protocol-v5 run=O-kerber_vorstadt-prodist-x0.50 method=deterministic field=binding_constraint}} %) | 1 / 1 / 1 (base 1) |
| lv_schutterwald | 1.289 {{trace protocol=protocol-v2 run=A-lv_schutterwald-prodist_m8_bt method=deterministic field=lambda_max}} | trafo_loading@trafo_3 (100.7 {{trace protocol=protocol-v2 run=A-lv_schutterwald-prodist_m8_bt method=deterministic field=binding_constraint}} %) | 1.133 {{trace protocol=protocol-v5 run=O-lv_schutterwald-prodist-x0.10 method=deterministic field=lambda_max}} | trafo_loading@trafo_3 (100.1 {{trace protocol=protocol-v5 run=O-lv_schutterwald-prodist-x0.10 method=deterministic field=binding_constraint}} %) | n/a | baseline_infeasible: undervoltage@bus_1354 (0.9172 {{trace protocol=protocol-v5 run=O-lv_schutterwald-prodist-x0.50 method=deterministic field=error}} pu) | 6 / 6 / n/a |
| simbench_lv_rural1 | 2.266 {{trace protocol=protocol-v2 run=A-simbench_lv_rural1-prodist_m8_bt method=deterministic field=lambda_max}} | overvoltage@bus_4 (1.0501 {{trace protocol=protocol-v2 run=A-simbench_lv_rural1-prodist_m8_bt method=deterministic field=binding_constraint}} pu) | 2.016 {{trace protocol=protocol-v5 run=O-simbench_lv_rural1-prodist-x0.10 method=deterministic field=lambda_max}} | overvoltage@bus_4 (1.0500 {{trace protocol=protocol-v5 run=O-simbench_lv_rural1-prodist-x0.10 method=deterministic field=binding_constraint}} pu) | 2.570 {{trace protocol=protocol-v5 run=O-simbench_lv_rural1-prodist-x0.50 method=deterministic field=lambda_max}} | trafo_loading@trafo_0 (100.3 {{trace protocol=protocol-v5 run=O-simbench_lv_rural1-prodist-x0.50 method=deterministic field=binding_constraint}} %) | 2 / 2 / 2 (base 2) |
| simbench_lv_semiurb4 | 1.422 {{trace protocol=protocol-v2 run=A-simbench_lv_semiurb4-prodist_m8_bt method=deterministic field=lambda_max}} | overvoltage@bus_42 (1.0501 {{trace protocol=protocol-v2 run=A-simbench_lv_semiurb4-prodist_m8_bt method=deterministic field=binding_constraint}} pu) | 1.172 {{trace protocol=protocol-v5 run=O-simbench_lv_semiurb4-prodist-x0.10 method=deterministic field=lambda_max}} | overvoltage@bus_42 (1.0502 {{trace protocol=protocol-v5 run=O-simbench_lv_semiurb4-prodist-x0.10 method=deterministic field=binding_constraint}} pu) | 1.852 {{trace protocol=protocol-v5 run=O-simbench_lv_semiurb4-prodist-x0.50 method=deterministic field=lambda_max}} | overvoltage@bus_42 (1.0501 {{trace protocol=protocol-v5 run=O-simbench_lv_semiurb4-prodist-x0.50 method=deterministic field=binding_constraint}} pu) | 4 / 4 / 4 (base 4) |
| simbench_lv_urban6 | 1.570 {{trace protocol=protocol-v2 run=A-simbench_lv_urban6-prodist_m8_bt method=deterministic field=lambda_max}} | overvoltage@bus_18 (1.0501 {{trace protocol=protocol-v2 run=A-simbench_lv_urban6-prodist_m8_bt method=deterministic field=binding_constraint}} pu) | 1.281 {{trace protocol=protocol-v5 run=O-simbench_lv_urban6-prodist-x0.10 method=deterministic field=lambda_max}} | overvoltage@bus_18 (1.0501 {{trace protocol=protocol-v5 run=O-simbench_lv_urban6-prodist-x0.10 method=deterministic field=binding_constraint}} pu) | 1.961 {{trace protocol=protocol-v5 run=O-simbench_lv_urban6-prodist-x0.50 method=deterministic field=lambda_max}} | trafo_loading@trafo_0 (100.2 {{trace protocol=protocol-v5 run=O-simbench_lv_urban6-prodist-x0.50 method=deterministic field=binding_constraint}} %) | 3 / 3 / 3 (base 3) |

### 3.3 Group P: source voltage 1.05 pu against the base

The column "Default source voltage in base" is the network's own default (`source_vm_pu_default` of the P
row), which the v2 row ran at.

| Network | Base (v2 A): lambda_max | Base binding constraint | Default source voltage in base | P: source voltage 1.05 {{trace protocol=protocol-v5 run=P-cigre_lv-prodist-src1.05 method=deterministic field=params.source_vm_pu}} pu: lambda_max | P binding constraint | Rank base / P |
|---|---|---|---|---|---|---|
| cigre_lv | 1.164 {{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=lambda_max}} | overvoltage@bus_16 (1.0504 {{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=binding_constraint}} pu) | 1.0 {{trace protocol=protocol-v5 run=P-cigre_lv-prodist-src1.05 method=deterministic field=source_vm_pu_default}} pu | 0.305 {{trace protocol=protocol-v5 run=P-cigre_lv-prodist-src1.05 method=deterministic field=lambda_max}} | overvoltage@bus_16 (1.0502 {{trace protocol=protocol-v5 run=P-cigre_lv-prodist-src1.05 method=deterministic field=binding_constraint}} pu) | 7 / 5 |
| kerber_landnetz | 1.297 {{trace protocol=protocol-v2 run=A-kerber_landnetz-prodist_m8_bt method=deterministic field=lambda_max}} | overvoltage@bus_14 (1.0502 {{trace protocol=protocol-v2 run=A-kerber_landnetz-prodist_m8_bt method=deterministic field=binding_constraint}} pu) | 1.0 {{trace protocol=protocol-v5 run=P-kerber_landnetz-prodist-src1.05 method=deterministic field=source_vm_pu_default}} pu | 0.250 {{trace protocol=protocol-v5 run=P-kerber_landnetz-prodist-src1.05 method=deterministic field=lambda_max}} | overvoltage@bus_14 (1.0503 {{trace protocol=protocol-v5 run=P-kerber_landnetz-prodist-src1.05 method=deterministic field=binding_constraint}} pu) | 5 / 6 |
| kerber_vorstadt | 2.453 {{trace protocol=protocol-v2 run=A-kerber_vorstadt-prodist_m8_bt method=deterministic field=lambda_max}} | trafo_loading@trafo_0 (100.3 {{trace protocol=protocol-v2 run=A-kerber_vorstadt-prodist_m8_bt method=deterministic field=binding_constraint}} %) | 1.0 {{trace protocol=protocol-v5 run=P-kerber_vorstadt-prodist-src1.05 method=deterministic field=source_vm_pu_default}} pu | 0.242 {{trace protocol=protocol-v5 run=P-kerber_vorstadt-prodist-src1.05 method=deterministic field=lambda_max}} | overvoltage@bus_284 (1.0500 {{trace protocol=protocol-v5 run=P-kerber_vorstadt-prodist-src1.05 method=deterministic field=binding_constraint}} pu) | 1 / 7 |
| lv_schutterwald | 1.289 {{trace protocol=protocol-v2 run=A-lv_schutterwald-prodist_m8_bt method=deterministic field=lambda_max}} | trafo_loading@trafo_3 (100.7 {{trace protocol=protocol-v2 run=A-lv_schutterwald-prodist_m8_bt method=deterministic field=binding_constraint}} %) | 0.965 {{trace protocol=protocol-v5 run=P-lv_schutterwald-prodist-src1.05 method=deterministic field=source_vm_pu_default}} pu | 0.898 {{trace protocol=protocol-v5 run=P-lv_schutterwald-prodist-src1.05 method=deterministic field=lambda_max}} | overvoltage@bus_1354 (1.0503 {{trace protocol=protocol-v5 run=P-lv_schutterwald-prodist-src1.05 method=deterministic field=binding_constraint}} pu) | 6 / 1 |
| simbench_lv_rural1 | 2.266 {{trace protocol=protocol-v2 run=A-simbench_lv_rural1-prodist_m8_bt method=deterministic field=lambda_max}} | overvoltage@bus_4 (1.0501 {{trace protocol=protocol-v2 run=A-simbench_lv_rural1-prodist_m8_bt method=deterministic field=binding_constraint}} pu) | 1.025 {{trace protocol=protocol-v5 run=P-simbench_lv_rural1-prodist-src1.05 method=deterministic field=source_vm_pu_default}} pu | 0.391 {{trace protocol=protocol-v5 run=P-simbench_lv_rural1-prodist-src1.05 method=deterministic field=lambda_max}} | overvoltage@bus_4 (1.0500 {{trace protocol=protocol-v5 run=P-simbench_lv_rural1-prodist-src1.05 method=deterministic field=binding_constraint}} pu) | 2 / 4 |
| simbench_lv_semiurb4 | 1.422 {{trace protocol=protocol-v2 run=A-simbench_lv_semiurb4-prodist_m8_bt method=deterministic field=lambda_max}} | overvoltage@bus_42 (1.0501 {{trace protocol=protocol-v2 run=A-simbench_lv_semiurb4-prodist_m8_bt method=deterministic field=binding_constraint}} pu) | 1.025 {{trace protocol=protocol-v5 run=P-simbench_lv_semiurb4-prodist-src1.05 method=deterministic field=source_vm_pu_default}} pu | 0.406 {{trace protocol=protocol-v5 run=P-simbench_lv_semiurb4-prodist-src1.05 method=deterministic field=lambda_max}} | overvoltage@bus_42 (1.0501 {{trace protocol=protocol-v5 run=P-simbench_lv_semiurb4-prodist-src1.05 method=deterministic field=binding_constraint}} pu) | 4 / 3 |
| simbench_lv_urban6 | 1.570 {{trace protocol=protocol-v2 run=A-simbench_lv_urban6-prodist_m8_bt method=deterministic field=lambda_max}} | overvoltage@bus_18 (1.0501 {{trace protocol=protocol-v2 run=A-simbench_lv_urban6-prodist_m8_bt method=deterministic field=binding_constraint}} pu) | 1.025 {{trace protocol=protocol-v5 run=P-simbench_lv_urban6-prodist-src1.05 method=deterministic field=source_vm_pu_default}} pu | 0.453 {{trace protocol=protocol-v5 run=P-simbench_lv_urban6-prodist-src1.05 method=deterministic field=lambda_max}} | overvoltage@bus_18 (1.0501 {{trace protocol=protocol-v5 run=P-simbench_lv_urban6-prodist-src1.05 method=deterministic field=binding_constraint}} pu) | 3 / 2 |

## 4. What the results mean

* The ranking of the networks **changes most under the source voltage**: tau-b is 0.71 at 0.98 pu, 0.81 at
  1.00 and 1.02 pu, 0.14 at 1.04 pu and -0.24 at 1.05 pu, so the order is already different at 1.04 pu and
  is reversed in part at 1.05 pu. Capacity at a source voltage near the upper band edge is limited by the
  voltage rise from a high starting voltage, which is a different problem from the one that sets the order
  at the defaults. A statement that one network hosts more PV than another needs the source voltage next to
  it.
* The ranking **changes less under the transformer limit and the PV power factor**: tau-b between 0.71
  and 0.81 (a change of ranking), i.e. 2 to 3 of the 21 network pairs swap order (0.81 is 2 pairs, 0.71 is 3 pairs), with the
  first rank (`kerber_vorstadt`) and the last (`cigre_lv`) unchanged in group N. The transformer limit
  affects the capacity of only `kerber_vorstadt` and `lv_schutterwald`; for the other five the limit is
  irrelevant in the range tested.
* The ranking is **unchanged under the operating point (load scale)**, tau-b 1.00 at every level from 0.10
  to 0.50, for the networks that stay feasible. This concerns the order, not the level: every network changes capacity with the load
  scale (section 3.2).
* The words "ranking unchanged" and "change of ranking" describe tau-b values (tau-b equal to 1, or not);
  they are not a verdict. The verdict is the separate "meets" / "does not meet" wording of section 2, by the
  threshold 0.8 set post hoc (DEV-16, DEV-17). It is exploratory; section 6 words it as "stable" or "not
  stable" per level (DEV-19).

## 5. Limits

* n = 7 networks. Tau-b on seven items is coarse: with no ties, each pair of networks that swap order moves
  tau-b by 2 / 21 (about 0.10), and the whole range from "unchanged" to "reversed" is 21 pairs. The seven
  networks are a convenience panel, not a sample of feeders; nothing here is a statement about LV networks
  in general.
* The rows are deterministic (one capacity per network and level). There is no interval. Each capacity is the
  lower end of a bisection bracket; in the committed deterministic rows lambda_fail minus lambda_max is
  1/128 (about 0.0078). The tolerance stated in `docs/HYPOTHESES.md` ("Measurement resolution") is 0.01, and
  two capacities whose difference is at or below 0.01 are a tie. The tau-b above treats every
  order as strict. At least one pair is inside that resolution: in the base ranking `kerber_landnetz` and
  `lv_schutterwald` (ranks 5 and 6) differ by 0.0078 in lambda, so their order is a tie, and the same pair
  is within 0.01 at O levels 0.15, 0.20, 0.30 and 0.40. Other near-ties: `lv_schutterwald` and
  `simbench_lv_rural1` at H 1.04 pu, `kerber_landnetz` and `kerber_vorstadt` at P 1.05 pu. A rank
  change that rests only on such a pair is not meaningful. The "one-place shifts" of
  `kerber_landnetz` in group N do not rest on this pair alone, but this was not checked for every row of
  G and H.
* Methods mix. Within groups G and H the three SimBench networks have an annual run at G 0.92, H 0.98 and
  H 1.02 and only the deterministic run at G 0.95, H 1.00 and H 1.04 (section 2.1). The annual series
  exists only at those three levels and has n = 3, so it cannot be read as a series across levels or as a
  statement about the seven networks; the n = 7 series of G and H are deterministic at every level and are
  comparable across levels. Mixing the two methods in one ranking changes tau-b at G 0.92 and H 0.98
  (section 2.1) and is not done here.
* Group H at 1.04 pu and group P at 1.05 pu sit at or next to the upper band edge, 1.05 pu of
  `prodist_m8_bt`. At a source voltage of 1.05 pu the base voltage is already at the limit, so capacities of
  a few tenths of lambda mean that little PV can be added; the P ranking is a ranking of small headroom and
  should not be over-read.
* The base ranking uses each network's default source voltage, so a sweep level is compared with a ranking
  taken at a different voltage for some networks (section 1).
* Post hoc: the rules and the comparison were written after the results were seen (DEV-14). The result is
  descriptive, not a confirmatory test.
* The sweeps are deterministic snapshot sweeps; they say nothing about the time-series (annual) behaviour of
  the ranking.
* The rank and tau-b values in this file come from the committed provenance summary and were recomputed by
  us, not by `scripts/analyze_protocol.py`. The analyzer reports of the v3 and v5 sweeps are committed as
  `provenance/analysis/a5-v3-analysis.json` and `provenance/analysis/a5-v5-analysis.json` (commit 13b5e86),
  but `data/protocol-v5` is not present on every machine, so the tags citing v5 rows cannot be resolved by
  `scripts/check_traceability.py` there (see `CHANGELOG.md`).

## 6. Status of checklist item A5

A5 asks that sweeps exist for the transformer limit (100 to 180 %), the operating point (0.10 to 0.50), the
source voltage (1.00 to 1.05 pu) and the power factor, and that the report says whether the ranking of the
networks is stable. The sweeps exist (v5 groups N, O, P and v3 groups G, H, with the v2 group A base). This file gives, per
level, the tau-b and an exploratory verdict, and below it states per sweep whether the ranking is stable.

The owner set the threshold 0.8 post hoc (DEV-16), after the tau-b values above had been seen, and chose the
verdict wording post hoc as well (DEV-17). The verdicts of section 2, including the levels of v3 groups I and
J that have no tau-b in this file, are the analyzer's `ranking_stability.levels[].verdict` with the threshold
0.8, as committed in `provenance/analysis/a5-v3-analysis.json` and `provenance/analysis/a5-v5-analysis.json`
(commit 13b5e86). The wording maps one to one: "meets" is the analyzer's `stable` (tau-b at or above 0.8) and
"does not meet" is its `not stable` (tau-b below 0.8). Where this file holds a tau-b, each verdict was also
compared with it by hand and agrees. The verdicts are exploratory.

Reading per sweep (exploratory, post hoc; DEV-16, DEV-17, DEV-19). "Stable" and "not stable" below are the
analyzer's words for tau-b at or above 0.8 and below 0.8, copied from `ranking_stability.levels[].verdict` of
the two committed reports; the threshold was set after the tau-b values had been seen (DEV-16) and the sweeps
were run before the rule (DEV-14). Each series has n = 7 networks unless stated; the series with n = 3 or n = 6
carry the small-n caveat of section 5, and a verdict on so few networks is weak. None of this is a confirmatory
test.

* Group N, transformer limit (v5): exploratory reading, the ranking is stable at the 120 % level and not stable
  at the 140 %, 160 % and 180 % levels, against the 100 % base.
* Group O, operating point (v5): exploratory reading, the ranking is stable at every level from 0.10 to 0.50;
  the 0.45 and 0.50 levels rank 6 networks, the others 7.
* Group P, source voltage 1.05 pu (v5): exploratory reading, the ranking is not stable at that level.
* Group H, source voltage 0.98 to 1.04 pu (v3), deterministic series of 7 networks: exploratory reading, stable
  at 1.00 and 1.02 pu and not stable at 0.98 and 1.04 pu. The base is each network's default source voltage
  (section 1). The annual (`qsts`) series of 3 networks is not stable at 0.98 and 1.02 pu (n = 3).
* Group G, power factor 0.92 and 0.95 (v3), deterministic series of 7 networks: exploratory reading, not stable
  at either level. The annual (`qsts`) series of 3 networks, which has a 0.92 level only, is not stable (n = 3).
* Group I, resolution (v3), annual series: the analyzer verdict is undefined at the 15 and 60 minute levels
  (one network, no tau-b) and stable at the 30 minute level (4 networks, against the 15 minute base). Exploratory;
  a reading from 4 networks is weak.
* Group J, adoption (v3), stochastic series: the analyzer verdict is stable at all three levels (two adoption
  ranges and 200 scenarios), each on 4 networks. Exploratory; a reading from 4 networks is weak.
