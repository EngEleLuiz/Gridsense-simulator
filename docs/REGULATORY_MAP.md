# Regulatory map: GridSense features against Brazilian regulation (checklist M6)

Status: research summary, access date **2026-12-05**. "Text read: yes" means the text of that article, item or
section was read in the source named in section 2 during this research; "no" or "not read" means it was not,
and then nothing in this repository may rely on it for a claim. Paraphrases are short and ours, not quotations.
Regulation values are data with a source: the tables hold external regulatory references and no GridSense
results, so they are marked as parameters for `scripts/check_traceability.py --strict-tables` (the version
numbers such as 1.000 would otherwise be read as untagged result decimals).

Reading the amended texts: the compiled REN 1.000 prints the old and the new wording one after the other; the
amended wording is the one tagged "(Redacao dada / Incluido pela REN ...)". The ANEEL host blocks scripted
clients, so the ANEEL files were read through Internet Archive snapshots of ANEEL's own files; the owner's own
download of the same files would remove that caveat.

## 1. Short answer for the dissertation

- The regulatory voltage criteria used by GridSense (PRODIST Module 8 bands, DRP and DRC) are read in the text;
  Module 8 v13 and the amending act REN 1.137/2025 were read; a consolidated v14 Module 8 PDF was not found.
- There is **no regulatory hosting-capacity definition in the texts read**. The term "capacidade de
  hospedagem" does not occur in REN 1.000, REN 1.059, PRODIST Module 3 v8 or Module 8 v13 (searched with grep).
  It was not searched for in the other texts read (Lei 14.300, REN 1.098, REN 956, REN 1.076).
- The regulatory analogue is the **no-flow-inversion limit of REN 1.000 Art. 73 par. 2 I**: the maximum
  connection capacity that does not invert power flow at the distributor's transformation point. It **differs
  from GridSense's capacity**, which is limited by voltage and by thermal loading. GridSense's capacity is not
  the regulatory no-inversion limit and must not be presented as such.
- The transformer loading limit of 100 % used by GridSense has **no regulatory source found**: no loading
  criterion in the items of Module 8 v13 that were read, none in the parts of Module 3 v8 that were read (v9 and
  v14 unread), and REN 1.000, read only in part, was not searched for one. Absence in unread text is not shown.
- The PV power factor in GridSense is a **study parameter**, not a regulatory value (item 41 of Module 8 sets
  0.92 to 1.00 only for Group A units and inter-distributor points).

## 2. Documents and what was actually read

<!-- trace: parameters -->

