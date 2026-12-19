# Characterisation of single-transformer LV networks

Two things, kept apart on purpose:

1. **Descriptors** (`simulator/gridsense_sim/descriptors.py`): numbers that describe a network's topology, size,
   impedance and loading in the same way whatever its origin (BDGD converter or a European loader).
2. **Provenance tables** (`docs/characterization/<source>.yaml`): where each component's data comes from and how far
   it can be trusted. The directory is not `provenance/`, which holds frozen run artefacts and is never edited here.

Nothing here changes the solver, the converter or the evaluator.

## Descriptors

```python
from gridsense_sim.descriptors import describe_network

d = describe_network(net, {"origin": "bdgd_converter", "nominal_voltage_v": 380.0,
                           "consumer_basis": "consumer_unit", "source_setpoint_pu": 1.0})
```

`net` is a pandapower network with exactly one transformer; anything else raises `ValueError`. The metadata mapping has
four required keys:

| key | meaning |
| --- | --- |
| `origin` | data source id, the name of a file in `docs/characterization/` |
| `nominal_voltage_v` | nominal line-to-line voltage of the LV system, V |
| `consumer_basis` | `consumer_unit`, `load_element` or `declared_customers` (this one also needs `n_consumers`) |
| `source_setpoint_pu` | source voltage at the MV bus, per unit of that bus |

The graph contains the LV buses only (reached from the transformer LV busbar through in-service lines), rooted at that
busbar. With a loop the output reports the cyclomatic number, sets `radial` to false and computes path metrics on the
minimum-impedance spanning tree; network-wide totals still use every line. The module docstring is the reference for
every formula (path metrics, `S_k = Un^2 / |Z_k|` with c = 1, the linearised sensitivity in pu per kW, the no-load
voltage and its headroom to 1.05 pu). Points worth knowing before reading a number:

* `n_consumers` is only as good as `consumer_basis`; the flag is echoed in the output. A load element is not a customer.
* The R/X figures are ratios of sums, never means of per-segment ratios.
* The longest path (by length) and the path of highest impedance can end at different buses (`farthest_buses_differ`).
* Service drops are found by a tag (`net.line["role"]`, else the line name, as the BDGD converter writes it) or, with
  no tag, by a structural rule; `service_drop_rule` says which one ran. Conductor classes are explicit when
  `net.line["conductor_class"]` exists, otherwise inferred from `type` and `std_type`, and the inference is a heuristic.
* `phase_origin` is `registered` only when every load element carries a phase count; otherwise all are counted as
  three-phase (`imposed_balanced`) and the single- and two-phase shares are zero by construction.
* The base case is a pandapower power flow with every generator switched off. `linear_load_density_kw_per_km` is a load
  per length of conductor; no area is involved.
* The IEC 60909 cross-check (`crosscheck=True`) records the `c` factor pandapower used, 1.05 for an LV system with a
  6 percent tolerance; pandapower also applies the transformer correction factor, so the two currents differ by a few
  percent by design.

### Command line

```powershell
python scripts/describe_networks.py                                   # the registered LV panel
python scripts/describe_networks.py --networks kerber_landnetz --crosscheck
python scripts/describe_networks.py --file data/bdgd/net.json --origin bdgd_converter
python scripts/describe_networks.py --validate-provenance
```

Networks with more than one transformer (CIGRE LV, Schutterwald) are reported as `skipped`. Descriptors of a BDGD
network are written only under `data/` (git-ignored); any other `--out` is refused. BDGD data and anything derived from
it is never committed, only code, schema, tests and this page.

## Provenance tables

One YAML file per data source, validated against `docs/characterization/schema.json` (generated from
`gridsense_sim/characterization.py`; a test keeps the two equal). Every row has these fields:

`component`, `pandapower_element`, `parameters_and_units`, `value_or_rule`, `source_reference`, `provenance_class`,
`basis`, `source_version`, `spatial_scope`, `validity_range`, `bias_direction`, `sensitivity_flag`, `simplification`,
`verification_status`.

| field | allowed values |
| --- | --- |
| `provenance_class` | `measured` (specific to the actual asset, metered or recorded), `typical` (representative of a class of assets), `catalogue` (manufacturer or standard table by type), `assumed` (chosen by the modeller) |
| `basis` | `metered`, `register`, `campaign_sample`, `catalogue_table`, `standard`, `literature`, `modeller_default`, `generated_archetype` |
| `bias_direction` | `optimistic` (over-estimates hosting capacity), `pessimistic`, `neutral`, `unknown` |
| `sensitivity_flag` | `high`, `medium`, `low`, `unknown` |
| `verification_status` | `verified`, `to_verify`, `not_applicable` |

`verified` means the class and basis follow from this repository's code (a user option, a hard-coded rule). Everything
inferred from a layer name, a docstring or a network description is `to_verify`. Validation fails on an unknown class,
basis or status, a missing or extra field, an empty text field, a `source_id` that differs from the file name and a
duplicated component. `check_coverage(net, table)` fails when the network has a pandapower element type (a non-empty
table) with no row; `describe_networks.py` runs it for every network and exits 1 on a gap.

Pre-filled sources: `bdgd_converter` (the converter output; the quality warning `TRANSFORMER_IMPEDANCE_FROM_EQUIPMENT`
means catalogue, to_verify), `cigre_lv`, `kerber_landnetz`, `kerber_vorstadt`, `simbench` (three codes),
`lv_schutterwald` and `ieee_european_lv` (two snapshots). The transmission cases of `networks.py` are not LV networks
and have no table.

To add a source, copy the closest file, keep one row per element type present in the networks it covers, mark what you
did not confirm as `to_verify`, and run `python scripts/describe_networks.py --validate-provenance`.

## Limits

* Descriptors describe the balanced network that pandapower sees. Phase letters and the neutral conductor are not
  represented.
* The BDGD table describes the converter's rules, written from the converter code and the one release inspected; the
  release itself is not recorded by the converter, so `source_version` says so.
* Bus-bus switches are ignored; a line is out of service when it is, or when a line switch on it is open.
