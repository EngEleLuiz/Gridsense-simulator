# Independent validation of the power flow

Every capacity in this repository comes from pandapower. The batched solver of
Phase 8 is checked against pandapower (`docs/ACCELERATION.md`); this page is
about checking pandapower itself against a second, unrelated engine.

## Method

`gridsense_sim.validation.opendss` writes a balanced pandapower network as an
OpenDSS circuit and solves it with the EPRI OpenDSS engine through
`opendssdirect.py`. The two programs share no code and use different
algorithms (Newton-Raphson on the positive-sequence network; current injection
on the three-phase admittance matrix).

```
pip install -e "simulator[validation]"
make validate-opendss          # or: python scripts/validate_against_opendss.py
```

For each network and criterion the script

1. computes the deterministic hosting capacity twice, once with each engine as
   the only solver (same limits, voltage scope, allocation and bisection);
2. compares voltages and branch loadings at the critical operating point
   (load × 0.25) in three states: no PV, PV at the capacity, PV 20 % above it.

Acceptance: voltages within 1e-4 pu, loadings within 0.1 percentage point,
capacities within the search tolerance (0.01) with the same kind of binding
constraint. Exit code 1 otherwise. The report goes to
`reports/validation/opendss.{json,md}` with the commit and the engine version.

## What is translated

| pandapower | OpenDSS |
|---|---|
| one external grid | `Circuit`, stiff source at `vm_pu` |
| line | `Line`, r1 / x1 / c1 (zero sequence set equal to positive sequence) |
| two-winding transformer | `Transformer`, wye-wye: XHL, %loadloss, %noloadloss, %imag, ratio tap |
| load, static generator | constant-power `Load` (`model=1`), with the voltage window opened so OpenDSS never falls back to constant impedance |
| closed bus-bus switch | one node |

Voltage magnitudes of a balanced network do not depend on the vector group, so
transformers are written wye-wye and only magnitudes are compared. Everything
else is refused with `UnsupportedForOpenDss`: several external grids, open line
or transformer switches, shunts, generators, three-winding transformers, ZIP
loads, phase-shifting taps, unbalanced elements.

pandapower 3 applies a tap position only when `tap_changer_type` is set; older
versions apply it whenever it is given. The translation follows the installed
version's rule, and the test of an off-nominal tap sets the type explicitly.

## Result

Measured on 2026-11-15 in the development environment (Linux, Python 3.13,
pandapower 3.5.6, opendssdirect.py 0.9.4), at the commit that introduced the
check. Re-run the command above to reproduce it on your machine; the numbers to
cite are the ones of your own report.

Every number of the table carries a trace tag: the lambda pandapower column resolves against the
protocol-v2 run rows and the other columns against the report that the script writes to
`data/validation/opendss-<date>.json` (untracked; the file name in the tags is the date of
the re-run that confirmed these values, 2026-12-06; the report's SHA-256 and rows are
recorded in `provenance/validation-summary.csv`).
`python scripts/check_traceability.py --results data/protocol-v2 data/validation --docs docs`
checks them after you re-generate the report.

