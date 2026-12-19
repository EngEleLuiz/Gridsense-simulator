# Open European single-transformer LV networks

Loaders, licence manifests and an OpenDSS check for open LV networks, in priority order. Code:
`simulator/gridsense_sim/eu_loaders.py` (priorities 1 to 3), `eu_dss.py` (4 and 5), `eu_manifest.py`; the check is
`scripts/validate_eu_networks.py`. None of it changes `networks.py`, the solver, the converter or the evaluator, and the
networks are registered only by calling `register_eu_networks()` (never part of the hosting-capacity panel).

Every loader returns a network with exactly one transformer, one in-service external grid, no switch that is open and no
element out of service (`check_contract`), because the OpenDSS cross-check refuses anything else.

| priority | source | state |
| --- | --- | --- |
| 1 | SimBench `1-LV-rural2`, `rural3`, `semiurb5` (`--0-no_sw`) | loaded and checked against OpenDSS |
| 2 | Porto 236 buses, Zenodo 8274780 (XLSX) | loader written and tested on a synthetic file; blocked on the real file |
| 3 | four Norwegian grids, Zenodo 14528192 | loader written and tested on synthetic files; refuses to run until the base is confirmed |
| 4 | Mendeley 685vgp64sm, median transformer of 30 | loader written and tested on a synthetic OpenDSS model; blocked on the real files |
| 5 | ENWL network models, local copy | loader written and tested on a synthetic model; blocked on a local copy and on permission |

## What is blocked, and why

Priorities 2 to 5 stop at the same first blocking issue: **the real files are not in the repository and were not
inspected**. The sheet, column and file names the loaders expect (`DEFAULT_PORTO_LAYOUT`, `DEFAULT_NORWAY_FILES`, the
MATPOWER column order) come from the dataset descriptions, not from the files; each can be overridden in the manifest
(`loader.layout`, `loader.networks.<key>.files`), and a name that does not exist stops the loader with the list of what was
expected. These loaders have therefore been tested only on synthetic fixtures and were **not** validated against OpenDSS
on real data. In each manifest the SHA-256 of the files, the retrieval date and the licence of the records are `null` or
`unknown`: the record pages were not read.

Source-specific stops that are deliberate:

* **Porto.** The declared base (`loader.nominal_voltage_ll_v`) must match the transformer rated low-side voltage (420 V in
  the dataset description) within 1 percent, otherwise the loader fails unless `loader.base_verified` is true.
* **Norway.** The stated 230 V may be line-to-line or line-to-neutral. The loader refuses until the manifest sets
  `nominal_voltage_ll_v`, `base_mva`, the transformer data and `base_verified: true` for that grid. The per-unit files
  carry no line length (each line is given length 1 km and its whole impedance), so length-based descriptors on these grids
  are not meaningful. The nominal load of a bus is its peak over the year.
* **Mendeley.** The transformer at the lower median of the customer counts (index `(n - 1) / 2` of the sorted list) is
  taken; neutral elimination and the transformer model are described in the `eu_dss` docstring. A customer is a load with
  positive kW.
* **ENWL.** Licence status `pending_permission`, redistribution `not_allowed`. The loader reads a local copy under `data/`,
  merges the feeder master files it finds into one network, never downloads, never opens a file for writing and keeps
  nothing; a path outside `data/` is refused.

## Manifests

`data-manifests/eu/<source_id>.json`, fields as in the `eu_manifest` docstring. Present for SimBench (ODbL 1.0,
share-alike), Kerber, CIGRE LV, Schutterwald and IEEE European LV (`not_found`, redistribution `not_allowed`), the three
Zenodo and Mendeley records, and ENWL. The files under `data-manifests/` that existed before are untouched.

## OpenDSS check

```powershell
python scripts/validate_eu_networks.py
```

At the nominal state, with existing generation removed as in the panel, the largest bus-voltage difference between
pandapower and OpenDSS is recorded per network in `data/validation/eu-opendss-<date>.json` and
`reports/validation/eu_networks.md`. The tolerance is the constant 1e-3 pu; there is no option to change it. A network
above it is a `FAIL` (exit code 1), one the translation does not cover is `UNSUPPORTED`, one whose data is absent is
`SKIPPED`. On the six SimBench LV grids the largest difference was about 3e-5 pu (rural1, semiurb4, urban6 were checked
again with the three new ones).

## Tests

`simulator/tests/test_eu_loaders.py` generates every file it needs inside the test (XLSX with `openpyxl`, CSV, DSS text)
and needs no network. The OpenDSS tests need `opendssdirect.py`, the XLSX test needs `openpyxl` (both in the dev extras).
