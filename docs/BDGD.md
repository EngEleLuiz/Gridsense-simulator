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
`TTEN` domain code, in volts once decoded; see "The `TEN_FORN` domain" below) to cross-check
the consumers' voltage.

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
`TEN_FORN` was code 15 (380 V; code meanings are from the manual, revision 5, see "The
`TEN_FORN` domain"; which of the two voltages of a system a code stands for is inferred); a phase code with no `A`, `B` or `C` counts as three phases.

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
| 380/220 V | 0.38 | Table 5 | 350-399 V adequate, 331-403 V precarious (outer edge; critical outside): `protocol/criteria/prodist_m8_380v.json` | 202-231 V, 191-233 V: built-in `prodist_m8_drp_drc` | 10, 15 (codes of 220 V and 380 V; the check accepts either voltage of the system) |
| 220/127 V | 0.22 | Table 4 | 202-231 V, 191-233 V: built-in `prodist_m8_drp_drc` | 117-133 V, 110-135 V: `protocol/criteria/prodist_m8_127v.json` | 6, 10 (codes of 127 V and 220 V; **inferred, unverified**: no 127/220 V file was inspected) |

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

#### The `TEN_FORN` domain

`UCBT_tab.TEN_FORN` points to the `TTEN` domain ("Tipo de Tensao"), whose `TEN` column is the
nominal voltage in **volts**. The table is `TEN_FORN_VOLTS` in `gridsense_sim/bdgd/voltage.py`:
0 = not informed, 1 = 110, 2 = 115, 3 = 120, 4 = 121, 5 = 125, 6 = 127, 7 = 208, 8 = 216,
9 = 216.5, 10 = 220, 11 = 230, 12 = 231, 13 = 240, 14 = 254, 15 = 380, 16 = 400, 17 = 440,
18 = 480, 19 = 500, 20 = 600, 21 = 750, 22 = 1000, 23 = 2300 V. The MV/HV codes 103 to 109
(11, 11.5, 13, 20, 68, 85 and 440 kV) are in `TEN_FORN_VOLTS_MV_HV`; a consumer carrying one
is a mismatch at both supported systems.

* **Source and edition.** ANEEL, "Manual de Instrucoes da Base de Dados Geografica da
  Distribuidora", **revision 5, in force 2026-03-01** (Despacho 607/2026, 216 pages), supplied
  by the owner as a local archive: the `TTEN` table is Annex II, section 2.17.3, pp. 181-184;
  the `TEN_FORN` row of UCBT is on p. 44 and the rule "nominal voltage between phases, when
  applicable" is item 2.2.6.14, p. 47. Codes 0 to 23 are **unchanged** from the 2022 edition
  used before (compared row by row, same volts and descriptions); codes 103 to 109 were added.
  That earlier copy was called "revision 2" in this repository; the current revision table lists
  the 2022 act (Despacho 3.935/2021, 2022-01-02) as revision 1, so the earlier "revision 2"
  label is likely wrong.
  Not done: codes 24 to 102 exist in the manual but were **not** compared row by row and are
  not in the table; code 110 (161 kV) appears only in an ANEEL SQL script of the same archive,
  not in the manual, and is **not** added (the script also calls code 0 "Nao Aplicavel", the
  manual "Nao informado").
* **Type is inferred.** Annex I (UCBT, item 2.2.6.14) says `TEN_FORN` is the nominal voltage
  between phases when applicable and between phase and neutral otherwise; the manual does not
  define "when applicable", and `TTEN` has no line-line / phase-neutral attribute, so a code
  has no fixed type. For example, 220 V (code 10) is line-line at 220/127 V and phase-neutral
  at 380/220 V. The check accepts a consumer when the volts of its code equal either voltage
  of the system (codes 15 or 10 at 380/220 V, 10 or 6 at 220/127 V); it does not classify the
  consumer.
* **Other codes are a genuine mismatch for these systems.** Code 22 means 1 kV, 14 means 254 V,
  and so on: a 380/220 V or 220/127 V network whose consumers carry them is reported as
  `CONSUMER_VOLTAGE_CODE_MISMATCH`, as is a code missing from the table. Whether a distributor
  fills the field with a placeholder is unverified. The manual defines code 22 as 1 kV and
  states no restriction. The owner saw code 22 under 0.22 kV transformers in one local V11
  release (files not committed); whether that is a real 1 kV supply or an entry error is
  **unverified**, and only the per-distributor cross-tab below can show it.
* **Owner check.** The layers of a release (does it ship a `TTEN` table?) can be listed with
  `pyogrio.list_layers(path)`, and a table read with
  `pyogrio.read_dataframe(path, layer="TTEN", read_geometry=False)`. A cross-tab of
  `UNTRMT.TEN_LIN_SE` and `UCBT_tab.TEN_FORN` per `FAS_CON` shows the type per release. The
  effect on which real candidates now pass is not known until the shortlist is rerun.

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
| `CONSUMER_VOLTAGE_CODE_MISMATCH` | warning | consumer `TEN_FORN` whose volts (code table below) are neither the line-line nor the phase-neutral voltage of the system, or whose code is not in the table; the message lists the offending codes with their volts |
| `PHASE_SHARE`, `BALANCED_EQUIVALENT` | info, warning | phase counts and the limitation text above |
| `ZERO_LOAD_CONSUMER` | warning | consumers with no energy in any month (zero, negative or blank), left out |
| `MISSING_PHASE_CODE` | warning | branches or consumers in the network with an empty `FAS_CON`; three phases assumed |
| `UNDECODED_RATING_CODE` | error | `UNTRMT.POT_NOM` blank or not a number (a domain code); the build raises `BdgdBuildError`, whose `report` carries the issue |

The build is deterministic: rows are sorted before use, so the same data in any row order
gives the same network and report. Tests use a tiny synthetic fixture generated in the
test (`tests/_bdgd_fixtures.py`, CSV, Parquet or an OpenFileGDB written with `pyogrio`
alone); the `.gdb` tests are skipped when `pyogrio` is not installed
(`pip install -e "simulator[bdgd]"`).

## Selection of the Brazilian feeders

**Status: ADOPTED.** This rule is the selection rule of checklist item A8b from the commit that adds this text, and the owner records it in the deviation log as DEV-21. The shortlist was produced with `--feeders 4 --min-per-class 2 --diversity-by distributor --mv-kv 13.8` and the default admission thresholds below; where a column or an option is still labelled DRAFT, that label names the default value of the tool and is not a pending decision. No BDGD data is in the repository: the tool below runs on the owner machine and writes manifests only.

**The rule.** A feeder is the LV network behind one distribution transformer (`gridsense-bdgd build`).
Candidates are evaluated per distributor; the shortlist must satisfy all of:

1. **Single-transformer LV networks.** The transformer id is unique in `UNTRMT`, and none of its LV segments
   shares a node with a segment of another transformer (a shared node would couple two networks that the
   converter treats as one).
2. **At least 3 feeders**, from **at least 2 distributors** (or, with `--diversity-by region`, 2 regions: a
   region is a label the owner puts in the sources file, not a BDGD field).
3. **Pairwise different transformer ratings** (`UNTRMT.POT_NOM`, kVA) among the selected feeders.
4. **Every selected feeder is admitted** by the thresholds below; each threshold reads one field of the
   quality report or of the build counts, and is a command-line parameter of `scripts/bdgd_shortlist.py`.

<!-- trace: parameters -->

| criterion (name in the manifest) | quality-report field | admitted when | DRAFT default | CLI parameter |
|---|---|---|---|---|
| `build_ok` | `build_lv_network` returns | no `BdgdBuildError` (unusable conductor data, voltage mismatch, no consumer, no convergence ...) | - | - |
| `no_error_issue` | `quality.has_errors` | false (e.g. no `RAMLIG` layer) | - | - |
| `voltage_level_supported` | `stats.voltage_level` | not `None` (380/220 V or 220/127 V; no table is guessed for others) | - | `--lv-kv` |
| `min_consumers` | `stats.consumers_with_energy` | at least the value | 30 | `--min-consumers` |
| `max_dropped_load_share` | `counts.dropped_load_share` | at most the value | 0.02 | `--max-dropped-load-share` |
| `max_island_share` | `ISLAND_NODES`: `counts.disconnected_nodes_removed` / (`lv_buses` + removed) | at most the value | 0.10 | `--max-island-share` |
| `max_loops` | `counts.independent_loops` | at most the value (0 = radial) | 0 | `--max-loops` |
| `max_zero_length_share` | `ZERO_LENGTH_SEGMENT` count / `counts.lines` | at most the value | 0.05 | `--max-zero-length-share` |
| `max_voltage_mismatch_share` | `CONSUMER_VOLTAGE_CODE_MISMATCH` count / `counts.loads` | at most the value | 0.05 | `--max-voltage-mismatch-share` |
| `max_missing_geometry_share` | `MISSING_GEOMETRY` count / (`counts.lines` + 1) | at most the value; a CSV/Parquet export cannot be checked (`GEOMETRY_NOT_CHECKED`) and passes, so read the `.gdb` where possible | 0.05 | `--max-missing-geometry-share` |
| `single_transformer` | `UNTRMT` and `SSDBT` tables (not a report field) | rule 1 above | - | - |

**Ranking of the admitted candidates** (rank 1 is best), by this tuple, ascending: not (consumers at least
`--preferred-consumers`, DRAFT default 100: larger networks first); number of `warning` or `error` issues in the
report; `counts.dropped_load_share`; most consumers first; then **distributor, then transformer id (`COD_ID`), then
source label**. There is no randomness: the same input gives the same bytes. The 100-consumer preference is a
proposal with no regulatory source.

**Selection.** Only the best candidate of each (source, rating) pair can matter for rules 2 and 3, so the tool
takes those representatives in rank order and returns the first set of `--feeders` (DRAFT default 3) with
different ratings that spans `--min-groups` (default 2) distributors. When no set exists it exits with code 1 and
says which condition failed (too few admitted candidates, too few ratings, too few distributors): it never
relaxes a threshold by itself. To bound the work it builds at most `--per-rating` (default 5) candidates per
distributor and rating, those with the most consumers first, among transformers with at least `--min-consumers`
consumers.

**Excluded, and why.**

- A transformer whose network does not build (unusable conductor data, `TEN_LIN_SE` not matching `--lv-kv`, no
  consumer with energy, a power flow that does not converge at nominal load): there is nothing to study.
- Networks with errors in the report, an unsupported voltage level, a material share of the load not attached to
  the network, a large disconnected part, loops, or many consumers with a voltage code the system does not expect:
  the converted network would not represent the feeder, so a capacity computed on it would not be comparable.
- Networks that share nodes with another transformer, or whose id is duplicated: they are not single-transformer.
- Networks with few consumers: too small to be a feeder rather than a service line.
- Not excluded, but visible in the counters: networks with the transformer impedance taken from `EQTRMT`
  (`TRANSFORMER_IMPEDANCE_FROM_EQUIPMENT`; the `EQTRMT` values looked like catalogue defaults in the one release
  inspected), so they are recorded, not used to exclude.

**What it writes.** `scripts/bdgd_shortlist.py --sources <file>` reads one source per distributor (a directory of
CSV/Parquet layers, a `.gdb` or a `.gpkg`, through the same reader as `gridsense-bdgd`), builds the candidates in
memory and writes under `data-manifests/` (or `--out`) only: `shortlist.json` (sources, thresholds, every evaluated
candidate with rank, pass/fail per criterion, quality counters and issue codes, the selection or the reasons for
none) and `feeders/<source>__<id>.json` for each selected feeder. A source record has the label, distributor,
region, edition, the date given by the owner (ISO, the position date of the release), and the SHA-256: of the
bytes for a file; for a directory such as a `.gdb`, over the files in the order of their sorted relative POSIX
paths, each contributing its relative path (UTF-8), a zero byte, its content and a zero byte. No coordinate, load,
energy, customer name or conductor and transformer parameter is written; see `data-manifests/README.md`. The
quality report stored for a feeder keeps only the code, severity and count of each issue, because the issue texts
can quote values.

```
python scripts/bdgd_shortlist.py --sources data/raw/bdgd_sources.json --mv-kv 13.8 --load-factor 0.45 \
    --vk-percent 4.5 --lv-kv 0.38
```

A sources file is a JSON list of `{label, distributor, edition, date, path}` (optional `region`, `mv_kv`,
`lv_kv`, `schema`). The load factor, `vk` and the primary voltage are build inputs, as in `gridsense-bdgd build`;
the load factor also weights `dropped_load_share`, which is a share of the peak load. Exit code 0: a valid
shortlist; 1: none exists; 2: bad input.

### Minimum feeders per voltage class (`--min-per-class`, DRAFT)

Like everything in this section this is a proposal, not a decision: it is part of the DRAFT rule and the owner
commits it, or not, in their own commit. The real releases mix secondary voltages, so a shortlist can end up with
every feeder on one of them. `--min-per-class N` asks for at least N selected feeders in each class.

- **Class.** The class of a feeder is the `lv_kv` resolved for its source by the logic above (sources file, then
  `--lv-kv`, then `--assume-lv-kv`), the value written in `sources[].lv_kv`. A refused source has no class and no
  candidates. Every non-refused source counts, so a class whose candidates are all excluded, or whose source has
  no candidate at all, is still a class and is named when it cannot be met.
- **Default.** N is 0, which switches the option off: `shortlist.json` and every `feeders/*.json` are
  byte-identical to the output of a run without the option (a test pins the SHA-256 of the files of the code
  before the option). With N at least 1 the manifests gain keys, and only then: `min_per_class` in
  `shortlist.json` (`minimum`, `met`, and `classes`, sorted by kV, each with `lv_kv`, `admitted`, `selected` and
  `met`), `lv_kv` in each entry of `selected`, and `min_per_class` (`minimum`, `lv_kv`) in each feeder manifest.
  Counts come from the admitted candidates and from the selected list. `met` is true only for a valid shortlist
  in which every class has at least N selected feeders.
- **Selection.** The quota is one more constraint of the search described under Selection, not a patch on its
  result. Rules 2 and 3 (pairwise different ratings, `--min-groups` distributors or regions) and the size
  `--feeders` stay in force; among the sets that satisfy all of them and hold at least N feeders of every
  class, the tool returns the first one in rank order (the lexicographically smallest list of ranks). That set
  can leave out a better ranked feeder to make room for a class, and it need not contain the best ranked feeder
  of each class. `--feeders` is never enlarged.
- **When it cannot be met** the exit code is 1, the status is the existing `no_valid_shortlist` (no new status),
  nothing is selected, no `feeders/` file is written, and `reasons` and stderr say why, naming the class by its
  kV: a class has fewer than N admitted candidates (the reason gives how many it has, possibly 0); N times the
  number of classes exceeds `--feeders` (the reason lists the classes and both sizes); or each condition can be
  met alone but not together with rules 2 and 3 (a generic reason). `min_per_class.met` is then false.
- **Bad input.** A negative N, or one that is not an integer, exits with code 2, like the other bad options.
- The option does not change which candidates are built, admitted or ranked.

### Voltage class of each source (`lv_kv`)

**What `lv_kv` means.** `lv_kv` is the line-line secondary voltage, in kV, of the system the network of a
source is screened as: 0.38 for 380/220 V, 0.22 for 220/127 V (the two systems of the section "Voltage levels
and PRODIST bands"). It selects the PRODIST table, the `TEN_FORN` codes a consumer may carry and the
`TEN_LIN_SE` the transformer must match. It is a property of the source, and the tool no longer defaults it to
0.38 kV.

**Why it exists.** The owner observed transformer secondary voltages of 0.22, 0.23, 0.254, 0.38 and 0.44 kV in
four local V11 releases (2025-12-31) whose files are not committed; these figures are not reproducible from the
repository. Screening 220/127 V networks as 380/220 V produced consumer `TEN_FORN` code mismatches
(`CONSUMER_VOLTAGE_CODE_MISMATCH`) that were not defects of the networks: the consumers carried the codes of
their own system. A silent default turned a property of the data into a spurious quality failure.

**Where the value comes from.** For each source, in this order:

1. `lv_kv` in the sources file (`lv_kv_source` = `"sources_file"`);
2. `--lv-kv` on the command line (`"cli"`);
3. `--assume-lv-kv X` (`"assumed"`): the value is used and recorded as assumed, so a reader of
   `shortlist.json` can see that nobody stated it;
4. otherwise the source is **refused and not ranked** (`"none"`), and the reason (what to pass) is in
   `sources[].refusal` and in the top-level `refused_sources` list of `shortlist.json` (always present, one
   `{label, reason}` item per refused source, empty when none), and is printed to stderr. `status` is only `"ok"`
   or `"no_valid_shortlist"`; a refusal alone does not change it, so a shortlist can be `"ok"` with sources in
   `refused_sources`. When no shortlist results, the refusal reasons also come first in `reasons`.

**What the tool measures.** For each source it reads the secondary voltage of the transformers
(`UNTRMT.TEN_LIN_SE`, kV) and writes into the source entry of `shortlist.json`: `dominant_secondary_kv` (the
most frequent value), `dominant_secondary_share` (the share of transformers at that value),
`transformers_read` (how many transformers it read) and `lv_kv_source`. The dominant voltage is a **screening
aid**, not a classification: a source can have several secondary voltages, and the dominant one says nothing
about the transformer of a particular candidate. The build still compares each transformer with the `lv_kv` in
force and stops when they disagree.

**What is supported, and how well.** The builder supports only 380/220 V and 220/127 V; a source at any other
voltage (254/127, 440/220 V, ...) is reported as `VOLTAGE_LEVEL_UNSUPPORTED` and fails `voltage_level_supported`.
The `TEN_FORN` codes accepted at 220/127 V (6 and 10) are verified only against the `TTEN` domain table of the
manual revision 5 (2026-03-01) and by the observed releases (6 and 10); the criterion tables for 127 V
(`protocol/criteria/prodist_m8_127v.json`) are still **unvalidated**.

**A shortlist that mixes systems.** When the selected feeders include both 380/220 V and 220/127 V networks, the
selection rule needs an explicit statement. The owner makes it when committing the rule: either **one system
only**, or **both, with a stated reason**. The tool does not decide this; it records the voltage class of each
source and ranks what it is given.

## Time series

BDGD has no measured load series. For QSTS use a series built with
`gridsense-data build-series` (Phase 7): INMET irradiance for the site, and a load
dataset whose transfer to the feeder is an explicit, documented assumption.
`gridsense-bdgd series` (below) builds the alternative for a BDGD feeder: a load
series from the typical curves of `CRVCRG`, written in the same file format, with
the PV column taken from a series file built as above.

### QSTS series from typical curves

```bash
gridsense-bdgd series data/raw/bdgd --transformer 123456 --mv-kv 13.8 --lv-kv 0.38 \
    --load-factor 0.45 --vk-percent 4.5 \
    --day-type <TIP_DIA value> --pv-from data/series/pv_96.parquet \
    --out data/series/br_feeder_a_typical.parquet [--flat-without-curve]
python scripts/run_hosting_capacity_study.py --network br_feeder_a \
    --network-file data/networks/br_feeder_a.json \
    --methods qsts --qsts-series data/series/br_feeder_a_typical.parquet
```

The network options are those of `gridsense-bdgd build` and must be the same ones, so the loads of the series
are the loads of the network (same consumers, same order: `net.load`). `--day-type` has no default; an unknown
value is refused and the values of `TIP_DIA` found in the source are listed. `--pv-from` is a series file with
96 steps per day (`gridsense-data build-series --steps-per-day 96`); it supplies the PV column, the calendar
and the number of days.

**Format.** The file read by `--qsts-series` is the Phase 7 series: a Parquet file with `local_time`,
`load_mult` and `pv_mult` and an embedded manifest with SHA-256 checks
(`gridsense_sim.datasets.series.load_series`). It holds **one aggregate load multiplier** applied to every load of
the network, not one column per load. The tool therefore writes `load_mult(t) = sum_i nominal_i u_i(t) / sum_i
nominal_i` (the nominal-load-weighted mean of the consumer series, 96 steps of 15 min repeated for each day of
the PV series). The per-consumer matrix `u_i(t)` (96 rows, one column per load in the order of `net.load`) is
written next to it as `<stem>.per_load.parquet`; **the study script does not read it yet** (its per-load path,
`--qsts-network-profiles`, is for SimBench networks only), so a run with `--qsts-series` uses the aggregate.
The manifest records the day type, the counts below, the build options, the scaling rule and the assumptions.

**Scaling.** For consumer `i` with annual energy `E_i` (the energy the loader reads: monthly `ENE_xx`, months
without a value filled with the mean of the others) and typical curve `POT_1..POT_96` of the chosen day type:

- `mean_i = E_i / 8760 h`;
- `nominal_i = mean_i / lf_i`, which is the nominal load (= peak) of the loader, with `lf_i` the load factor it
  used: mean / peak of the consumer's curve over **all** day types, or `--load-factor` for a consumer without a curve;
- `u_i(t) = lf_i * POT_t / mean(POT)` in per unit of `nominal_i`, so that `P_i(t) = nominal_i * u_i(t)` has mean
  `mean_i` over the day: the energy is exact;
- the peak is not forced: the peak of `u_i` is `lf_i * max(POT) / mean(POT)` of the chosen day. It equals 1
  only when the chosen day carries the peak of all day types and has the average mean; it is above 1 when the
  chosen day has a higher peak-to-mean ratio than the average of the day types of that curve. The number of
  consumers above 1 is reported (`consumers_peak_above_nominal`).

**Counts reported** (stdout and manifest, counts only): consumers of the transformer, consumers in the series,
with a curve, without a curve (flat), without any curve in the layer, dropped for zero energy, dropped because
their node is not in the connected network, and with a peak above the nominal load.

**Refusals.** The tool stops, and writes nothing, on: an unknown day type; a source without `CRVCRG`; a consumer
without a curve for the day type (unless `--flat-without-curve`, which gives it a flat series at its load factor,
i.e. its mean demand, and is recorded in the manifest); and, for the curves the feeder uses on the chosen day
type only, a duplicate (`COD_ID`, `TIP_DIA`) record, a blank or non-numeric `POT_xx`, a negative value, or a curve
that is zero in every quarter hour. A missing `POT_xx` column or a PV series that is not 96 steps per day is also
refused. Nothing is filled or defaulted silently.

**Assumptions (all of them).**

1. The curves are typologies of a customer class, not measurements of the consumer; two consumers with the same
   curve code get the same shape.
2. One day type for the whole horizon: no seasonality and no weekday / weekend / holiday mix. Run the tool once
   per day type to compare them.
3. Energy is annual (mean of the monthly values times 12); the monthly profile and the month-to-month
   variation are ignored.
4. The 96-step day is repeated unchanged for every day of the PV series; there is no day-to-day variation.
5. `POT_xx` is used as a shape only (divided by its own mean), so its unit cancels. Its definition and unit
   (power, per-unit of a peak, or energy per quarter hour) are **unverified** (`schema.py` marks them so);
   any reading proportional to the mean demand in the quarter hour gives the same series.
6. Quarter hour 1 is assumed to start at 00:00 local time and the 96 values to run in order through the day;
   **unverified**, and the day is aligned with the clock of the PV series file by position. Check it
   against your release before reading the timing of the peak.
7. The nominal load and the load factor follow the loader (peak convention above); the aggregate is exact only
   for the sum of the per-consumer series. Because a single multiplier is applied to every load, every load gets the
   same relative shape, so the diversity between consumers is lost in a `--qsts-series` run; the per-load matrix
   (`<stem>.per_load.parquet`) is the only place the diversity survives and the study does not read it yet.
8. Consumers without a curve for the day type are refused, or flat at their load factor with
   `--flat-without-curve`; the flat series has no daily shape, so it dilutes the aggregate shape.
9. Consumers the loader leaves out (zero energy, node not in the connected network) carry no load in the
   series, as in the network; the counts are reported.
10. The same multiplier applies to P and Q (the loader's power factor); PV self-consumption, voltage dependence
    of the load and demand response are not modelled; there is no random component, so the output is
    deterministic.
11. The balanced-model limitation of the loader applies unchanged.
12. The tool was only exercised on the synthetic fixture; it has not been run on real BDGD data.

**Limit.** A result obtained with this series is a **typical-curve sensitivity case**: it shows what the study
gives when every consumer follows the typical shape of its class. It is not a validation against measured load,
and no claim about a real feeder's QSTS hosting capacity rests on it alone. Compare it with the snapshot run of the same
feeder at the loader's nominal (peak) load before reading anything into the
difference.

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

## Licence, attribution and data policy

This section records what was found about the terms of the BDGD and the policy the project
derives from it. The policy and the interpretation are the project's own; they are not legal
advice. Every source below was read on 2026-12-07.

### Licence

The BDGD dataset page on the ANEEL open-data portal names the **Open Data Commons Open
Database License (ODbL) 1.0**, and the portal's API reports it as the licence identifier
`odc-odbl`. The pages read were
<https://dadosabertos.aneel.gov.br/dataset/base-de-dados-geografica-da-distribuidora-bdgd>,
its API record
<https://dadosabertos.aneel.gov.br/api/3/action/package_show?id=base-de-dados-geografica-da-distribuidora-bdgd>,
the portal home page <https://dadosabertos.aneel.gov.br/> and the licence text
<https://opendatacommons.org/licenses/odbl/1-0/>.

- The dataset page lists the author as STD/ANEEL and the maintainer as CEGDI/ANEEL, with
  the portal as source. It has no terms-of-use text and no attribution wording of its own.
- The portal home page states a general principle: open data are available under an open
  licence, "desde que creditada a autoria ou a fonte" (as long as the authorship or the
  source is credited; portal home page).
- The dataset page was created on 2026-05-27, last updated on 2026-09-01, and is updated
  annually. The per-distributor files sit in a separate repository the page links to; see
  the open points.
- ODbL permits commercial use and derivative works. The duties that matter here are the
  notice for a produced work (section 4.3) and share-alike for a derivative database that
  is publicly used (section 4.4); the licence text defines both.

### Attribution notice

ANEEL publishes no mandatory attribution string for the BDGD. The notice below is the
project's own wording, adapted from the example notice in the licence's notice duty and from
the portal's "credit the author or source" principle:

> Contains information from the Base de Dados Geografica da Distribuidora (BDGD), ANEEL
> (STD/ANEEL), <https://dadosabertos.aneel.gov.br/dataset/base-de-dados-geografica-da-distribuidora-bdgd>,
> made available under the Open Database License (ODbL), <https://opendatacommons.org/licenses/odbl/1-0/>.

Add the distributor, the BDGD reference date and the edition used. Where it must appear:

- the README data section, once the Brazilian feeders are used;
- every report, table or figure that shows values derived from the BDGD (capacity values,
  curves, rankings, quality counts of a named release), as a caption or footnote with the
  hyperlinks where the medium allows;
- the dissertation, next to the same results. A bare bibliography entry is not assumed to be
  enough for a produced work shown in a figure or a tool output.

### Data policy

- **Never committed:** BDGD data (geodatabases, layer exports, tables), extracted feeder
  network files (pandapower JSON, OpenDSS cases, node, line or load tables) and vendor or
  regulatory PDFs (the BDGD manual, PRODIST modules). They stay under the git-ignored `data/`
  on the owner's machine.
- **Committed:** manifests only: source, edition, date, SHA-256, identifiers, selection
  results and quality counts, with no data values (see `data-manifests/README.md` and
  `scripts/bdgd_shortlist.py`), plus derived results. Capacity values and figures are
  produced works under the licence: they need the notice above, and no share-alike.
- **Code:** the converter and the shortlist script contain no BDGD contents and stay under
  the repository's code licence.

Interpretation, not legal advice: a feeder-level network file extracted from the BDGD and
published would likely be a derivative database under ODbL, which would have to be offered
under ODbL or a compatible licence. That clashes with the repository's code licence, so such
files are not published. A reader rebuilds the network from the public data with the
manifest and the converter. Internal use inside an organisation is, by the licence text, not
a public use.

### Open points (pending, owner-verifiable)

1. **Hub item pages and per-distributor terms were not read.** The per-distributor files are
   in an ArcGIS Hub repository whose pages need JavaScript and returned no licence text, so
   it is unverified that every file carries the same licence, and older editions may carry
   different metadata. To close: open the Hub BDGD item pages
   (<https://dadosabertos-aneel.opendata.arcgis.com/search?tags=distribuicao>) in a browser
   and note any licence or terms-of-use panel.
2. **The BDGD manual was not searched for licence terms, and PRODIST Module 10 was not read.**
   The manual was read for the `TTEN` domain (revision 5) only. To close: search the manual and
   Module 10 for licence, ODbL and anonymisation.
3. **No ANEEL regulation text published together with the licence was found, and the legal
   instruments the portal cites were not read** (Decreto 8.777/2016, CGINDA Resolucao 3/2017,
   CGU Instrucao Normativa 47/2025, and the open-data plan cited on the home page). To close:
   download them if the dissertation needs a legal citation.
4. **Whether one feeder is a substantial part of a distributor's database is a legal
   judgement.** The project treats any feeder-level case file as a derivative database. To
   close: obtain a legal opinion.
5. **Anonymisation or personal-data statements are unverified.** ODbL covers the database; the
   dataset page does not say under which terms the individual contents are released, nor
   address consumer-unit registers and the data-protection law. To close: check the manual
   and Module 10 (point 2) before publishing any customer-level derived table.

A further way to close points 1 to 3 is an information request to ANEEL (Fala.BR) asking
whether attribution wording is prescribed and which terms apply to the per-distributor files.