| network | criterion | λ pandapower | λ OpenDSS | max abs dV (pu) | max abs d loading (pp) | binding |
|---|---|---|---|---|---|---|
| cigre_lv | prodist_m8_bt | 1.1641 {{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=lambda_max}} | 1.1641 {{trace source=validation file=opendss-2026-12-06.json network=cigre_lv criterion=prodist_m8_bt field=lambda_opendss}} | 2.0e-08 {{trace source=validation file=opendss-2026-12-06.json network=cigre_lv criterion=prodist_m8_bt field=max_abs_dv_pu}} | 5.3e-05 {{trace source=validation file=opendss-2026-12-06.json network=cigre_lv criterion=prodist_m8_bt field=max_abs_dloading_percent}} | overvoltage |
| kerber_landnetz | prodist_m8_bt | 1.2969 {{trace protocol=protocol-v2 run=A-kerber_landnetz-prodist_m8_bt method=deterministic field=lambda_max}} | 1.2969 {{trace source=validation file=opendss-2026-12-06.json network=kerber_landnetz criterion=prodist_m8_bt field=lambda_opendss}} | 3.5e-05 {{trace source=validation file=opendss-2026-12-06.json network=kerber_landnetz criterion=prodist_m8_bt field=max_abs_dv_pu}} | 2.5e-03 {{trace source=validation file=opendss-2026-12-06.json network=kerber_landnetz criterion=prodist_m8_bt field=max_abs_dloading_percent}} | overvoltage |
| kerber_vorstadt | prodist_m8_bt | 2.4531 {{trace protocol=protocol-v2 run=A-kerber_vorstadt-prodist_m8_bt method=deterministic field=lambda_max}} | 2.4531 {{trace source=validation file=opendss-2026-12-06.json network=kerber_vorstadt criterion=prodist_m8_bt field=lambda_opendss}} | 1.0e-05 {{trace source=validation file=opendss-2026-12-06.json network=kerber_vorstadt criterion=prodist_m8_bt field=max_abs_dv_pu}} | 9.0e-04 {{trace source=validation file=opendss-2026-12-06.json network=kerber_vorstadt criterion=prodist_m8_bt field=max_abs_dloading_percent}} | transformer loading |
| simbench_lv_rural1 | prodist_m8_bt | 2.2656 {{trace protocol=protocol-v2 run=A-simbench_lv_rural1-prodist_m8_bt method=deterministic field=lambda_max}} | 2.2656 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_rural1 criterion=prodist_m8_bt field=lambda_opendss}} | 2.2e-05 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_rural1 criterion=prodist_m8_bt field=max_abs_dv_pu}} | 2.1e-03 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_rural1 criterion=prodist_m8_bt field=max_abs_dloading_percent}} | overvoltage |
| simbench_lv_semiurb4 | prodist_m8_bt | 1.4219 {{trace protocol=protocol-v2 run=A-simbench_lv_semiurb4-prodist_m8_bt method=deterministic field=lambda_max}} | 1.4219 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_semiurb4 criterion=prodist_m8_bt field=lambda_opendss}} | 2.0e-05 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_semiurb4 criterion=prodist_m8_bt field=max_abs_dv_pu}} | 1.0e-03 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_semiurb4 criterion=prodist_m8_bt field=max_abs_dloading_percent}} | overvoltage |
| simbench_lv_urban6 | prodist_m8_bt | 1.5703 {{trace protocol=protocol-v2 run=A-simbench_lv_urban6-prodist_m8_bt method=deterministic field=lambda_max}} | 1.5703 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_urban6 criterion=prodist_m8_bt field=lambda_opendss}} | 1.7e-05 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_urban6 criterion=prodist_m8_bt field=max_abs_dv_pu}} | 8.2e-04 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_urban6 criterion=prodist_m8_bt field=max_abs_dloading_percent}} | overvoltage |
| lv_schutterwald | both | – | – | – | – | not covered: 14 external grids |

The capacities coincide in all six cases of this table.

**Provisional rows (not headline): `en50160_envelope`.** The same comparison for the EN 50160 envelope is kept apart because that criterion has `to_verify=True`: it rests on a secondary vendor technical sheet (TSE006 rev 2.1, Oct 1997) on the 1994 edition of EN 50160, and the standard itself was NOT read. These rows are provisional (corroborated, not confirmed) and are not a headline result. The numbers and trace tags are the ones of the earlier table.

