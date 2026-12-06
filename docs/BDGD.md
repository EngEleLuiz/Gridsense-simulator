# Brazilian feeders from ANEEL's BDGD (Phase 8)

BDGD (*Base de Dados Geográfica da Distribuidora*, PRODIST Module 10) is the
geographic database each Brazilian distributor submits to ANEEL; ANEEL publishes it
as open data. `gridsense-bdgd` converts the low-voltage network behind one
distribution transformer into a pandapower network for the hosting-capacity studies.

**No BDGD data is in this repository, and none should be committed.** Raw tables and
converted networks live under `data/` (git-ignored). Check the licence and the
personal-data rules that apply to your release before publishing anything derived
from it; the converter drops identifiers and keeps no coordinates (for a `.gdb` / `.gpkg`
it reads the geometry only to flag rows whose geometry is null or empty, then discards it),
but that is not a legal assessment.

## Workflow

```
# 0. export the layers to CSV or Parquet (QGIS or ogr2ogr), one file per layer,
#    into data/raw/bdgd/  -- or point the tool at the .gdb if pyogrio is installed
#    (only a .gdb / .gpkg lets the quality report check missing geometry)

gridsense-bdgd inspect data/raw/bdgd                 # are the layers and columns there?
gridsense-bdgd list    data/raw/bdgd --min-consumers 30 --top 20

gridsense-bdgd build data/raw/bdgd --transformer <COD_ID> \
    --mv-kv 13.8 --lv-kv 0.38 --load-factor 0.45 --vk-percent 4.5 \
    --source-label "BDGD <year>, <distributor>" \
    --out data/networks/br_feeder_a.json

python scripts/run_hosting_capacity_study.py --network br_feeder_a \
    --network-file data/networks/br_feeder_a.json \
    --methods deterministic stochastic qsts --qsts-series data/series/<series>.parquet \
    --qsts-criterion prodist_m8_drp_drc --critical-point-from-series --qsts-backend torch
```

`build` prints the data-quality report (see below) and writes the network and a sidecar `br_feeder_a.json.meta.json` with the default
voltage framework (`prodist_m8_bt`), the customer voltage level, the citation and the
full build report. The runner reads the sidecar and stores the file's SHA-256 with
every result (`params.network_source`).

## Layers and columns

| layer | used for | required |
|---|---|---|
| `SSDBT` | LV segments (`PAC_1`, `PAC_2`, `TIP_CND`, `COMP`, `UNI_TR_MT`) | yes |
| `UNTRMT` | distribution transformers (`COD_ID`, `PAC_1`, `PAC_2`, `POT_NOM`) | yes |
| `SEGCON` | conductor catalogue (`COD_ID`, `R1`, `X1`, `CNOM`) | yes |
| `UCBT_tab` | LV consumers (`PAC`, `UNI_TR_MT`, `ENE_01`..`ENE_12`, `FAS_CON`, `TIP_CC`) | yes |
| `RAMLIG` | service drops | no |
| `EQTRMT` | transformer impedance (`R`, `XHL`) | no |
| `UGBT_tab` | existing LV generation (`PAC`, `POT_INST`) | no |
| `CRVCRG` | typical load curves (`COD_ID`, `TIP_DIA`, `POT_01`..`POT_96`) | no |

The converter also reads, when present: `UNTRMT.TEN_LIN_SE` (kV) and `UNTRMT.FAS_CON_S`
(phase code of the secondary) to check the nominal voltage, and `UCBT_tab.TEN_FORN` (a
domain code) to cross-check the consumers' voltage.

**Status of these names.** The names above were checked by listing the layers and columns
of one published BDGD file (model "SIGR_V11", position 2024-12-31, one distributor, read
with `pyogrio`); they exist there with these types. That file is **not** in the repository.
Facts seen in it: the CRS is EPSG:4674 (SIRGAS 2000, degrees); only `SSDBT` (lines),
`UNTRMT` and `PONNOT` carry geometry, while `UCBT_tab`, `UGBT_tab`, `RAMLIG`, `EQTRMT`
and `SEGCON` are plain tables; consumers reach the network only through `RAMLIG` (the
consumer node is its `PAC_1`, the network node its `PAC_2`); `UNTRMT.DIST` is the
distributor code, not a distance; `UCBT_tab.COD_ID` is not unique (the converter does not use it as a key);
the transformer phase code is `FAS_CON_S`, not `FAS_CON`.
**Unverified**: the BDGD manual and its data dictionary could not be read, so the
definition of each field, the units below, the meaning of `TEN_LIN_SE`, `TIP_TRAFO` and
`MRT`, and the domain tables behind the voltage codes rest on observed values and on a
third-party converter. Other releases and distributors may differ (older ones use `UNTRD`
/ `UNI_TR_D`), so **check your release against its own data dictionary** -- `inspect`
does that mechanically. Override any name with a JSON file:

