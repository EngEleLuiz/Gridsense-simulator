# State of the field: open tools that turn BDGD into a power-flow model

Draft section for a software paper (checklist M8, "state of the field"). Access date for everything below:
**2026-12-05**. The repositories were inspected through the GitHub REST API (unauthenticated: metadata,
commits, tags, trees, forks, issues), `raw.githubusercontent.com` for README, CHANGELOG and configuration, and
shallow clones searched with `grep`. **No tool was executed.** A capability is written as "unverified" when it
was not seen in text or code. Nothing here is a claim about run-time behaviour of another tool.

## 1. The three converter packages inspected

| item | bdgd2opendss | bdgd-tools (grei-ufc fork; upstream eniocc) | bdgdcase | GridSense `gridsense-bdgd` |
|---|---|---|---|---|
| repository | github.com/PauloRadatz/bdgd2opendss (default branch master) | github.com/grei-ufc/bdgd-tools (fork of eniocc/bdgd-tools) | github.com/constantinipmc/bdgdcase | this repository |
| licence | MIT | MIT | MIT | see the repository LICENSE |
| commit seen | 5b33938, 2026-08-02 | grei-ufc 7f76a65 and eniocc e505294, both 2024-08-16 | 9eb9ddb, 2026-09-21 (whole history is one commit, one contributor) | not applicable |
| tags / releases | v1.2.5 (release 2026-07-29), v1.2.4, v1.2.2, v1.2.1, v1.2.0, v1.1.0 and one more | grei-ufc: none; eniocc: 1.0.0 to 1.0.4 and 0.2.x | version 0.2.0 in CITATION.cff and pyproject; tags not checked | not applicable |
| maintenance (as seen) | 263 commits, 20 stars, 9 forks, 3 open items (two issues of 2026-09-10 on transformer banks, one open PR); active | README of bdgd2opendss states that bdgd-tools "no longer receives updates"; last commit 2024-08-16 | created and last commit 2026-09-21; maintenance state unknown | active |
| input | public (.gdb) and private (shapefile) BDGD; layers listed in `config/bdgd2dss.json` | BDGD; layers not named in the README | .gdb, .gpkg and extracted CSV | .gdb, .gpkg, CSV, Parquet |
| scope | per MV feeder, MV and LV | MV/LV element conversion, incomplete | per feeder, MV and LV | one LV network behind one distribution transformer |
| output | OpenDSS .dss files, technical-loss tables, a separate validation report | .dss elements; README marks Circuit and LineCode as done and other elements with a "FIXME" icon | 11 .dss files, 5 CSV registers, an adjustments log | pandapower JSON plus a sidecar .meta.json with a quality report and checksums |
| power flow inside the package | no (OpenDSS is external) | no | yes: a 96-step daily run through OpenDSSDirect.py and PRODIST Module 8 band colouring (README) | yes (pandapower; batched torch solver) |
| hosting capacity | none found: no occurrence of "hosting" or "hospedagem" in .py/.md/.rst at 5b33938 (grep); README says not calibrated for voltage or reverse-flow studies | none found (grep) | no feature; "hospedagem" appears only in a caution text (README and two .py files) | yes: deterministic, stochastic and QSTS, with the PRODIST Module 8 DRP/DRC duration criterion |
| phases | OpenDSS multiphase (loads carry phases and connection); fidelity not run by us, so unverified; open issues show transformer-bank edge cases | unverified | per-phase voltages and unbalance in the map (README); not run | balanced positive-sequence only; phase counts are reported, not represented |
| data-quality report | yes, a separate validator; README: the converter itself does not correct BDGD data | none seen | an adjustments log of what was changed and why (README) | `QualityReport` with codes (islands, self-loops, zero-length segments, null nodes, missing geometry, unmatched consumers, voltage-level and phase-share checks, balanced-equivalent) |
| tests (as counted) | 8 test files, 37 test functions; fixtures from real public .gdb samples committed as zips | 1 test function | 525 test functions; a CI workflow file is present (not run) | 37 tests in `tests/test_bdgd.py` on a synthetic fixture generated in the test |
| fixture data | real public BDGD samples in `sample/` | none | real-derived CSV/GPKG extract | generated; no real data committed |
| stated fidelity to the regulator's method | stated: replicates ANEEL's technical-loss conversion (README) | not stated by the tool itself | not stated | not applicable: capacity-oriented, with different modelling choices (nominal load = peak = energy / 8760 / load factor) |

bdgd2opendss links an SBAI article that is said to validate the ANEEL loss-conversion methodology. It could
not be opened (HTTP 503), so its title, authors and year are unread and it is not used here. A UFC
undergraduate thesis (2023) is reported by a search snippet to compare bdgd-tools with ANEEL's GeoPerdas; it was
not opened.

## 2. Other open BDGD repositories (README and metadata only, code not audited)