| network | criterion | lambda pandapower | lambda OpenDSS | max abs dV (pu) | max abs d loading (pp) | binding |
|---|---|---|---|---|---|---|
| cigre_lv | en50160_envelope | 1.5859 {{trace protocol=protocol-v2 run=A-cigre_lv-en50160_envelope method=deterministic field=lambda_max}} | 1.5859 {{trace source=validation file=opendss-2026-12-06.json network=cigre_lv criterion=en50160_envelope field=lambda_opendss}} | 2.1e-08 {{trace source=validation file=opendss-2026-12-06.json network=cigre_lv criterion=en50160_envelope field=max_abs_dv_pu}} | 5.3e-05 {{trace source=validation file=opendss-2026-12-06.json network=cigre_lv criterion=en50160_envelope field=max_abs_dloading_percent}} | transformer loading |
| kerber_landnetz | en50160_envelope | 1.8672 {{trace protocol=protocol-v2 run=A-kerber_landnetz-en50160_envelope method=deterministic field=lambda_max}} | 1.8672 {{trace source=validation file=opendss-2026-12-06.json network=kerber_landnetz criterion=en50160_envelope field=lambda_opendss}} | 3.5e-05 {{trace source=validation file=opendss-2026-12-06.json network=kerber_landnetz criterion=en50160_envelope field=max_abs_dv_pu}} | 3.5e-03 {{trace source=validation file=opendss-2026-12-06.json network=kerber_landnetz criterion=en50160_envelope field=max_abs_dloading_percent}} | transformer loading |
| kerber_vorstadt | en50160_envelope | 2.4531 {{trace protocol=protocol-v2 run=A-kerber_vorstadt-en50160_envelope method=deterministic field=lambda_max}} | 2.4531 {{trace source=validation file=opendss-2026-12-06.json network=kerber_vorstadt criterion=en50160_envelope field=lambda_opendss}} | 1.0e-05 {{trace source=validation file=opendss-2026-12-06.json network=kerber_vorstadt criterion=en50160_envelope field=max_abs_dv_pu}} | 9.0e-04 {{trace source=validation file=opendss-2026-12-06.json network=kerber_vorstadt criterion=en50160_envelope field=max_abs_dloading_percent}} | transformer loading |
| simbench_lv_rural1 | en50160_envelope | 2.3281 {{trace protocol=protocol-v2 run=A-simbench_lv_rural1-en50160_envelope method=deterministic field=lambda_max}} | 2.3281 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_rural1 criterion=en50160_envelope field=lambda_opendss}} | 2.2e-05 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_rural1 criterion=en50160_envelope field=max_abs_dv_pu}} | 2.1e-03 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_rural1 criterion=en50160_envelope field=max_abs_dloading_percent}} | transformer loading |
| simbench_lv_semiurb4 | en50160_envelope | 1.9688 {{trace protocol=protocol-v2 run=A-simbench_lv_semiurb4-en50160_envelope method=deterministic field=lambda_max}} | 1.9688 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_semiurb4 criterion=en50160_envelope field=lambda_opendss}} | 2.0e-05 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_semiurb4 criterion=en50160_envelope field=max_abs_dv_pu}} | 1.1e-03 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_semiurb4 criterion=en50160_envelope field=max_abs_dloading_percent}} | transformer loading |
| simbench_lv_urban6 | en50160_envelope | 1.7266 {{trace protocol=protocol-v2 run=A-simbench_lv_urban6-en50160_envelope method=deterministic field=lambda_max}} | 1.7266 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_urban6 criterion=en50160_envelope field=lambda_opendss}} | 1.7e-05 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_urban6 criterion=en50160_envelope field=max_abs_dv_pu}} | 8.2e-04 {{trace source=validation file=opendss-2026-12-06.json network=simbench_lv_urban6 criterion=en50160_envelope field=max_abs_dloading_percent}} | transformer loading |

The capacities coincide in all six provisional cases as well.

**The residual has a known source.** `cigre_lv`, whose transformers carry no
no-load data, agrees to 2e-8 pu, which is numerical noise. The other networks
differ by 1e-5 to 4e-5 pu. Setting `pfe_kw` and `i0_percent` to zero removes the
difference (`test_without_a_magnetising_branch_the_engines_coincide`), and it
does not change with pandapower's `trafo_model`: the two programs represent the
no-load losses and the magnetising current of a transformer differently. The
effect is an order of magnitude below the voltage change that one search
tolerance of λ produces (about 6e-4 pu per 0.01 of λ on `cigre_lv`), which is
why the capacities coincide.