```
gridsense-bdgd inspect data/raw/bdgd --schema my_schema.json --columns
```

where `my_schema.json` holds only the keys of `bdgd/schema.py:BdgdSchema` that differ,
e.g. `{"transformers": "UNTRD", "transformer_link": "UNI_TR_D", "equipment_link": "UNI_TR_D"}`.
Units assumed: `COMP` in metres, `R1`/`X1` in ohm/km, `CNOM` in amperes, `POT_NOM` in
kVA, `PER_FER`/`PER_TOT` in watts, `R`/`XHL` in percent, `ENE_xx` in kWh, `POT_INST`
in kW (all **unverified**, inferred from magnitudes; `COMP` agrees with the geometric
length in the file inspected). The primary voltage is given on the command line; the
secondary one is given with `--lv-kv` and checked against `TEN_LIN_SE`.

## Modelling choices (all written to the build report)

<!-- trace: parameters -->

| choice | why | how to change |
|---|---|---|
| Nominal load = peak demand = annual energy / 8760 h / load factor | BDGD has energy, not demand; the study convention is "nominal load = peak" | the load factor comes from the consumer's typical curve (`CRVCRG`) when present, otherwise from `--load-factor`, which has **no default**: it scales every capacity in MW |
| Power factor 0.92 for every load | not in BDGD; 0.92 is the Module 8 (item 41) limit for Group A units and inter-distributor points, used here as an assumption for LV (Group B) consumers, for which no PRODIST power-factor rule was found | `--power-factor` |
| Transformer impedance from `EQTRMT`; otherwise resistance from copper losses and `--vk-percent` | the short-circuit voltage is not always in the data. In the one file inspected `EQTRMT.R` / `XHL` looked like catalogue defaults (about 2.8 % and 2.3 % for 75 to 337.5 kVA alike, above the copper-loss resistance of 1.2 to 1.8 %); the builder still prefers them, so published numbers do not change, but the quality report flags it | `--vk-percent`, `--vkr-percent` (used only when `EQTRMT` has no `R`/`XHL`: remove those columns or the layer to force the loss-based value) |
| Balanced (positive-sequence) network | the batched solver and the balanced methods need it | see below |
| Line capacitance neglected | LV overhead lines | — |
| Nodes not connected to the transformer are left out; consumers on them are dropped | incomplete topology is common | the build fails when more than `--max-dropped-load-share` (5 %) of the load would be lost |
| Existing generators become static generators | `--existing-pv remove` (default) studies the empty feeder, `keep` the additional capacity | runner option |

Two limits of the capacity runs have no regulatory source behind them (`docs/REGULATORY_MAP.md`). The PV power
factor is a study parameter: PRODIST Module 8 (v13, item 41) sets 0.92 to 1.00 only for Group A units and
inter-distributor points, and no power-factor rule for LV microgeneration was found in Module 8 or Module 3
(v8). The transformer loading limit (default 100 % of the rating) is an engineering assumption: no loading
criterion was found in the Module 8 v13 items or the parts of Module 3 v8 that were read (v14 and v9 are
unread), and REN 1.000, read only in part, was not searched for one. It binds on several
networks, so it decides some capacities.

### The balanced-model limitation

LV feeders can serve many single-phase and two-phase consumers (observed in one
distributor's file, not generalised: most of its consumer rows were single-phase plus
neutral). The network is a
**balanced positive-sequence equivalent**: the phase letters (A, B, C) and the neutral
conductor are not represented. Single-, two- and three-phase connections are *counted*
(`net.load.phases`, and the `PHASE_SHARE` issue of the report) but each load is spread
over three phases, so the voltage rise on the loaded phase is under-estimated and hosting
capacity is **over-estimated**. Phase 7.4 measured this on the IEEE European LV feeder
(unbalanced capacity about 20 % below the balanced equivalent). Further conventions: a
two-phase consumer is counted as two phases although, in the one file inspected, its
`TEN_FORN` was code 15 (380 V, line-line; code meanings are from a secondary source, and
the 127/220 V convention is unverified); a phase code with no `A`, `B` or `C` counts as three phases.

