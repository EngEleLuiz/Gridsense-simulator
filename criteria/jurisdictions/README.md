# Criteria by jurisdiction (data mirrors)

One JSON file per criterion set, versioned in the repository. They are **data mirrors**: the built-in
objects in `simulator/gridsense_sim/hosting_capacity/limits.py` (`FRAMEWORKS`, `PRODIST_M8_BT_BY_NOMINAL`) and
`duration.py` (`DURATION_CRITERIA`) and the files in `protocol/criteria/` stay the executable source.
**One module of the simulator reads one of these files:** `simulator/gridsense_sim/benchmark_panel.py` takes
`adequate_lo_pu` and `adequate_hi_pu` of `prodist_m8.json` as the band of the extra PRODIST Module 8 arm that the
Brazilian networks of the protocol v7 panel get (`extra_arms`). A deterministic run of that arm applies the band; a
weekly run applies the built-in duration criterion named by the arm, not this file. No other key and no other file
here is read by the simulator, and a change of those two numbers changes what that arm executes. Their job is to state, in one place and in a form a
reviewer can diff, which numbers each jurisdiction's criterion uses, how far it has been read, and what is
still open. `simulator/tests/test_criteria_jurisdictions.py` checks every file against the built-ins and the
protocol files, so a number cannot drift in one place only.

Regulation values are data with a source and a `to_verify` flag: do not guess them, and do not clear a flag
without reading the text.

<!-- trace: parameters -->

| file | jurisdiction | status |
|---|---|---|
| `prodist_m8.json` | Brazil, ANEEL PRODIST Module 8 (low voltage), Annex 8.A Tables 4 and 5 | `verified-in-text` (Module 8 v13 read; v14 not read) |
| `en50160_weekly.json` | EU, EN 50160 weekly statistical criterion | `provisional-to_verify` (standard not read) |
| `ansi_c84_range_a.json` | US, ANSI C84.1 Range A | `provisional-to_verify` (standard not read) |

## Families

Three families of criterion exist, and only the first has files here.

1. **Voltage band with tolerance share** (this schema): an absolute band around nominal voltage, with the
   share of readings in a window allowed outside it. PRODIST DRP and DRC, EN 50160 weekly and ANSI Range A
   (zero share, instantaneous) are all instances.
2. **Rise-limit family**: limits on the voltage change a connection causes. Design note below; no files, no code.
3. **Thermal limits** (line and transformer loading): not a jurisdiction file. The 100 % limits in `limits.py`
   are engineering assumptions with no regulatory source found (see `docs/REGULATORY_MAP.md`).

## Schema (version 1, family "voltage band with tolerance share")

Keys that have the same meaning as in `protocol/criteria/*.json` keep their names; they are the fields of
`DurationCriterion`.

| key | type | meaning |
|---|---|---|
| `schema_version` | int | 1 |
| `id` | string | equals the file name without `.json`; unique |
| `jurisdiction` | string | country or region and document |
| `status` | string | one of the status values below |
| `family` | string | `voltage band with tolerance share` |
| `provisional` | bool | true exactly when the status is `provisional-to_verify` |
| `notes` | list of strings | caveats, differences with the built-ins, open questions |
| `adequate_lo_pu`, `adequate_hi_pu` | number | adequate band, per unit of nominal voltage |
| `critical_lo_pu`, `critical_hi_pu` | number, optional | beyond these a reading is critical; equal to the adequate edge when there is no precarious band. Absent when the source stores the adequate band only |
| `upper_precarious_max`, `upper_critical_max`, `lower_precarious_max`, `lower_critical_max` | number in [0, 1] | allowed share of the window's readings in each band |
| `thermal_max` | number in [0, 1] | allowed share with a PV-attributable overload (0 = instantaneous) |
| `reading_minutes`, `window_days` | int, or both null | reading length and window length; null for an instantaneous criterion |
| `reference` | string | the document the numbers come from |
| `to_verify` | bool | true until every number has been read in the primary source |
| `verification` | string | what was read, where and when; what was not read |
| `nominal_pairs` | list, optional | per nominal-voltage pair, the two Annex 8.A columns (`line_line`, `phase_neutral`) with their base voltage, edges in volts and in per unit |