- ArthurGS97/bdgd2dss (MIT, last commit 8bc9b4c, 2026-11-12): Python library turning BDGD spreadsheets into
  OpenDSS files; OpenDSS only; no hosting capacity stated.
- guilhermemoreiralima/bdgd_opendss_ch_ppgee (MIT, last commit f8ee81d, 2026-12-03): one-line README stating PV,
  BESS and EV hosting capacity on a real BDGD feeder in OpenDSS with volt-var and volt-watt (a course project at
  UFAM). It is one of the repositories found that combine BDGD and hosting capacity, in a GitHub-only search that
  was not exhaustive (see the end of this section). It is a single script with no tests
  directory, and **its method was not read: its capability is unverified.**
- fredsanches/grid-connection-compliance (no licence, last commit b78a083, 2026-06-05): BDGD parser, pydantic
  models and tests, aimed at power-flow compliance for distributed-generation connection. The file tree shows
  only inventory and model modules, so power flow does not appear to be implemented at that commit (tree
  listing, code not read).
- LksR02/Explorador_BDGD (GPL-3.0, 2026-10-09): QGIS plugin for BDGD access; not a power-flow converter.
- nilberthsouza/distribution-feeder-models (no licence, 2026-12-05): OpenDSS feeder models and BDGD data
  preparation in MATLAB; unread.

**BDGD to pandapower.** A GitHub search on 2026-12-05 found no repository converting BDGD to pandapower.
pandapower has an OpenDSS importer to a balanced network (seen in a search snippet of its documentation, not
opened), so BDGD to OpenDSS to pandapower may be an indirect path; that is unverified. The search covered GitHub
only (no GitLab, PyPI or Zenodo sweep), so it is not exhaustive.

## 3. What can and cannot be said

1. Converting BDGD to a power-flow model is already served by open, MIT-licensed tools, all targeting OpenDSS.
   bdgd2opendss is the maintained reference (v1.2.5), covers MV and LV per feeder and has its own validator.
   **GridSense makes no claim of novelty in conversion.**
2. Safe wording for the hosting-capacity gap: **"among the three BDGD converters inspected, none ships a
   hosting-capacity method"**, followed by the list (bdgd2opendss at 5b33938, bdgd-tools at 7f76a65, bdgdcase at
   9eb9ddb) and the date 2026-12-05. The sentence covers the three packages of section 1, whose code was searched,
   and nothing else: it is not a statement about open hosting-capacity tools in general. It does not
   cover the UFAM repository of section 2, which states a hosting-capacity study in its README and whose
   method was not read, nor DISCO or the published work of section 8. No sentence of the form "no tool does X" should be written about a capability that this
   document marks unverified.
3. Not found in any inspected tool, and so not claimed as unique: a batched solver, PRODIST Module 8 DRP/DRC
   duration counting, per-transformer LV extraction with a quality report keyed to a capacity study, a
   pandapower output.
4. bdgdcase (a UFSC Ararangua author) is the closest in spirit: it declares its modelling decisions, uses the
   PRODIST Module 8 bands and runs a day. It is to be cited and compared. It has no hosting-capacity method.
5. The contribution sentence of the project is not about conversion and not about the items of point 3. It is
   worded once, in `docs/POSITIONING.md` section (f): "GridSense is a transparent benchmark and method layer for
   voltage-quality hosting capacity with versioned, standards-parametrised criteria (the EN 50160 and ANSI C84.1
   readings are provisional) and results traceable to commits and input hashes; on three SimBench low-voltage
   networks it measured how the PRODIST DRP/DRC duration allowance changes the QSTS capacity against zero
   tolerance (hypothesis H1, exploratory and post hoc)." It makes no claim of priority or exclusivity, so it does not rest on this survey; the survey
   supports only the narrower statement of point 2.

## 4. Where GridSense is weaker

- **Balanced positive-sequence only.** the READMEs of bdgd2opendss and bdgdcase describe phase-level models (fidelity not run
  by us); GridSense reports phase counts but does not represent them (`docs/BDGD.md`).
- **One LV network per build**, not a whole MV/LV feeder.
- **No cross-validation of the converter**: not against ANEEL's loss calculation, not against an OpenDSS model of
  the same transformer built by bdgd2opendss. The OpenDSS agreement in `docs/VALIDATION.md` covers the solver on
  the study networks, not the BDGD conversion. No comparison with field measurements was done.
- **The BDGD manual and the Module 10 text were not read** (`docs/REGULATORY_MAP.md`), and one distributor's file
  was inspected.
- A smaller test suite on a synthetic fixture only (37 tests; bdgdcase has 525 test functions and bdgd2opendss
  fixtures from real public samples).

## 5. Where GridSense is stronger (within what was inspected)

- It ships hosting-capacity methods (deterministic, stochastic, QSTS) and the PRODIST Module 8 DRP/DRC duration
  criterion on top of the converter; none of the three packages of section 1 has a hosting-capacity method.