pandapower has `asymmetric_load` and `runpp_3ph`, but they need zero-sequence data for the
lines and the transformer (BDGD's `SEGCON` has only `R1` and `X1`), the neutral would still
not be an explicit conductor, and the batched solver does not support them. An explicit
four-wire model would need an external engine. So the limitation is stated, not removed:
present results on BDGD feeders as **balanced-equivalent capacities**. The same text is
the `BALANCED_EQUIVALENT` issue (code `BALANCED_LIMITATION` in `bdgd/builder.py`) of every
build report.

### Voltage levels and PRODIST bands (A9)

Two nominal systems are handled; each is selected by `--lv-kv` (line-line) and checked
against the transformer's own `UNTRMT.TEN_LIN_SE`:

<!-- trace: parameters -->

| system | `--lv-kv` | Annex 8.A table | line-line base (default) | phase-neutral base (explicit option) | `TEN_FORN` codes (phase-neutral, line-line) |
|---|---|---|---|---|---|
| 380/220 V | 0.38 | Table 5 | 350-399 V adequate, 331-403 V precarious (outer edge; critical outside): `protocol/criteria/prodist_m8_380v.json` | 202-231 V, 191-233 V: built-in `prodist_m8_drp_drc` | 10, 15 (seen in the file inspected) |
| 220/127 V | 0.22 | Table 4 | 202-231 V, 191-233 V: built-in `prodist_m8_drp_drc` | 117-133 V, 110-135 V: `protocol/criteria/prodist_m8_127v.json` | 6, 10 (**inferred, unverified**: no 127/220 V file was inspected) |

The same numbers sit on different bases, so a criterion is only meaningful with its base.
The buses carry the line-line nominal voltage, so a balanced power flow reports
`vm_pu = V_LL / vn_kv`. The line-line column is therefore **exact** on that scale and is
the default for both systems. The phase-neutral column is exact only if `V_LL / sqrt(3)`
equals the nominal phase-neutral voltage, which is not the case at 380/220 V: 380 / sqrt(3)
= 219.39 V, not 220 V (0.28 % off, so the 202-231 V band would read as 201.4-230.4 V on
the 380 V bus). At 220/127 V the difference is 0.013 % (127.02 V). Use the phase-neutral
criterion only knowingly; the quality report states the approximation. The quality report
(`stats`) records `voltage_level`, both nominal voltages, the Annex table, the default base
and the name of the criterion for each base. The two JSON criteria are not registered by
the package: pass the file with `--qsts-criterion-file` and the name with
`--qsts-criterion` (the built-in `prodist_m8_drp_drc` needs neither). Those options enter QSTS runs only. A
**deterministic** run reads the band of `--framework` instead; `--nominal-pair 220/380` (with
`--framework prodist_m8_bt`) makes it read the line-line column of Table 5, 350-399 V over 380 V =
0.9211-1.05 pu, while without the option the built-in band is 0.92-1.05 pu (the 220 V column with its lower
edge rounded from 0.9182). The upper edge is 1.05 pu in both, so the two deterministic capacities differ only
where the lower edge binds or the baseline is infeasible.
A feeder at another voltage (254/127, 440/220, 208/120 V, ...) is built but reported as
`VOLTAGE_LEVEL_UNSUPPORTED`: no table is selected and none is guessed.

If the transformer's `TEN_LIN_SE` disagrees with `--lv-kv` for a three-phase secondary the
build stops and names the value to pass; for a single-phase or two-phase secondary the
value is a phase-neutral voltage, so it is not compared (`SECONDARY_VOLTAGE_NOT_CHECKED`).

Band edges and inequality signs were read in the ANEEL file of Module 8 v13 (REN 956/2021,
Annex 8.A, Tables 4 and 5, items 26.2, 26.5, 26.6, 28 and 87; Internet Archive snapshot
2025-09-24, read 2026-12-05): adequate band inclusive at both ends, outer precarious edge
inclusive, critical strict. The criteria are therefore `to_verify: false` for that revision.
**Unverified**: Module 8 v14 (REN 1.137/2025), which was not read (the amending act does not
touch Annex 8.A or items 18-28 and 79-88, so the numbers are inferred unchanged), and which
table column is line-line and which is phase-neutral (inferred from the nominal designation;
the tables do not label them). The 2012 text (revision 4) used other edges, which is why each
criteria file pins the revision it encodes.

Departures of the duration criterion from the text: a reading counts when the worst bus of
the voltage scope violates (item 26.5 counts the worst phase per consumer); every 168 h window
must comply (item 26.7, eventual measurement) rather than the monthly mean of item 26.6; the
baseline relief is a project extension; no interval is purged (items 26.3 and 87), so a
non-converged step counts as critical; thresholds carry a 1e-6 pu tolerance.

## Data-quality report

`build_lv_network` returns a `BuildReport` whose `quality` field is a
`gridsense_sim.datasets.quality.QualityReport` (code, severity, detail, count; the same
class the dataset loaders use). It is printed by `gridsense-bdgd build` and stored in the
sidecar metadata under `build_report.quality`. It never contains identifiers or coordinates.

<!-- trace: parameters -->

| code | severity | meaning |
|---|---|---|
| `ISLAND_NODES` | warning | nodes not connected to the transformer secondary, left out |
| `SELF_LOOP` | warning | branches with the same node at both ends, dropped |
| `ZERO_LENGTH_SEGMENT` | warning | zero, blank or invalid length; 0.1 m used |
| `NULL_NODE` | warning | branches with a null `PAC_1` / `PAC_2`, dropped (a null is not a shared node) |
| `MISSING_GEOMETRY` | warning | segments or the transformer point with null or empty geometry |
| `GEOMETRY_NOT_CHECKED` | info | CSV/Parquet export or plain table: geometry is not available |
| `UNMATCHED_CONSUMER` | warning | consumers whose node is not in the transformer's network, left out (the build fails above `--max-dropped-load-share`) |
| `SERVICE_DROP_LAYER_MISSING` | error | no `RAMLIG`: consumers connect only through it |
| `UNKNOWN_CONDUCTOR` | warning | conductor code not usable, `--default-conductor` applied |
| `TRANSFORMER_IMPEDANCE_FROM_EQUIPMENT` | warning | `R`/`XHL` from `EQTRMT` used (see the table above) |
| `VOLTAGE_LEVEL`, `VOLTAGE_LEVEL_UNSUPPORTED` | info, warning | the nominal system and its bands, or that none was selected |
| `SECONDARY_VOLTAGE_NOT_IN_DATA`, `SECONDARY_VOLTAGE_NOT_CHECKED` | info, warning | `TEN_LIN_SE` could not be compared with `--lv-kv` |
| `CONSUMER_VOLTAGE_CODE_MISMATCH` | warning | consumer `TEN_FORN` outside the codes expected for the system |
| `PHASE_SHARE`, `BALANCED_EQUIVALENT` | info, warning | phase counts and the limitation text above |

The build is deterministic: rows are sorted before use, so the same data in any row order
gives the same network and report. Tests use a tiny synthetic fixture generated in the
test (`tests/_bdgd_fixtures.py`, CSV, Parquet or an OpenFileGDB written with `pyogrio`
alone); the `.gdb` tests are skipped when `pyogrio` is not installed
(`pip install -e "simulator[bdgd]"`).

## Time series

BDGD has no measured load series. For QSTS use a series built with
`gridsense-data build-series` (Phase 7): INMET irradiance for the site, and a load
dataset whose transfer to the feeder is an explicit, documented assumption. Turning
the typical curves of `CRVCRG` into a per-consumer series is not implemented.

## Results in the warehouse

Results on a file network carry the name given with `--network`. The dbt seeds
`network_voltage_limits.csv` and `network_voltage_scope.csv` only know the built-in
panel, so loading such results into TimescaleDB needs those two seeds extended for
the new name first; until then analyse them from the Parquet output.

## Keeping the dissertation and the paper apart

The study code never names a Brazilian network: a local feeder is just a registered
key. The dissertation runs local feeders with `--network-file`; the paper runs the
built-in international panel through `protocol-v1` / `protocol-v2`, and
`tests/test_protocol_v2.py` fails if a frozen protocol references a network file or a
network outside the built-in panel.