## BDGD feeders

`scripts/validate_bdgd_against_opendss.py` repeats the cross-check on feeders converted from a BDGD
export (item A4b). It takes the same `--bdgd-*` options as the study runner
(`--bdgd-source`, `--bdgd-transformer`, `--bdgd-mv-kv`, `--bdgd-lv-kv`, `--bdgd-load-factor`,
`--bdgd-vk-percent`, `--bdgd-keep-ids`, `--bdgd-source-label`; defined once in
`gridsense_sim/bdgd/cli_options.py`).

```
python3 -m pip install -e "simulator[validation]" --break-system-packages
python3 scripts/validate_bdgd_against_opendss.py --bdgd-source data/raw/bdgd --bdgd-mv-kv 13.8 \
    --bdgd-transformer 123456 --bdgd-load-factor 0.45 --bdgd-vk-percent 4.5 \
    --nominal-pair 220/380 --out reports/bdgd-opendss.json
```

**What is built.** Each selected transformer becomes the balanced pandapower network of the loader
(`gridsense_sim.bdgd.build_lv_network`), registered under `bdgd_<id>` as the study runner does. The
same network is solved by pandapower (the engine of the deterministic search), by OpenDSS (the
translation of this page) and, at the no-PV state, by the batched solver (its NumPy reference).

**What is compared.** Two metrics per feeder:

1. `max_abs_dv_pu`: the largest absolute difference of a bus voltage magnitude between pandapower and
   OpenDSS, in per unit of the bus nominal voltage, over every bus and over the three states of the
   critical operating point used above (no PV, PV at the pandapower capacity, PV 20 % above it; load
   multiplier `--load-scale`, default the critical load scale of the study). The report names the bus
   (its index in the converted network) and the state where the maximum occurs.
