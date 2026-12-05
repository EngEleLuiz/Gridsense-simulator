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
| `prodist_m8_127v.json` | PRODIST Module 8, Annex 8.A Table 4, 220/127 V system, phase-neutral column (127 V base) | `to_verify`: edges agree with a state regulator's guide and with the REN 956/2021 text read through a third-party copy; ANEEL PDF and Module 8 v14 not read |
| `prodist_m8_380v.json` | PRODIST Module 8, Annex 8.A Table 5, 380/220 V system, line-line column (380 V base) | `to_verify`: read in the REN 956/2021 text through a third-party copy; ANEEL PDF and Module 8 v14 not read |

Each Annex 8.A column is its own criterion, because the same numbers sit on different bases:
the built-in `prodist_m8_drp_drc` (202-231 V on a 220 V base) is both the line-line column of the
220/127 V table and the phase-neutral column of the 380/220 V table (on a 380 V bus the
per-unit scale is `V_LL / 380`, so use `prodist_m8_380v.json` there: the 220 V base would
read 350, 331, 403 and 399 V as 348.9, 329.9, 402.5 and 399.0 V, i.e. -0.31 %, -0.33 %,
-0.14 % and 0 %). The edges changed between
Module 8 revisions (the 2012 text had 201-231 V / 116-133 V and 348-396 V), so every file pins the
revision it encodes in `reference` and `verification`.

The built-in criteria (`prodist_m8_drp_drc` on the 220 V base, `en50160_weekly`,
`prodist_m8_zero_tolerance`) live in `duration.py`.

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
