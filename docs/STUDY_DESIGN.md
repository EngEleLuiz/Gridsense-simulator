# Study design (Phase 7.2)

The goal is a controlled comparison of hosting-capacity methods. Rigor
comes from three rules: every method reads **identical inputs**; every
simplification of the data is **declared and measured**; variation in
the data is an **experimental factor**, never a confound.

## Site and data

| Item | Choice | Why |
|---|---|---|
| Site | London | Measured load and measured PV in the same city, clock and hemisphere |
| Load | Low Carbon London, 2013 (265 homes, 30 min) | Largest open measured residential panel |
| PV | `uk_pv` 5-minute product, 2018–2024 (systems within 10 km) | Measured output at the resolution a 10-min criterion needs |
| Network | CIGRE LV benchmark (`cigre_lv`) | Public, reproducible; declared limitation |
| Criterion (primary) | PRODIST Module 8 DRP/DRC, weekly 10-min readings | Brazilian regulatory criterion |

**The one transfer: year.** The two products do not overlap in time:
- LCL covers Nov 2011 – Feb 2014;
- `uk_pv` 5-min data start in 2018.

The load year is held fixed (2013) and projected onto each PV year:
- by month and day;
- moved by at most 3 days so **weekdays match** (`align_weekday`, default);
- with the season unchanged and the clock physical (same place).

Bank holidays are not aligned; that is a declared residual.

## Network panel (Phase 7.3)

| Network | Country | Kind |
|---|---|---|
| CIGRE LV | Europe | benchmark |
| Kerber rural, suburban | Germany | reference |
| SimBench rural 1, semi-urban 4, urban 6 | Germany | benchmark from real data |
| Schutterwald | Germany | real grid |

**E5, internal consistency.** The SimBench grids run with their own per-load profiles, so network and data come from one source and no transfer is needed. This complements the London case, which has a year transfer.

## Experiments

<!-- trace: parameters -->

| ID | Question | Factor varied | Held fixed |
|---|---|---|---|
| E1 | How much do method and criterion change the capacity? | Method × criterion (see below) | One series: 2013 load + one PV year |
| E2 | Is E1 robust to the weather year? | PV year 2018–2024 (7 replicates) | 2013 load, network, allocation |
| E3 | How much does hourly data misstate a 10-min criterion? | Series as measured vs `block_average(…, 60)` | Everything else |
| E4 | How much do the declared transfers matter? | Weekday alignment on/off; normalisation peak (×1.0 vs ×0.9) | Everything else |

E1 levels, all taking their operating point from the same series (`--critical-point-from-series`):

| Method | Criterion | Note |
|---|---|---|
| Deterministic | PRODIST adequate band | — |
| Stochastic | PRODIST adequate band | p10, n ≥ 60 |
| QSTS | `prodist_m8_zero_tolerance` | Equivalent to the legacy QSTS |
| QSTS | `prodist_m8_drp_drc` | Primary criterion |
| QSTS | `en50160_weekly` | Native criterion of the site |

**Structural results (hold by construction, tested):**
- QSTS(τ = 0) ≤ deterministic(series point);
- QSTS with a duration allowance ≥ QSTS(τ = 0).

The gaps therefore separate two effects: the cost of choosing the critical point by proxy, and the value of the duration allowance.

## Responses

- λ (installed capacity per unit of nominal load) and MW.
- Binding constraint.
- Per-week λ distribution (QSTS: min, p10, p50).
- Worst-bus DRP/DRC at the capacity.
- Baseline (no-PV) lower-side compliance.
- Power flows (cost).

## Threats to validity (declared)

<!-- trace: parameters -->