| Document | Version or date | Where read | Status |
|---|---|---|---|
| Lei 14.300 | 6 Jan 2022; planalto.gov.br consolidated text (head shows "Vide MP 1.300/2025"; amendments by Lei 15.269/2025 visible in Arts. 22 and 25) | planalto.gov.br HTML, fetched 2026-12-05; Arts. 1-8, 18, 23, 26, 29-31 read, full article list checked | Read. It is the current consolidated text, not the 2022 original: definitions may have been amended later (not compared) |
| REN 1.000 | 7 Dec 2021; ANEEL compiled text `ren20211000.pdf`, Internet Archive snapshot 2026-01-15, 328 pp. | Arts. 15-19, 23-24, 31, 63-67, 72-73-A, 76, 78-79, 104-106, 437-438, 542, 655-A to 655-C and the structure | Read. The compiled text already contains the changes of REN 1.059/2023, 1.095/2024 and 1.098/2024 |
| REN 1.059 | 7 Feb 2023; ANEEL `ren20231059.pdf`, snapshot 2026-01-01, 45 pp. | Arts. 1-4 (amend REN 1.000 Art. 73 and Annexes I and III of REN 956), Arts. 13-14 | Read. Regulates Lei 14.300; in force on publication (Art. 14); distributors to implement by 1 Jul 2023 (Art. 13); inserted REN 1.000 Chapter XI |
| REN 1.098 | 23 Jul 2024; ANEEL `ren20241098.pdf`, snapshot 2025-06-18, 14 pp. (improves REN 1.000 because of Lei 14.620/2023) | Arts. 1-2 (new Art. 2 I-B; Art. 73 pars. 2, 6, 7; Art. 73-A) | Read. **The entry-into-force clause was not read** |
| REN 956 | 7 Dec 2021; ANEEL `ren2021956.pdf`, snapshot 2024-02-25, 5 pp. | Ementa, Arts. 1, 5, 9, 10, 12, 18, 20 and amendment notes | Read. It establishes PRODIST as Annexes I to XI (Annex III = Module 3, VIII = Module 8, X = Module 10) and revokes RENs 395/2009, 424/2010 and 432/2011; in force 1 Jan 2022 (Art. 20) |
| PRODIST Module 3 v8 | Annex III of REN 956; file `aren2021956_prodist_modulo_3_v8.pdf`, snapshot 2025-05-26, 40 pp.; includes the changes of REN 1.059/2023, not those of REN 1.076/2023 | Sections 3.0, 3.1, parts of 3.2 and 3.5 | Read (v8 only). **v9 is listed as current on ANEEL's PRODIST page (2026-12-05) and was not read** (no archive copy; git.aneel.gov.br answered 403) |
| REN 1.076 | 3 Oct 2023; ANEEL `ren20231076.pdf`, snapshot 2024-06-02 | Whole act | Read. Amends Module 3 (Table 1-A notes, new items 13-A to 13-D on frequency and voltage ride-through of inverter-based MMGD, item 16.1, new 23-A and 23-B, revokes 13.1 and 27.1); in force 1 Jan 2024 (Art. 3). Explains why v8 lacks them |
| PRODIST Module 8 v13 | Annex VIII of REN 956; ANEEL file `aren2021956_prodist_modulo_8_v13.pdf`, snapshot 2025-09-24, 69 pp. | Items 18-28, 53, 79-80, 87 and Annex 8.A Tables 4 and 5 (research A3); items 38-42 and the headings of Sections 8.0 and 8.1 read again for this map | Read. **A consolidated v14 PDF was not found and not read.** REN 1.137/2025 (21 Oct 2025, DOU 30 Oct 2025, in force on publication per Art. 21; ANEEL text read via archive snapshot 2025-11-29) Art. 5 rewrites Annex VIII items 171, 172, 173(e), 180, 180-A, 181, 214, 216, 219, 220, 220-A, 225-227 and the Annex 8.B tables; none is in items 18-28, 79-88 or Annex 8.A, so **the LV bands are unchanged by it** (read in the act, not in a consolidated text) |
| PRODIST Module 10 v4 (BDGD and SIG-R), BDGD manual, Modules 1 (v12), 2, 5 and 7 (v6) | | | **Not read** (HTTP 403 or not fetched). Only REN 956 Art. 12 describes Module 10 |

## 3. Feature to regulatory reference

Short form: PRODIST Module 8 v13 is "M8 v13"; Module 3 v8 is "M3 v8".

<!-- trace: parameters -->

| GridSense feature | Document, version or date | Article, item or annex | One-line paraphrase | Text read |
|---|---|---|---|---|
| Voltage criterion: adequate, precarious and critical bands | M8 v13 (Annex VIII of REN 956, snapshot 2025-09-24) | Items 18-25, 22(c), 24; Annex 8.A Tables 4 (220/127 V) and 5 (380/220 V) | The reading voltage is compared with the reference voltage (nominal or contracted; below 2.3 kV the contracted voltage is the nominal one); band edges per table | yes (v13 text, plus the REN 1.137/2025 amendment list). Bands per nominal pair are in the table below. The labelling of the two table columns as line-line and phase-neutral is inferred from the nominal designation (not printed); no consolidated v14 read |

<!-- trace: parameters -->

| Nominal pair (Annex 8.A table) | Adequate (inclusive) | Precarious | Critical (strict) | Text read | In code (`PRODIST_M8_BT_BY_NOMINAL`) |
|---|---|---|---|---|---|
| 127/220 V (Table 4, "220/127") | 220 V column 202-231 V; 127 V column 117-133 V | 191 to below 202 and above 231 to 233 V; 110 to below 117 and above 133 to 135 V | below 191 or above 233 V; below 110 or above 135 V | yes (v13); column roles inferred | yes: line-line column, 202/220 to 231/220 pu, edges computed |
| 220/380 V (Table 5, "380/220") | 380 V column 350-399 V; 220 V column 202-231 V | 331 to below 350 and above 399 to 403 V; 191 to below 202 and above 231 to 233 V | below 331 or above 403 V; below 191 or above 233 V | yes (v13); column roles inferred | yes: line-line column, 350/380 to 399/380 pu, edges computed |
| 230/400 V | not listed in Annex 8.A (nearest Tables 5 and 9) | | | not in the text | **transfer framework, not regulatory**: the 220/380 relative band applied to 400 V; flagged `regulatory=False`, framework name suffix `-transfer` |
| 254/127, 440/220, 208/120, 230/115, 240/120, 220/110 V (Tables 6-11) | listed | not extracted | not extracted | listed only | not mapped; `limits_for` refuses them |

