# Duration criteria as data

The study runner accepts voltage-quality criteria defined in JSON, so a new
regulation does not need a code change:

```
python scripts/run_hosting_capacity_study.py ... \
    --qsts-criterion-file protocol/criteria/prodist_m8_127v.json \
    --qsts-criterion prodist_m8_drp_drc_127v
```

Fields are those of `gridsense_sim.hosting_capacity.duration.DurationCriterion`
(band edges in per unit of nominal voltage, allowed fractions of the window's
readings, reading length, window length). A file may hold one criterion or a
list. A name that is already registered with different numbers is rejected:
results cite a criterion by name, so a name must always mean the same numbers.

| file | criterion | status |
|---|---|---|
| `prodist_m8_127v.json` | PRODIST Module 8, Annex 8.A Table 4, 220/127 V system, phase-neutral column (127 V base) | `to_verify: false`: read in the ANEEL file of Module 8 v13 (REN 956/2021; Internet Archive snapshot 2025-09-24); v14 (REN 1.137/2025) not read, inferred unchanged; column label inferred from the nominal designation |
| `prodist_m8_380v.json` | PRODIST Module 8, Annex 8.A Table 5, 380/220 V system, line-line column (380 V base) | `to_verify: false`: same evidence as above |

Each Annex 8.A column is its own criterion, because the same numbers sit on different bases:
the built-in `prodist_m8_drp_drc` (202-231 V on a 220 V base) is both the line-line column of the
220/127 V table and the phase-neutral column of the 380/220 V table (on a 380 V bus the
per-unit scale is `V_LL / 380`, so use `prodist_m8_380v.json` there: the 220 V base would
read 350, 331, 403 and 399 V as 348.9, 329.9, 402.5 and 399.0 V, i.e. -0.31 %, -0.33 %,
-0.14 % and 0 %). The edges changed between
Module 8 revisions (the 2012 text had 201-231 V / 116-133 V and 348-396 V), so every file pins the
revision it encodes in `reference` and `verification`.

The built-in criteria (`prodist_m8_drp_drc` on the 220 V base, `en50160_weekly`,
`prodist_m8_zero_tolerance`) live in `duration.py`. `prodist_m8_drp_drc` is `to_verify: false` on
the same evidence; `prodist_m8_zero_tolerance` has the same band with a zero allowance, which is a
project reference arm and not a regulatory criterion; `en50160_weekly` stays `to_verify: true`
because its source is a secondary vendor technical sheet (TSE006 rev 2.1, Oct 1997) on the 1994
edition of EN 50160 and the standard itself (current edition EN 50160:2010+A3:2019) was NOT read. The
`en50160_envelope` voltage framework (0.90-1.10 pu) is in the same state (`to_verify=True`).

Inequality convention (Annex 8.A, read in the text): adequate band inclusive at both ends,
precarious band inclusive at its outer edge, critical strict. The search code applies it with a
numerical tolerance of 1e-6 pu. Departures of the duration criterion from the text (worst-bus
count, every 168 h window must comply, baseline relief, no purged intervals) are listed in the
`DurationCriterion` docstring.

## Verification status

A criterion stays `to_verify: true` until every number has been read in the
primary source (the regulation, in the revision in force). `verification` says
what has been checked so far, against which document and when; both fields are
stored with every result (`criterion_spec`).

```
python scripts/run_protocol.py --list                          # names the criteria still to verify
python scripts/run_protocol.py --require-verified-criteria     # refuses to run while any is left
python scripts/run_hosting_capacity_study.py ... --require-verified-criterion
```

To clear the flag: read the table in the regulation, set `to_verify` to
`false` and write the document, table and date in `verification`. For a
built-in criterion that is an edit of `duration.py`, which changes the commit
recorded with every later result.