| Threat | Mitigation in the design |
|---|---|
| Load and PV years differ | Load year fixed, weather year replicated (E2); weekdays aligned (E4 measures it) |
| London load, not Brazilian | Explicit delimitation; sensitivity with other load sources is possible (SimBench, Ausgrid) |
| Benchmark network, balanced | Delimitation; per-bus diversity planned |
| Representativeness of the benchmark panel | The v2 to v5 panel is seven European benchmark networks (`cigre_lv`, `kerber_landnetz`, `kerber_vorstadt`, `simbench_lv_rural1`, `simbench_lv_semiurb4`, `simbench_lv_urban6`, `lv_schutterwald`), not a sample of Brazilian feeders and not drawn at random; one of them, `lv_schutterwald`, is a real grid. Explicit limit: a capacity or a ranking is a statement about these networks only, and there is no significance language for comparisons across them ([`HYPOTHESES.md`](HYPOTHESES.md), "What is not claimed"). Brazilian feeders are the separate H-BR hypotheses, frozen on 2026-12-06 before any protocol v6 run (DEV-18); no Brazilian result exists yet |
| Unbalance is not in the main case | The networks are balanced. The BDGD loader builds a balanced equivalent, which over-estimates capacity; Phase 7.4 measured this on the IEEE European LV feeder (unbalanced capacity about 20 % below the balanced equivalent, [`BDGD.md`](BDGD.md), "The balanced-model limitation"). Explicit limit: one feeder, an order of magnitude only (group B), not transferred to other networks and not applied as a correction |
| BDGD typological load curves | The `CRVCRG` curves are typologies, not measured profiles: BDGD has no measured load series ([`BDGD.md`](BDGD.md), "Time series"). They give the load factor of the nominal load when present, and `gridsense-bdgd series` can turn them into a QSTS series ([`BDGD.md`](BDGD.md), "QSTS series from typical curves"). Explicit limit: no Brazilian QSTS capacity is claimed from that series alone, and H-BR2 is dropped, not weakened, if no documented series exists ([`HYPOTHESES.md`](HYPOTHESES.md)) |
| Load profile (typical curves, one day type) | A series built from `CRVCRG` is the typical shape of a customer class scaled by each consumer's annual energy, not a measurement of the consumer: one day type (no seasonality, no weekday / weekend mix), no monthly profile, one day repeated, the same shape for every consumer of a class, and the unit and time axis of `POT_xx` unverified. A result on it is a typical-curve sensitivity case, not a validation against measured load. Mitigation: every assumption is listed in [`BDGD.md`](BDGD.md) and in the series manifest, the counts (with a curve, without, dropped, peak above the nominal load) are reported with each series, consumers without a curve are refused unless a flat series is asked for, and the result is compared with the snapshot run at the loader's nominal (peak) load |
| PV fleet of ~10 km, not one feeder | Fleet average is smoother than a single roof; noted |
| PRODIST band edges | Read in the ANEEL file of Module 8 v13 (REN 956/2021, Annex 8.A; Internet Archive snapshot 2025-09-24), `to_verify: false`; v14 (REN 1.137/2025) not read, inferred unchanged. Only `en50160_weekly` stays `to_verify` (EN 50160 not read); `--require-verified-criteria` refuses to run on it |
| Tap fixed (C8) | MV/LV distribution transformers usually have off-load taps (to confirm); protocol v3, group H, measures the dependence on the source voltage |
| PV at unity power factor | Protocol v3, group G (0.95, 0.92 inductive) |
| 10-minute criterion on 15-minute data (main case) | Recorded per result; bias curve measured on 5-minute London data (protocol v3, group I) |
| Adoption model of the stochastic method | Protocol v3, group J (low and high adoption ranges, 200 scenarios) |
| One power-flow engine | Cross-check against OpenDSS, [`VALIDATION.md`](VALIDATION.md); not covered: `lv_schutterwald`, three-phase |
| One capacity = one week of one year | Weekly distribution, gap to the second-lowest week and a block-bootstrap interval for p10 in the report; between-year variability is not measured |
| Conclusions chosen after the results | The rules are **post hoc**, not written first: [`HYPOTHESES.md`](HYPOTHESES.md) froze H1 to H5 and the v3 sensitivity rules on 2026-12-05, after the v2 and v3 results had been seen (DEV-04), and the qualification rules of groups N, O and P were written after the v5 results (DEV-14), as was the ranking-stability threshold, set by the owner after the tau-b values had been seen (DEV-16). Mitigation: each rule states how it is checked, any later change is a dated row of the deviation log, and the results are read as exploratory; only a hypothesis frozen before the runs that test it would be confirmatory, and H-BR1 to H-BR6 were frozen on 2026-12-06 (DEV-18) before any protocol v6 run, which does not exist yet, so the v2 to v5 rules stay post hoc |

## Threats to validity of the Brazilian case study

The Brazilian case study (the BDGD feeders and the hypotheses H-BR1 to H-BR6) has threats of its own, listed here by
name. What each affects, the direction of its bias where it is known, and its mitigation or explicit limit are in
[`CASE_STUDY_BR.md`](CASE_STUDY_BR.md), section 6, which is a skeleton: it records no result.

- Balanced positive-sequence equivalent of unbalanced real feeders.
- Typical load curves instead of measurements.
- `TEN_FORN` code 22 and the voltage-class guard of the feeder selection.
- The rounded lower edge of the low-voltage band.
- Post hoc rules of protocols v2 to v5, and the freeze order of protocol v6.
- Primary voltage, load factor, short-circuit voltage, existing-PV policy and the shortlist thresholds (the defaults of the tool, adopted with the selection rule, DEV-21).
- Few feeders per voltage class, chosen by availability of exports, not by sampling.
- The anticipated objection on balanced modelling.

## Commands (one PV year)

```bash
# series: 2013 London load + June 2018 London PV, 10-min steps
python -m gridsense_sim.datasets build-series --load lcl --load-file <LCL csv> \
    --load-opt start=2013-01-01 --load-opt end=2014-01-01 \
    --pv uk_pv --pv-file data/raw/uk_pv --pv-opt start=2018-05-25 --pv-opt end=2018-07-10 \
    --site london --start 2018-06-01 --days 28 --steps-per-day 144 \
    --out data/series/london_2018_06.parquet

# E1: three methods, same data, primary criterion
python scripts/run_hosting_capacity_study.py --network cigre_lv \
    --methods deterministic stochastic qsts --framework prodist_m8_bt \
    --qsts-series data/series/london_2018_06.parquet --qsts-criterion prodist_m8_drp_drc \
    --critical-point-from-series

# E3: same series at hourly resolution
python scripts/run_hosting_capacity_study.py --network cigre_lv --methods qsts \
    --qsts-series data/series/london_2018_06.parquet --qsts-criterion prodist_m8_drp_drc \
    --qsts-block-average 60
```