The legacy framework `prodist_m8_bt` (0.92-1.05 pu) is unchanged because the frozen protocols v2 to v5 use it; its
lower edge is a rounding of 202/220 = 0.9182. The per-nominal bands are reached only with
`limits_for(..., nominal_pair=...)`, which refuses any pair not in the table above.
<!-- trace: parameters -->
| DRP and DRC counting | M8 v13 | Items 26.1-26.7, 28, 87 | 1,008 valid 10-min readings (168 h); worst phase; DRP limit 3 %, DRC limit 0.5 % (compliance is "<="); purge rule | yes (v13). Departures of the simulator from the counting rule: see the A3 notes |
| DRP and DRC limits in the service rules | REN 1.000 (compiled, snapshot 2026-01-15) | Art. 437 (Title I, Chapter XV, Section II), pars. 1-2; par. 3 on compensation | Voltage conformity is per Module 8; the consumer is entitled to adequate voltage, with up to 3 % precarious and 0.5 % critical readings tolerated | yes |
| Voltage reference for generator connection | M3 v8 | Section 3.1 item 16 | Reference values for steady voltage, power factor, harmonics, unbalance, flicker and frequency are those of Module 8 | yes (v8; v9 not read; REN 1.076 adds item 16.1 on ride-through limits) |
| Voltage kept at the connection point in operation | M3 v8 | Item 79 (located by position in Section 3.5) | Operation and maintenance must keep the Module 8 quality standards at the connection point | yes (v8) |
| Prevent over- and undervoltage when generators connect | M3 v8 | Items 35-36 (Section 3.2, central geradora, not Section 3.1) | The distributor must prevent flow reversal in voltage regulators when needed and sustained over- or undervoltage caused by generator insertion | yes (v8). Scope is Section 3.2; item 19 lets the distributor extend Section 3.2 to MMGD if technically justified |
| PV power factor (study parameter) | M8 v13 | Items 38-42 | pf = P / sqrt(P2 + Q2); 0.92 to 1.00 inductive or capacitive at the connection point for Group A consumers and distributor-to-distributor points below 230 kV (item 41); for generators, the values of the "Procedimentos de Rede" (item 42) | yes. **No power-factor requirement for LV (Group B) loads or LV microgeneration was found in M8 items 38-42 or M3 Section 3.1**: the PV power factor in GridSense is a study parameter, not a regulatory value. NBR 16149/16150 and Inmetro inverter rules not read; Procedimentos de Rede not read |
| Load power factor 0.92 assumed in the BDGD builder | M8 v13 | Item 41 | 0.92 is the limit for Group A units and inter-distributor points | yes. It is an assumption for LV (Group B) consumers, not the PRODIST reference power factor of those consumers |
| Reverse flow at the transformer (the regulatory analogue of a transformer-level capacity) | REN 1.000 as amended: REN 1.059 (Art. 2) and REN 1.098 (Art. 2) | Art. 73 par. 1; par. 2 I-III (reworded by REN 1.098); pars. 3-5; pars. 6-7 (REN 1.098); Art. 73-A (REN 1.098) | If a new MMGD or an increase of injected power inverts power flow at the distributor's transformation point or feeder breaker, the distributor must study options that remove the inversion (reconfiguration, another circuit, a higher voltage, a permanent or time-based/dynamic injection limit); the study must show the maximum connection and evacuation capacity without inversion. Par. 6: a Group B unit on an exclusive transformer is analysed only at the upper voltage level, a Group A unit on an exclusive feeder only at the substation transformer. Art. 73-A waives the analysis for non-injecting units, for micro units within free-connection criteria (power as a function of consumption, capacity factor and an adjustment factor) and for local-self-consumption micro units up to 7.5 kW | yes (compiled REN 1.000 plus REN 1.059 Art. 2 and REN 1.098 Art. 2 in their own PDFs). REN 1.059 introduced pars. 1-5; REN 1.098 is the one for pars. 2, 6, 7 and Art. 73-A. The "ANEEL instructions" cited in pars. 2 and 7 were **not read**. The Lei 14.300 text has no "fluxo reverso" |
| Hosting capacity per transformer | REN 1.000 | Art. 73 par. 2 I | The regulatory analogue is the maximum connection capacity without flow inversion at the transformation point. The term "capacidade de hospedagem" does not occur in REN 1.000, REN 1.059, M3 v8 or M8 v13 (grep) | yes. GridSense's capacity (voltage and thermal limits) is **not** the regulatory no-inversion limit |
| Transformer loading limit (100 %) | none found | | No loading criterion in the M8 v13 items read (A3 research); none found by grep in the parts of M3 v8 read (partial; v9 and v14 unread); REN 1.000 (read in part) was not searched for one | The limit is an engineering assumption with **no regulatory source found**; the REN 1.000 search is incomplete |
| Classification micro and mini distributed generation | Lei 14.300 (consolidated text) | Art. 1 XI (micro: up to 75 kW AC), XIII (mini: above 75 kW up to 5 MW dispatchable, 3 MW non-dispatchable), sole paragraph (5 MW until 31 Dec 2045 for Art. 26 units), IX (dispatchable sources) | Definitions | yes |
| Classification micro and mini (REN level) | REN 1.059 Art. 3, amending Annex I of REN 956 (Module 1) | Module 1 items 235 (micro), 238 (mini a-c), 46-A (dispatchable plant) | The same limits restated, with REN-level exceptions (5 MW for units connected by 7 Jan 2022 or budgeted by 7 Jan 2023) | yes in REN 1.059 Art. 3; **Module 1 itself not read** |
| Connection voltage and phases | REN 1.000 | Art. 23 I(a), II(a) and par. 6 (mini is Group A); Art. 24; Art. 31 | Group B is below 2.3 kV with load and generation up to 75 kW; a generator up to 75 kW connects below 2.3 kV; a mini DG unit is Group A; the distributor's norms define mono-, bi- or three-phase connection; installed generation is limited to the available power | yes |
| Phases and unbalance of MMGD | M3 v8 | Item 11 and 11.1 | The distributor defines phases and voltage level and must allow connection with phases not exceeding those of the consumer unit, observing the unbalance limits | yes (v8) |
| Unbalance of loads (limit of the balanced model) | REN 1.000 | Art. 30 par. 4 (the paragraph block lies between Art. 30 caput and Art. 31 in the compiled text) | Loads are distributed among phases so that voltage unbalance stays within the Module 8 references | yes |
| Unbalance indicator (not implemented in GridSense) | M8 v13 | Item 53 and Table 3 (FD95 up to 3 % for Vn up to 2.3 kV) | | yes (A3 research); not implemented |
| Right to connection and access request | REN 1.000 | Arts. 15 and 17 | Connection is a right; the distributor must connect if the installations meet the technical conditions | yes |
| Access request for MMGD | Lei 14.300 | Art. 2 caput, pars. 2-4 | The distributor must handle access requests (with or without storage); requests of new load plus MMGD are handled together; ANEEL standard form; 30 days to cure formal defects | yes |
| Connection budget and study | REN 1.000 | Art. 63 VI; Art. 64 I-III and par. 5 (15, 30 and 45 days; one joint budget); Art. 72; Art. 73 caput; Art. 78 pars. 1-2; Art. 79 | Process and deadlines. Art. 78 par. 2: the studies and the tools and parameters used must be disclosed on request (the hook for an open, reproducible tool) | yes |
| MMGD connection chapter | REN 1.000 | Chapter XI, Arts. 655-A (connection per Chapter II of Title I and Module 3), 655-B (dispatchability test, solar capacity factor 16 %), 655-C (guarantee above 500 kW) | | yes (added by REN 1.059) |
| Access guarantee, reinforcements and cost | Lei 14.300 | Art. 4 (guarantee 2.5 % and 5 %); Art. 7; Art. 8 pars. 1-3 and 6 (reinforcements caused exclusively by micro DG borne by the distributor) and par. 7 | | yes |
| Reinforcements and cost (REN level) | REN 1.000 | Art. 104 pars. 3-4; Art. 106 sole paragraph (as reworded by REN 1.059: the distributor pays reinforcements when micro power is within the available power) | | yes |
| Free access to the distribution grid | Lei 14.300 | Art. 18 | Access is free; a mini unit pays the transport cost | yes |
| Ancillary services from MMGD (future-work link) | Lei 14.300 | Art. 23 | The distributor may buy ancillary services from micro and mini generators | yes |
| Inverter ride-through (interaction with the HC voltage limits) | PRODIST M3 as amended by REN 1.076/2023 (not in M3 v8) | Item 13-D, Table 1-C | Inverter-based MMGD must stay connected for 0.8 < V <= 1.10 pu without time limit and for 1.10 < V <= 1.18 pu for 1 s | yes in REN 1.076; in force 1 Jan 2024 |
| BDGD as the distributors' database | REN 956 | Art. 12 (Module 10) | Module 10 defines the information sets forming BDGD and SIG-R, their use and delivery to ANEEL; the distributor keeps electrical, structural and topology data and the data of all users in a GIS | yes in REN 956. Module 10 is the document REN 956 names, but its field-level content (Module 10 v4) and the BDGD manual were **not read** |
| Loss calculation from BDGD (context for other converters) | REN 956 | Art. 9 (Module 7) | Module 7 sets the procedure and parameters for losses | yes in REN 956; **Module 7 not read** |