Per-pair edges are stored with their own base voltage because the same volts sit on different bases (for
example 202 to 231 V is the line-line column on a 220 V base and the phase-neutral column of the 380/220 V
table). The mapping of the two columns to line-line and phase-neutral is inferred from the nominal designation,
not printed in the tables.

## Status vocabulary

- `verified-in-text`: every number was read in the primary source, in the revision named in `verification`.
  `to_verify` is false. Residual caveats (revisions not read, inferred column labels, rounded edges) are
  written in `verification` and `notes`; this status does not mean "nothing is left to check".
- `provisional-to_verify`: the numbers come from the owner or from a secondary source and the document has not
  been read. `provisional` is true and `to_verify` is true. A result that cites such a set must say so.
- `not-read`: a value is stated (for example by the owner) but the document has not been opened and no file
  exists yet. Used in `docs/REGULATORY_MAP.md` and in the design note below, not for a JSON file.

A file may claim `to_verify: false` only when the built-in it mirrors does.

## Adding a jurisdiction

1. Read the document. If you cannot, the file is `provisional-to_verify` with `to_verify: true`: say so in
   `verification` and list what is unresolved in `notes`.
2. Copy `en50160_weekly.json`, set `id` to the file stem, fill the keys above, and keep every caveat in
   `notes`. ASCII only.
3. If a built-in exists (a `FRAMEWORKS` entry or a `DURATION_CRITERIA` entry), the test module compares the
   numbers against it; add the comparison and, for any difference, an explicit known-difference entry with the
   reason. Do not edit the built-ins or the protocol files in the same change.
4. Add a row to `docs/REGULATORY_MAP.md` with the same status value.

## Design note: rise-limit family (design only)

Some grid codes do not bound the absolute voltage a generator may produce. They bound the **change in voltage
caused by the connection**. Three limits of this kind are known to the owner:

- Germany, VDE-AR-N 4105: voltage change of at most 3 % in total (delta-u);
- Belgium, Synergrid C10/11: below 1 %;
- United Kingdom, ER P28: a step of +-3 %.

These three values are statements by the owner. **The documents have not been read** (status `not-read`) and the
source of each (edition, clause, voltage level, whether the limit is per generator or per network) is still
to be added. Nothing in the repository may rely on them yet.

Why this is a different family and cannot be expressed in the band schema: a band criterion is a function of
one voltage state (is this reading inside the band?), with a share of readings tolerated. A rise limit is a
function of a **pair** of states, with and without the generator, at the same point and time, and the result is
a difference. The same network can pass a rise limit while sitting outside any absolute band (a weak feeder
that is already high) and the reverse. The band schema has no field for the reference case, for the scope of
the change (one generator, the sum of all generators on a feeder, a step on connection or switching), or for
the basis of the percentage; adding them to the band schema would make most keys meaningless for a rise file.

Sketch of the data a rise-limit file would need (illustrative, not a schema in force, no file exists):

| field | meaning |
|---|---|
| `family` | `voltage rise limit` |
| `limit_value` and `limit_unit` | the numeric limit and its unit (percent of nominal) |
| `sign` | rise only, or symmetric step (+-) |
| `reference_case` | what the change is measured against: the same point and time without the generator, or the previous steady state |
| `scope` | what counts as the change: one installation, all connected generation, or a switching step; and the point of evaluation (point of common coupling, worst bus) |
| `basis` | nominal voltage, declared voltage or the voltage before connection |
| `voltage_level` | the level the limit applies to (low, medium) |
| `source`, `status`, `to_verify` | as in the band schema; `not-read` until the document is opened |

An evaluator for this family would run the network twice (with and without the generator) and compare, which
is a different code path from the band check; that is why the family is left as a design note.