- It outputs pandapower networks, with a batched solver for the duration criterion.
- Its quality report is tied to the capacity study, and each build records checksums in a sidecar file.
- No real or licensed data is committed; the fixture is generated.

These are statements about scope, not about accuracy. GridSense's own accuracy claims are limited to what
`docs/VALIDATION.md` and `docs/LITERATURE.md` support.

## 6. Cheapest credibility gain (a next step, not done)

Both bdgd2opendss and GridSense read the same `.gdb` files, and the sample `.gdb` files are in the
bdgd2opendss `sample/` folder. The proposed cross-validation: build the same transformer's LV network with both
tools, solve both, and compare node voltages and transformer loading. It would be the most credible check of the
converter available without field data. It has **not** been done. The licence of those sample files must be
confirmed before any redistribution (an earlier research note says ODbL; not re-checked), and raw BDGD is never
committed to this repository.

Before any "none does X" sentence is submitted: read the UFAM hosting-capacity script and the bdgdcase code, read
Felber et al. (2024, section 8), and open the SBAI article of bdgd2opendss. An earlier note of the project attributed bdgd2opendss to EPRI; the
README read on 2026-12-05 does not mention EPRI, so that attribution is unverified and is not repeated here.

## 7. Not checked

CI behaviour of bdgd2opendss and bdgdcase; fidelity of their three-phase models; the UFAM script; any tool
outside GitHub search; the code of fredsanches/grid-connection-compliance; the SBAI article; the UFC thesis;
Felber et al. (2024), the UnB 2024 and UFC 2025 theses (section 8); the executed behaviour of DISCO.

## 8. Added 2026-12-15: an open hosting-capacity tool, and published BDGD work

Sections 1 to 7 are about BDGD converters and are unchanged. This section records two additions that bear on
statements about tools. Details and reading status: `docs/LITERATURE.md`, section 11.

**DISCO (NLR, formerly NREL)** is a general open hosting-capacity tool, not a BDGD converter, and was not covered
above. Read: the PVSC 2022 paper (Wang et al.), the documentation, the licence file and two source files
(`disco/postprocess/hosting_capacity.py`, `hc_thresholds.toml`), on 2026-12-15. **Not executed.**

- Licence and base: BSD-3-Clause, OpenDSS based, run through PyDSS and the JADE job runner; the repository moved from
  github.com/NREL/disco to github.com/NatLabRockies/disco (date of the rename not verified).
- Capabilities, from the documentation: snapshot hosting capacity and impact; dynamic hosting capacity and impact by
  quasi-static time series (voltage, thermal, PV curtailment, regulator and capacitor operations, losses); upgrade
  cost for thermal and voltage violations from an equipment catalogue. The paper's method is a stochastic Monte Carlo
  of PV placements with a worst case over several snapshot points; its case study (a large synthetic set of feeders)
  runs the snapshot method only, and describes the dynamic method as future work.
- Default limits in the code: voltage 0.95 to 1.05 pu with counters of violating nodes and time points bounded by a
  threshold (the meaning of the value was not verified); loading limits for lines and transformers as an
  instantaneous value and a moving average. The result per feeder is a minimum and a maximum capacity over the
  samples; no quantile with an interval was seen.
- Not found, and **not searched exhaustively**: named and versioned regulatory frameworks (no PRODIST Module 8, no
  EN 50160 weekly percentile rule; the duration handling is by counts and moving averages); a benchmark panel of LV
  networks; pre-registered protocols; tracing of a result to a commit and an input hash; BDGD or Brazilian
  inputs.
- Consequence for wording: a sentence of the form "no open tool does stochastic or QSTS hosting capacity" would be
  false. Section 3 above already avoids "only" for BDGD; the same care applies to hosting capacity itself. The reading note
  expects DISCO to be stronger than GridSense on upgrade cost, scale and maturity, and, not verified as
  capabilities in the note, on native three-phase modelling through OpenDSS and volt-var and volt-watt controls in
  QSTS. The differences that remain are of design (the contribution sentence of `docs/POSITIONING.md`, section (f), does not
  rank the tools).

**Published BDGD work that was not in the searches above.**

- Almeida Neto (2023), PhD thesis, University of Sao Paulo (full text read): five real LV networks built from BDGD,
  one per distributor, solved in OpenDSS against the PRODIST Module 8 bands. Not a hosting-capacity study. It
  supports the statement of section 3 that conversion is not a contribution of GridSense.
- Felber et al. (2024), Journal of Control, Automation and Electrical Systems 35(5), 935-948: Crossref metadata
  verified; a search snippet says it turns BDGD into OpenDSS feeder models for distributed-generation impact
  assessment. **Not read.** It must be read before any sentence about a gap in BDGD-to-power-flow work. Two Brazilian
  undergraduate theses (UnB 2024, UFC 2025) were seen in snippets only.
- These are added to the list of unchecked items above: published BDGD work was never searched beyond these leads.