## 4. Reverse flow and "hosting capacity": what to say

REN 1.000 Art. 73 (as amended by REN 1.059/2023 and REN 1.098/2024) is the only place in the texts read where a
distributor-level capacity limit appears: a connection that inverts power flow at the transformation point or at
the feeder breaker triggers a study of ways to remove the inversion, and the study must show the maximum
connection capacity without inversion (Art. 73 par. 2 I). That is a limit on **net export** at a defined point.
GridSense's capacity is the largest PV that keeps voltages inside the PRODIST band and equipment inside its
thermal limit. The two are different quantities, and the simulator already records the transformer reverse
power flow at the capacity (`reverse_power_flow_at_hc` in `deterministic.py`), so a no-reverse-flow capacity
could be added as an extra output (a proposal, not done).

## 5. Version caveats

- REN 956/2021 establishes PRODIST as Annexes I to XI with its own dated amendment notes (REN 1.057/2023 on
  Annex XI; REN 1.059/2023 and REN 1.076/2023 on Annex III; REN 1.081/2023 on Annex V, per the compiled footer).
  Module file names carry the amending act (for example `aren20251137_..._modulo_8_v14` is REN 1.137/2025).
- Module 3: v8 was read (it includes REN 1.059, not REN 1.076); v9 is current. A Module 3 item reference is valid
  for v8; check its numbering in v9 before citing it in the dissertation.