2. `hosting_capacity.percent_difference`: `100 * |lambda OpenDSS - lambda pandapower| / lambda pandapower`,
   with the deterministic hosting capacity computed twice by the same bisection (same limits, voltage
   scope, allocation, load multiplier and search tolerance `--search-tolerance`), once per engine. The
   criterion is `--framework` (default: the network's own, `prodist_m8_bt`) and, with `--nominal-pair`
   (for example `220/380`), the Module 8 Annex 8.A band of that pair; the framework name, band and
   thermal limits used are written to the report. Without a capacity on one side (baseline infeasible,
   no limit reached) only the two statuses are reported.

Voltages of the batched solver against OpenDSS are a secondary line (`batched_vs_opendss`).

**Output.** A text report on standard output (and `--report FILE`) and a JSON file (`--out FILE`) with
counts (buses, lines, transformers, loads), the two metrics, the statuses and the settings; no BDGD
value, identifier or timestamp, so two runs on the same input give byte-identical files. Exit code 0
when the report was produced, 2 on invalid input (missing source, unknown transformer, bad option);
without `opendssdirect.py` it stops with the install hint of `validate_against_opendss.py`. The tool
reports; it does not decide.

**Tolerance.** The pass criterion is 1e-3 pu on `max_abs_dv_pu` for the four feeders of protocol v6,
recorded as DEV-22 in `docs/HYPOTHESES.md` before any cross-check result was read. The option
`--tolerance-pu` adds the "within" or "outside" line and has no default. DEV-22 sets no threshold for
the hosting-capacity difference, and the criterion does not extend to other feeders by itself.

**Limitation.** The BDGD converter builds a balanced positive-sequence equivalent of the feeder. The
comparison therefore validates the solver on that equivalent network, NOT the unbalanced real feeder.
Pandapower, the batched solver and OpenDSS all solve the same network construction, so agreement does
not validate the BDGD data or the converter: a wrong conductor, rating or phase assignment in the
source passes this check, as in the panel above.

**Results.** The four feeders of protocol v6 (`protocol/protocol-v6.json`), one result file each. The
`bdgd_<hash>` name is the one in the result file; the label and transformer are those of the protocol.
Both capacities of a feeder come from the script's own two searches, not from the protocol v6 run rows.

**Agreement validates the solver, NOT the BDGD data or the converter.** Each network compared is the
balanced positive-sequence equivalent, not the unbalanced real feeder, and there is no 4-wire
sensitivity: nothing here measures unbalance or neutral voltage.

| feeder | label (transformer) | buses | loads | lines | max abs dV (pu) | hosting-capacity difference (%) | 1e-3 pu tolerance | SHA-256 of the result file |
|---|---|---|---|---|---|---|---|---|
| bdgd_be54931d3a93 | elektro-a (GUA04263) | 47 | 311 | 45 | 1.9e-05 | 0.0 | within | `3fd35beda0670b1aa0a48bd1796bf987c6f41a8a0cdb8abe3986e8629c0f0c6a` |
| bdgd_5fdc1894ac43 | elektro-b (RIC08441) | 72 | 303 | 70 | 2.2e-05 | 0.0 | within | `84fd04c830eb41932ec2ddd770c2e235d7d3c627f6738343266ecbad37239f34` |
| bdgd_c8a576f3a060 | mux-a (1_156) | 187 | 201 | 185 | 3.6e-05 | 0.0 | within | `a4d99cd3a98dd6ede8c0b1cc6a7a8cd65041cbafd6d28a22b1ab3c47ba0c452d` |
| bdgd_ea43ea4eea83 | mux-b (1_43) | 167 | 167 | 165 | 4.8e-05 | 0.0 | within | `270ee04882e50806bf5eb01cde83aff705da4084dca467993f63bcca7e46cf26` |

In all four feeders the largest voltage difference occurs in the no-PV state, and the batched solver
against OpenDSS differs by the same order (largest 4.8e-05 pu). A capacity difference of 0.0 means
that the two bisections ended on the same value, at a search tolerance of 0.01 in λ; both engines also
report the same family of binding constraint.

**Run settings, as the result files state them.** Load multiplier 0.25; search tolerance 0.01; states
`no_pv`, `at_capacity`, `above_capacity`; tolerance 0.001 pu; pandapower 3.5.6 and opendssdirect.py
0.9.4. Nominal pair 127/220 for the two elektro feeders (criterion `prodist_m8_bt@127/220`, band
0.9182 to 1.05 pu) and 220/380 for the two mux feeders (`prodist_m8_bt@220/380`, band 0.9211 to
1.05 pu); line and transformer loading limits 100 %. The files carry no git commit and no timestamp,
so the code version that produced them is not recorded. They also do not record the primary voltage,
load factor or transformer impedance options; DEV-22 states the values decided for protocol v6.

**Traceability.** These numbers carry no trace tag: `scripts/check_traceability.py` resolves
`source=validation` tags against the flat report of `validate_against_opendss.py` (`network`,
`criterion`, `field`), not against the JSON of this script, and no resolver for it exists. Its
`--strict-tables` mode therefore flags the decimal cells of the table above. The trace is the SHA-256
of each file. The files are untracked (`data/validation/bdgd_<transformer>.json`), so the hashes can
be checked only by someone who holds them.

## Limits of this validation

* **lv_schutterwald is not covered.** It has 14 external grids and open line
  switches. Its results rest on pandapower alone.
* **Balanced networks only.** The three-phase path (`runpp_3ph`, the IEEE
  European LV feeder of group B) is not cross-checked. That feeder is published
  with an OpenDSS reference solution, which is the natural next check.
* **Snapshots only.** A QSTS is a sequence of the same power flows; the check
  covers the solver, not the search logic. The search logic is covered by the
  agreement of the two QSTS backends and by the structural tests
  (QSTS at τ = 0 never exceeds the snapshot at the critical step).
* **Same input data.** Both engines read the impedances pandapower holds. A
  wrong line type in the source data would pass this check.
* **No field measurements.** This page compares two solvers on the same model. It says
  nothing about whether the model matches a real network, whether a criterion is the
  regulator's, or whether a capacity is the one a utility would confirm.