- Module 8: v13 was read through the archive. REN 1.137/2025 (21 Oct 2025, DOU 30 Oct 2025, in force on
  publication) was read and amends other items and the Annex 8.B tables, not Annex 8.A (also an ANEEL FAQ and a
  secondary copy report no voltage-band change). Its Arts. 6-7 revise Modules 4 and 6 only. No consolidated v14
  Module 8 was found, so never write "verified in v14": write "v13 plus the REN 1.137/2025 amendments".
  REN 956/2021 took effect on 1 Jan 2022 (Art. 20, read); the bands date from that text.
- REN 1.059/2023 regulates Lei 14.300 and entered into force on publication (Art. 14).
- REN 1.098/2024 reworded Art. 73 par. 2 and added pars. 6-7 and Art. 73-A. Its entry-into-force clause was not
  read, so the date from which those wordings apply is not stated here.
- Lei 14.300: the planalto text is the consolidated version with later amendments (Lei 15.269/2025; MP
  1.300/2025 referenced). It was not compared with the 2022 original, and the effect of the later acts on the
  cited articles was not checked.
- REN 1.000: the compiled text is a convenience file that does not replace the text published in the DOU; cite
  the compiled text with its snapshot date or the amending act. The original DOU text was not read.

## 6. Not read (no claim in this repository may rely on these)

- PRODIST Module 3 v9 (current); a consolidated Module 8 v14; Module 10 v4 and the BDGD manual and data dictionary;
  Modules 1 (v12), 2, 5 and 7; the "Procedimentos de Rede" (power factor of generators, item 42).
- The ANEEL "instrucoes" mentioned in REN 1.000 Art. 73 pars. 2 and 7 and Art. 73-A par. 1; the
  entry-into-force clause of REN 1.098/2024.
- REN 1.000 articles not searched: any thermal or loading criterion; Art. 2 definitions of micro and mini DG in
  REN 1.000 itself (only the Module 1 amendment in REN 1.059 Art. 3 was read); the original DOU text.
- Lei 14.300 original 2022 wording; the effect of Lei 15.269/2025 and MP 1.300/2025 on the cited articles.
- ABNT NBR 16149 and 16150, Inmetro inverter rules, ABNT standards on transformer overload, EN 50160.

## 7. Next steps (proposals, none done)

1. The owner downloads in a browser Module 3 v9, Module 8 v14, Module 10 v4, the BDGD manual and Modules 5 and
   1 (v12), and searches ANEEL for the "instrucoes" referenced in REN 1.000 Art. 73 pars. 2 and 7 (search for
   "inversao de fluxo"), then the references above can be re-checked against the versions in force.
2. Add to the dissertation a short paragraph contrasting GridSense's capacity with the regulatory reverse-flow
   test (REN 1.000 Art. 73 pars. 1-2 and Art. 73-A) and, if cheap, expose a no-reverse-flow capacity as an
   extra output.
3. Search REN 1.000 for a transformer loading criterion before stating that none exists.

## 8. Criteria by jurisdiction (checklist M6)

One row per criterion document, with a **status** column. The status values (`verified-in-text`,
`provisional-to_verify`, `not-read`) are defined in `criteria/jurisdictions/README.md`; a row's status never
claims more than the "Text read" column says. The files in `criteria/jurisdictions/` are data mirrors: the
built-ins in `limits.py` and `duration.py` and the files in `protocol/criteria/` stay the executable source, and
`simulator/tests/test_criteria_jurisdictions.py` compares them. The one exception to the files being only mirrors is
the adequate band of `prodist_m8.json`, read by `simulator/gridsense_sim/benchmark_panel.py` for an extra arm of the
protocol v7 panel. Rows 4 to 6 belong to the rise-limit family
(they limit the voltage change a connection causes, not an absolute band); no file exists for them, only the
design note in `criteria/jurisdictions/README.md`.

<!-- trace: parameters -->

| Document | Jurisdiction | Status | Text read | Data file | Open points |
|---|---|---|---|---|---|
| PRODIST Module 8, Annex 8.A Tables 4 and 5, items 26 and 28 | Brazil (ANEEL) | `verified-in-text` | Module 8 v13 read (section 2 above); v14 not read | `criteria/jurisdictions/prodist_m8.json` | Consolidated v14 not read; column roles (line-line, phase-neutral) inferred from the nominal designation; the lower edge of the legacy framework is a rounding (section 3 above) |
| EN 50160, weekly statistical criterion | European Union | `provisional-to_verify` | not read | `criteria/jurisdictions/en50160_weekly.json` | Edition: the repository cites EN 50160:2010+A3:2019 and the owner notes the current edition may be EN 50160:2022+A1:2025 (unresolved); an Austrian DSO leaflet lists 99 % for medium voltage (unresolved) |
| ANSI C84.1, Range A | United States | `provisional-to_verify` | not read | `criteria/jurisdictions/ansi_c84_range_a.json` | Edition and table unverified |
| VDE-AR-N 4105 | Germany | `not-read` | not read | none (design note only) | Rise-limit family; the limit value is a statement by the owner; source, edition and scope to be added |
| Synergrid C10/11 | Belgium | `not-read` | not read | none (design note only) | Rise-limit family; the limit value is a statement by the owner; source, edition and scope to be added |
| ER P28 | United Kingdom | `not-read` | not read | none (design note only) | Rise-limit family; the limit value is a statement by the owner; source, edition and scope to be added |

The three rise-limit values (3 % total for VDE-AR-N 4105, below 1 % for Synergrid C10/11, a step of 3 % either
way for ER P28) are statements by the owner, recorded in `criteria/jurisdictions/README.md`. None of the three
documents has been opened, so nothing in this repository may rely on them.
