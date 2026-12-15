# Published hosting-capacity values compared with GridSense (checklist A7)

Status: research summary, 2026-12-05. Every published value of rows 1 to 9 below was read in the source text by the
researcher (not recalled from memory); row 2b is secondary (quoted from a table of another paper, primary papers
unread) and is not used in any comparison. Every GridSense number carries a trace tag that resolves to a result
row (`python scripts/check_traceability.py ... --require-tags`). The published numbers are external inputs,
not GridSense results; the tables that hold them are marked as parameters for the traceability checker.

## 1. How to read this document

- **9 published values were read in the source.** Only **2 of the 9 (rows 3 and 4) are on a network family
  that GridSense also has** (CIGRE LV), and even there the published network is the residential-only variant,
  not the three-feeder variant GridSense builds with pandapower. No published value was found for Kerber
  Landnetz/Vorstadt, SimBench LV rural1/semiurb4/urban6 or the Schutterwald grid **on the same network**.
- The comparison is therefore **apples-to-oranges in almost every row**: different network, criterion,
  operating point, PV allocation rule and source voltage. It gives an order-of-magnitude bracket and a list of
  the assumptions that drive the gaps. It does **not** validate any absolute GridSense capacity. No comparison
  against field measurements of a GridSense network was done.
- Two GridSense numbers sit close to a published number (SimBench urban6 against Hartvigsson et al., SimBench
  semiurb4 against Benzerga et al.). These matches are **coincidences of unlike definitions and are not
  validation**; they must not be cited as agreement.
- The Wajahat et al. value (row 3, 19 %) is **not comparable** with a GridSense capacity, for the qualitative
  reasons in 6.1: it is the limit of a performance index with an unbalance term whose numeric threshold is not
  printed, on a different (200 kVA, residential-only) network. The +513 % and +735 % in 6.1 are therefore not
  deviations between like quantities. The explanation is qualitative: no GridSense simulation was run on the
  residential-only network, and a replication run (section 10, step 2) remains the way to close it
  quantitatively.
- No published value exists in the sources read for the v3 power-factor sweep (group G) or the source-voltage
  sweep (group H). Nothing is compared for them (section 7).
- Of the 9 values, 7 have a numeric GridSense counterpart in section 6 (rows 1, 2, 3, 4, 5 through the
  stochastic row, 6 and 9); rows 7 and 8 have none, for the reasons given there.
- The OpenDSS agreement reported in `docs/VALIDATION.md` checks the solver, not the capacity definition.
- Section 11 (added 2026-12-15) lists works read after this comparison was made. They add no row and no value to
  it. Two of them bear on how the comparison is worded: row 1 (D3.6) itself reports that balanced single-phase
  modelling and coarse time resolution underestimate PV impact (11.2), and Bartecka et al. (2020) show a duration
  criterion giving a higher capacity than a snapshot (11.1).

## 2. Definitions and normalization

GridSense capacity lambda = total installed PV (active MW) / total nominal load (MW), with PV allocated in
proportion to each bus's nominal load (`simulator/gridsense_sim/hosting_capacity/allocation.py`). The
reference runs are protocol-v2 group A: deterministic, PRODIST M8 BT framework (lower edge 0.92 pu, a rounded
202/220 = 0.9182, see `docs/VALIDATION.md`), load scale x0.25 {{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=params.load_scale}}
(minimum-load critical point), unity PV power factor, existing PV removed, balanced single-phase-equivalent
model, snapshot (no time series). The EN 50160 envelope rows are provisional (`to_verify`, standard not read).

Normalization bases used to put published values next to GridSense:

- **L**: lambda, PV kW / load kW.
- **C**: PV kW per customer. For GridSense this is **derived by us** as total PV divided by the number of
  loads of the network definition. A "load" in a SimBench or Kerber network is not necessarily a household,
  so C is only indicative.
- **T**: PV kW per kVA of MV/LV transformer rating, **derived by us** as total PV divided by the rating.

Deviation = (GridSense - published) / published, rounded to an integer percent, **computed by us** from the
published value and the tagged GridSense value (and, for C and T, the denominators of section 4). Deviations
are derived numbers, not result rows. A deviation above 30 % in absolute value gets an explanation in
section 6.

## 3. Published values (all read in the source unless stated)

<!-- trace: parameters -->

| # | Network (type, place, year) | Criterion and limits | Load / PV assumptions, method | Published value (as printed) | Normalization | Source |
|---|---|---|---|---|---|---|
| 1 | One real UK LV feeder: 94 customers, 2.2 km; ENWL, Greater Manchester area; 2014. The study covers 128 real feeders, 7,539 customers | EN 50160 10-min means: 95 % within Un +-10 % per week, all within +10 %/-15 % (report text); UK service range +10 %/-6 % (0.94 pu lower check); transformer secondary 241 V = 1.05 pu | Monte Carlo, 100 runs per penetration (0-100 % of houses, step 10 %); PV size random from a UK distribution (<= 4 kWp, FiT data); 5-min sunny-day profiles; real-profile loads; single-phase per house | "The maximum average capacity that does not produce any voltage issue (0.6 kW ...) and the minimum average capacity that always produces a problem (2.4 kW)" (Fig. 33); average capacity = total DG capacity / number of loads. At 40 % of houses with PV about 2 % of customers have problems; at 60 %, 10 % | C: 0.6 to 2.4 kW per customer as printed. Whole-feeder total 56 to 226 kW (derived by us, 94 customers) | Navarro Espinosa, A. and Ochoa, L. (2014), Deliverable 3.6 "What-if Scenario Impact Studies based on real LV networks", UoM-ENWL_LVNS_Deliverable3.6v14, 9 Sep 2014, ENWL LV Network Solutions project. https://www.enwl.co.uk/globalassets/innovation/lvns/lvns-closedown/uom-appendices/university-of-manchester-appendix-i-lvns.pdf. Notes from the full read (balanced-model limitation, date conflict, licence): section 11.2 |
| 2 | Modelled generic LV grids (GIS-synthesised transformer/feeder sizing) aggregated nationally; Germany, UK, Sweden; not a real feeder | Upper voltage rise limit 1.05 pu (Eq. 8, authors' 5 % rise choice) plus feeder and transformer thermal limits | Deterministic: equal PV size for all customers, raised in 0.5 kW steps; net demand with measured national 10-min annual load profiles and MERRA-2 2012 PV; sensitivity on consumption. The model underestimates observed case-study sizes by 10 % on average | "Average solar PV system size per household that the low-voltage grid supports is 7.2 (+1.1/-1.5) kW (Sweden), 6.2 (+0.1/-0.6) kW (Germany) and 2.3 (+0/-0.5) kW (United Kingdom)" (Sec. 3.2) | C as printed: Germany 6.2, UK 2.3, Sweden 7.2 kW per household | Hartvigsson, E., Odenberger, M., Chen, P., Nyholm, E. (2021), Renewable Energy 171, 915-926. doi:10.1016/j.renene.2021.02.073 (open access, CC BY). https://research.chalmers.se/publication/522935/file/522935_Fulltext.pdf |
| 2b | German urban LV case studies listed in Table A1 of the same paper | not read | not read | 3.4 kW (Ebe et al. 2017, IEEE PowerTech, doi:10.1109/PTC.2017.7981017), 4.8 kW (Hulsmann 2016, KTH thesis), 5.6 kW (Carigiet et al. 2015, EU PVSEC) per customer | C as printed. **Secondary: the primary papers were not read. Not used in any comparison** | Hartvigsson et al. (2021), Table A1 and reference list |
| 3 | CIGRE LV European benchmark, residential feeder only: 200 kVA 20/0.4 kV transformer, loads R11 15, R15 72, R16 55, R17 15, R18 47 kVA (Table 2, p. 4; pf 0.95, sum 204 kVA; no load on R1); PSCAD. Transformer impedance and base tap position are not printed | EN 50160 0.9-1.1 pu and unbalance 2-3 %. The "limit" is where a performance index (Eq. 5, squared deviations normalised by DeltaV_max, weight W = 20) leaves its permitted region, not a hard bus-voltage cut. The numeric permitted-region threshold, the bus voltage at the 19 % limit and the unbalance share of the index are not printed in the paper (Eq. 5, p. 6; Table 3, p. 10). **Classification: not comparable with a hard-limit capacity** | Steady state, 25 % and 100 % loading, PV 0-90 % in steps; unity-pf PV; stiff MV grid at 1 pu. Dynamic check with measured irradiance/load (worst day Sept 14) | PV penetration limit, voltage-magnitude criterion, no tap change, single-phase PV, 25 % loading: SPP 12 %, DS1 14 %, DS2 25 %, **APP (alternate phase, near balanced) 19 %**; 100 % loading: APP 56 % (Table 3, rendered page checked). With switched OLTC and 5 % tap, DS2 74 % (25 % loading) | L as printed: 0.19 (APP, 25 % load) and 0.56 (APP, 100 % load); penetration = rated PV / rated load (Eq. 1), the same ratio as lambda. These are performance-index limits, not hard-limit capacities | Wajahat, M., Khalid, H.A., Bhutto, G.M., Bak, C.L. (2019), Energies 12(15), 2964. doi:10.3390/en12152964 (CC BY). https://vbn.aau.dk/ws/files/329698687/energies_12_02964.pdf |
| 4 | CIGRE LV benchmark, residential subnetwork; PV on R11, R15-R18, none on R1 (R1 = effective load of the other feeders) | 0.95-1.10 pu | Time series of CIGRE profiles; PV sized so that PV peak = peak load on a given day; no reactive control for this number | "100 percent PV penetration for the residential subnetwork is feasible without violating grid voltage constraints" at the original feeder length; 65 % when the feeder is 20 times longer. 100 % was the study target, so the value is **not an upper bound of the capacity** | L >= 1.0 (peak PV / peak load), a lower bound | Chillamcherla, S.A. (2021), "Achieving 100% roof-top based PV penetration in a low voltage distribution network", MSc thesis, TU Delft, 26 Aug 2021 (not peer reviewed). https://repository.tudelft.nl/record/uuid:fac0f541-b945-4f71-a53f-f437f3e45622 |
| 5 | IEEE European LV test feeder (EU LV: 55 loads, 907 buses, source 1.05 pu) and four ENWL feeders (loads 55/175/94/24, source 1.00 pu); UK | Probability(max voltage > v+) = 5 %; v+ is drawn at 1.1 pu in Fig. 1 but is **not stated numerically in the text read** | Linearised three-phase power flow, 1,000 Monte Carlo scenarios, equal PV on randomly chosen customers, loads 0.3 kW at pf 0.95; no time series; checked against OpenDSS by the authors | Hosting capacity at 5 % risk of overvoltage and 50 % of customers with PV: EU LV 15.3 kW (14.9 kW in run B); N1.1 92.4, N2.1 230.1, N3.1 115.5, N4.1 120.5 kW (Table II) | EU LV: L = 0.93 (15.3 kW over 55 x 0.3 kW) and C = 0.28 kW per customer, both derived by us | Deakin, M., Crozier, C., Apostolopoulou, D., Morstyn, T., McCulloch, M. (2019), "Stochastic Hosting Capacity in LV Distribution Networks", IEEE PES General Meeting 2019. arXiv:1902.08780. https://arxiv.org/pdf/1902.08780 |
| 6 | Real three-phase 400 V radial grid, 7 feeders, 58 nodes, 19 load nodes, Swiss DSO; 2025 | Voltages within +-10 %, line ampacity, transformer apparent power within rating | Linearised sensitivity OPF, 10-min intervals, synthetic residential load profile rescaled per node, PV 1 kWp profile, unity pf, one load/PV day set; optimal siting (no proportional-to-load rule) at the unfair end | About 840 kWp maximum installable PV with no fairness constraint; about 300 kWp if perfect spatial fairness (equal per-unit PV on every node) is enforced (Sec. 3.5.3, "approximately") | Total demand 319 kW, 630 kVA transformer: L = 2.63 (840 kWp) and 0.94 (300 kWp); T = 1.33 and 0.476. All derived by us, assuming the node nominal power used for fairness is the node demand | Ali, A.M., Raeisi, Y., Grammatikos, P., Pavanello, D., Roduit, P., Sossan, F. (2025), ACM SIGENERGY Energy Informatics Review 5(3). arXiv:2507.08684. https://arxiv.org/pdf/2507.08684 |
| 7 | Real LV area (field trial "StwLan"), 250 kVA station, 5 feeders + 2 street-light feeders, 28 existing PV systems of 290.37 kWp in the area; Net2DG project | Voltage <= 440 V (+10 % of 400 V) at all customer boxes; transformer and cable loading < 90 %; substation voltage 410.6 V (measured maximum) | Measured transformer data, incremental 3 kWp round-robin connection, one spring week of maximum PV; extrapolated PV and equally split load | Total PV hosting capacity on Feeder 1: 78 kWp (worst-case planning), 102 kWp (digital twin, voltage limit, +24 kWp beyond the existing PV in the shown case), 201 kWp (transformer 90 % only), 234 kWp (cable 90 % only) (Table 1) | T for Feeder 1 only (250 kVA shared with 4 other feeders): 0.31 / 0.41 / 0.80 / 0.94, derived by us. Customer count not stated | Schaeler, C., Strasser, K., Dambock, R., Schwefel, H.-P.C. (2021), EDCC 2021 Workshops, Springer, pp. 90-98. doi:10.1007/978-3-030-86507-8_9 (pre-print read). https://vbn.aau.dk/ws/files/445929658/DSOGri2021_GridPlanning_submitted.pdf |
| 8 | One LV feeder of a distribution transformer in Sao Paulo, Brazil (Brazilian utility data); 2023 | Overvoltage 1.05 pu [as cited in the paper] | Hourly power flows, four measured demand profiles, same irradiance for all PV, 100 scenarios | HC "about 30 %" (range 13.33-63.33 %) with spatially dependent adoption; "about 40 %" (range 16.67-63.33 %) with uniform Monte Carlo. Spatial dependence reduces HC by 10 % (percentage points of penetration, as printed) | **Not convertible**: HC is the percent of consumers with PV and the PV size per system ("the most common installed capacity in the city") is not given numerically. The granularity of the percentages suggests 30 consumers (our inference) | Villavicencio Gastelu, J., Leite, J.B., Melo Trujillo, J.D. (2023), LACCEI 2023 (21st), Buenos Aires. doi:10.18687/LACCEI2023.1.1.996. https://proceedings.laccei.org/index.php/laccei/article/download/3194/3189 |
| 9 | Existing European (Walloon, Belgium) three-phase LV network, 128 customers, 256 nodes, 250 kVA transformer | Energy spilled <= 5 % of potential PV production (inverter disconnection on overvoltage); voltage limits not read in the extraction | Weekly 30-min simulation, 500 random configurations per penetration, ELIA PV data | Network capacity "evaluated as a 45 % penetration rate for photovoltaic installations" (median risk 0.5); strict zero risk gives 15 %; 64 % if the substation power is the only KPI limit | 13 panels x 290 W = 3.77 kWp per installation; 45 % of 128 customers = 57.6 installations, about 217 kWp: T = 0.87 and C = 1.70 kW per customer, all derived by us | Benzerga, A., Mathieu, S., Bahmanyar, A., Ernst, D., "Probabilistic capacity assessment for three-phase low-voltage distribution networks", University of Liege, ORBi 2268/262549. https://orbi.uliege.be/bitstream/2268/262549/1/Benzerga2021Probabilistic.pdf. Venue, year and DOI **not read** (the file name suggests 2021); venue and DOI from Crossref are in section 11.9 |

Residual flags on the published rows: row 3, the value is read from Table 3 but the numeric threshold of the
performance index that defines "limit" is not printed in the paper; row 5, the limit v+ is read from a figure;
row 6, the normalization assumes node nominal power equals node demand; row 8, the consumer count is
inferred; row 9, venue and year are missing (see 11.9 for the Crossref record).

## 4. Denominators used to convert GridSense capacities to C and T

<!-- trace: parameters -->

| Network | Number of loads | MV/LV transformer rating | Origin |
|---|---|---|---|
| cigre_lv | 15 | three transformers of 500, 150 and 300 kVA (950 kVA in total) | network built with `make_network`, pandapower 3.5.4, 2026-12-05 |
| kerber_landnetz | 13 (8 kW each) | 160 kVA | `networks.py` description; built network |
| kerber_vorstadt | 146 (2 kW each, 292 kW in total) | 630 kVA | `networks.py` description; built network |
| simbench_lv_rural1 | 13 | 160 kVA | `networks.py` description; built network |
| simbench_lv_semiurb4 | 41 | 400 kVA | `networks.py` description; built network |
| simbench_lv_urban6 | 111 | 630 kVA | `networks.py` description; built network |
| lv_schutterwald | 1,506 | 14 transformers, 7290 kVA in total | `networks.py` description; built network |

These counts and ratings come from the network definitions, not from result rows. They are the "derived by us"
part of the C and T conversions.

## 5. GridSense values used

Protocol-v2 group A, deterministic, PRODIST M8 BT framework, minimum-load operating point (section 2). Total
nominal load is lambda divided into total PV, so it is not repeated here. Schutterwald runs with its own
default source voltage (SimBench grids with theirs; `source_vm_pu_default` in
`provenance/results-summary.csv`), the other networks at the 1.0 pu default.

| Network | Run | lambda | Total PV | Binding constraint |
|---|---|---|---|---|
| cigre_lv | A-cigre_lv-prodist_m8_bt | 1.164 {{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=lambda_max}} | 0.799 {{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=total_pv_mw}} MW | overvoltage, bus 16 |
| cigre_lv, EN 50160 envelope (provisional) | A-cigre_lv-en50160_envelope | 1.586 {{trace protocol=protocol-v2 run=A-cigre_lv-en50160_envelope method=deterministic field=lambda_max}} | 1.089 {{trace protocol=protocol-v2 run=A-cigre_lv-en50160_envelope method=deterministic field=total_pv_mw}} MW | transformer loading, trafo 0 |
| kerber_landnetz | A-kerber_landnetz-prodist_m8_bt | 1.297 {{trace protocol=protocol-v2 run=A-kerber_landnetz-prodist_m8_bt method=deterministic field=lambda_max}} | 0.135 {{trace protocol=protocol-v2 run=A-kerber_landnetz-prodist_m8_bt method=deterministic field=total_pv_mw}} MW | overvoltage, bus 14 |
| kerber_vorstadt | A-kerber_vorstadt-prodist_m8_bt | 2.453 {{trace protocol=protocol-v2 run=A-kerber_vorstadt-prodist_m8_bt method=deterministic field=lambda_max}} | 0.716 {{trace protocol=protocol-v2 run=A-kerber_vorstadt-prodist_m8_bt method=deterministic field=total_pv_mw}} MW | transformer loading, trafo 0 |
| simbench_lv_rural1 | A-simbench_lv_rural1-prodist_m8_bt | 2.266 {{trace protocol=protocol-v2 run=A-simbench_lv_rural1-prodist_m8_bt method=deterministic field=lambda_max}} | 0.181 {{trace protocol=protocol-v2 run=A-simbench_lv_rural1-prodist_m8_bt method=deterministic field=total_pv_mw}} MW | overvoltage, bus 4 |
| simbench_lv_semiurb4 | A-simbench_lv_semiurb4-prodist_m8_bt | 1.422 {{trace protocol=protocol-v2 run=A-simbench_lv_semiurb4-prodist_m8_bt method=deterministic field=lambda_max}} | 0.346 {{trace protocol=protocol-v2 run=A-simbench_lv_semiurb4-prodist_m8_bt method=deterministic field=total_pv_mw}} MW | overvoltage, bus 42 |
| simbench_lv_urban6 | A-simbench_lv_urban6-prodist_m8_bt | 1.570 {{trace protocol=protocol-v2 run=A-simbench_lv_urban6-prodist_m8_bt method=deterministic field=lambda_max}} | 0.693 {{trace protocol=protocol-v2 run=A-simbench_lv_urban6-prodist_m8_bt method=deterministic field=total_pv_mw}} MW | overvoltage, bus 18 |
| lv_schutterwald | A-lv_schutterwald-prodist_m8_bt | 1.289 {{trace protocol=protocol-v2 run=A-lv_schutterwald-prodist_m8_bt method=deterministic field=lambda_max}} | 4.166 {{trace protocol=protocol-v2 run=A-lv_schutterwald-prodist_m8_bt method=deterministic field=total_pv_mw}} MW | transformer loading, trafo 3 |

Full-load reference: cigre_lv deterministic, PRODIST, load x1.0 {{trace protocol=protocol-v4 run=K-cigre_lv-prodist_m8_bt-x1.0 method=deterministic field=params.load_scale}}
is `baseline_infeasible` (bus 35 at 0.912 {{trace protocol=protocol-v4 run=K-cigre_lv-prodist_m8_bt-x1.0 method=deterministic field=error}} pu with no PV), so GridSense has no capacity at full load.

Stochastic reference: cigre_lv, PRODIST, p10 critical lambda 0.453 {{trace protocol=protocol-v4 run=L-cigre_lv-prodist-n40 method=stochastic field=lambda_max}}
(a point estimate from n = 40 scenarios, seed 42; no interval is claimed, the interval was withdrawn).

Caveats inherited from the repository: the PRODIST lower edge is a rounded 0.92 (not 0.9182); the EN 50160
rows are provisional; the transformer loading limit of 100 % is an engineering assumption with no PRODIST
Module 8 source (see `docs/REGULATORY_MAP.md`), and it binds in several rows above, so those rows measure a
thermal limit rather than a voltage limit; all rows are n = 1 deterministic solves.

## 6. Comparison, row by row

"AtO" means apples-to-oranges. Published values are the ones of section 3; the GridSense values carry their
tags. Deviation = (GridSense - published) / published.

**6.1 Row 3 (Wajahat et al., CIGRE LV residential, 25 % loading, alternate-phase PV "APP") against cigre_lv.
NOT COMPARABLE.**
Published L 0.19. GridSense lambda 1.164 {{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=lambda_max}}
(PRODIST) and 1.586 {{trace protocol=protocol-v2 run=A-cigre_lv-en50160_envelope method=deterministic field=lambda_max}}
(EN 50160, provisional). The raw deviations are +513 % and +735 %, kept here for transparency; they are
**not deviations between like quantities**, for these reasons (page numbers are the printed "n of 17" of the
paper's PDF):

1. **The published 19 % is the limit of a performance index, not a hard voltage limit.** Eq. (5), p. 6, sums
   squared voltage deviations (normalised by DeltaV_max) and a squared voltage-unbalance term over all buses,
   with weight W = 20. The paper does not print the numeric permitted-region threshold (compliance is "well
   below unity", p. 6), the numeric DeltaV_max and VU_max, the rule that turns the index into the voltage
   magnitude and unbalance columns of Table 3 (p. 10), the bus voltage reached at the 19 % limit, or the
   unbalance share of the index.
2. **The index stops before a bus reaches 1.1 pu.** Fig. 5 and the text of p. 8 show buses still inside the
   paper's 10 % voltage-difference line at 30 % PV for DS1 and APP, while Table 3 stops them at 14 % and 19 %.
   This rests on Fig. 5 being the 25 % loading case, which was matched by eye to the no-PV voltages of Fig. 4
   and is not stated by the paper. So the 19 % is set by the index (with its unbalance term), not by a bus
   reaching 1.1 pu.
3. **The published network starts high.** With no PV, Fig. 4 (p. 7) shows buses already at about 1.05-1.07 pu
   at 25 % loading (read visually from a bar chart; the paper gives no table).
4. **The network is the residential-only variant.** A 200 kVA 20/0.4 kV transformer, loads R11 15, R15 72, R16 55,
   R17 15 and R18 47 kVA at pf 0.95 and no load on R1 (Table 2, p. 4); the transformer impedance and the base tap
   position are not printed. GridSense `cigre_lv` is the pandapower three-feeder network with a 500 kVA
   transformer_0 and a load on R1, and it uses hard limits on a balanced equivalent (1.05 pu PRODIST edge; in
   the EN 50160 row the binding constraint is transformer loading).
5. The load level (25 %) and the ratio definition (rated PV over rated load, Eq. 1) are the same in both, so
   they do not account for the difference.

Conclusion: a hard-limit capacity (GridSense PRODIST and EN 50160 criteria, transformer-bound in the EN 50160
case) is set against the threshold of an undisclosed performance index on a different network. This is a
**qualitative explanation**. No GridSense simulation was run on the residential-only network, and no number
here comes from one. The quantitative closure is the replication run of section 10, step 2, together with the
unprinted index threshold and transformer data from the authors. Row 3 is therefore classified as not
comparable and is not counted as a deviation to be explained numerically.

**6.2 Row 3 at 100 % loading (published L 0.56).** GridSense gives no capacity: `baseline_infeasible` at
x1.0 (section 5). The PRODIST lower edge is violated with no PV, whereas the published single-feeder network
does not hit the lower limit. The published 56 % is also a performance-index value (6.1). This is a missing value, not a deviation.

**6.3 Row 4 (Chillamcherla, CIGRE LV residential, 100 % feasible) against cigre_lv. Partly comparable.**
Published L >= 1.0 (a lower bound at the study target). GridSense 1.164 {{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=lambda_max}} and 1.586 {{trace protocol=protocol-v2 run=A-cigre_lv-en50160_envelope method=deterministic field=lambda_max}}: +16 % and
+59 % above the bound, consistent with it (GridSense >= bound). Not a deviation of a capacity against a
capacity. PV on R1 is not placed in the published study.

**6.4 Row 1 (ENWL real feeder, C 0.6 to 2.4 kW per customer; upper end used) against the panel. AtO.**
GridSense C is total PV (section 5) divided by the number of loads (section 4). Against 2.4:
Schutterwald 4.166 {{trace protocol=protocol-v2 run=A-lv_schutterwald-prodist_m8_bt method=deterministic field=total_pv_mw}} MW over 1,506 loads, +15 %;
Vorstadt 0.716 {{trace protocol=protocol-v2 run=A-kerber_vorstadt-prodist_m8_bt method=deterministic field=total_pv_mw}} MW over 146 loads, +104 %;
urban6 0.693 {{trace protocol=protocol-v2 run=A-simbench_lv_urban6-prodist_m8_bt method=deterministic field=total_pv_mw}} MW over 111 loads, +160 %.
Against the lower end 0.6, Schutterwald is +361 %.
Explanation for the deviations above 30 %: (a) source voltage: the ENWL transformer secondary is 1.05 pu while
the GridSense default is 1.0 pu, and the GridSense group H sweep on cigre_lv shows lambda falling from 1.164 {{trace protocol=protocol-v3 run=H-cigre_lv-prodist-src1.00 method=deterministic field=lambda_max}} at 1.00 pu to 0.477 {{trace protocol=protocol-v3 run=H-cigre_lv-prodist-src1.04 method=deterministic field=lambda_max}} at 1.04 pu, a fall of 59 % on the same network.
A 1.05 pu source is a plausible driver of most of the gap, but group H stops at 1.04 pu and no number is
claimed from it for the ENWL case (group P of the frozen `protocol/protocol-v5.json` covers 1.05 pu, see
`docs/SENSITIVITY_RESULTS.md`; its results are not used in this comparison). (b) Vorstadt is bound by
transformer loading, not by voltage (section 5), and the other panel networks are whole LV networks, whereas the
ENWL feeder is a long (2.2 km) voltage-limited feeder. (c) The published value comes from random PV size and
location (Monte Carlo) and is the point where problems "always" occur, whereas GridSense gives the last
feasible point under proportional allocation. (d) The published criterion is the EN 50160 weekly 95 %
statistic, GridSense uses an instantaneous 1.05 pu check.

**6.5 Row 2 (Hartvigsson et al., Germany, C 6.2 kW per household) against the panel. AtO.**
Deviations of GridSense C (same derivation): Vorstadt -21 %, urban6 +1 %, semiurb4 +36 %, landnetz +67 %,
rural1 +125 %, Schutterwald -55 %. GridSense total PV: semiurb4 0.346 {{trace protocol=protocol-v2 run=A-simbench_lv_semiurb4-prodist_m8_bt method=deterministic field=total_pv_mw}} MW over 41 loads;
landnetz 0.135 {{trace protocol=protocol-v2 run=A-kerber_landnetz-prodist_m8_bt method=deterministic field=total_pv_mw}} MW over 13 loads;
rural1 0.181 {{trace protocol=protocol-v2 run=A-simbench_lv_rural1-prodist_m8_bt method=deterministic field=total_pv_mw}} MW over 13 loads (Vorstadt, urban6 and Schutterwald as in 6.4).
Explanation for the deviations above 30 % (+36 %, +67 %, +125 %, -55 %): (a) a "load" in a SimBench grid is not a
household (rural1 has 13 loads of 2 to 14 kW, farms and houses), so kW per load is not kW per customer;
(b) GridSense uses a minimum-load snapshot with PV at full output and PV proportional to load, whereas the paper
uses measured annual profiles in which consumption offsets PV and equal-sized systems; (c) the paper's
overvoltage limit is 1.05 pu with the source at nominal, whereas GridSense uses the SimBench and Schutterwald
default source voltages of the networks; (d) Schutterwald (-55 %) is bound by transformer loading on a heavily
loaded network with 1,506 loads. The urban6 result (+1 %) is a **coincidence of unlike definitions and must not
be cited as validation.**

**6.6 Row 2 (Hartvigsson et al., UK, C 2.3 kW per household) against Schutterwald.** +20 %, within 30 %, but
a UK national average against a German grid. AtO.

**6.7 Row 6 (Swiss real grid, 630 kVA, 319 kW demand) against kerber_vorstadt (also 630 kVA, 292 kW).
AtO; useful as a bracket only.** GridSense lambda 2.453 {{trace protocol=protocol-v2 run=A-kerber_vorstadt-prodist_m8_bt method=deterministic field=lambda_max}}.
Against the fair end (L 0.94): +161 % on L and +139 % on T. Against the unfair end (L 2.63): -7 % on L and
-15 % on T. GridSense falls inside the published span, at its upper end.
Explanation for the +161 % and +139 %: (a) the published grid has 7 feeders and the weakest node sets the limit
when PV is forced equal per unit of node nominal power; GridSense allocates PV proportional to load, and the
Vorstadt network is transformer-bound at this operating point (PV exports up to the 630 kVA limit) and never
reaches a voltage limit; (b) the published study includes voltage at +-10 % with time series; (c) these are
different grids that happen to share a transformer size.

**6.8 Row 9 (Belgian 250 kVA, 128 customers, 45 % penetration) against the panel. AtO.**
On T, semiurb4 (400 kVA) deviates by -1 % and landnetz (160 kVA) by -3 %; these agreements are
**coincidences and are not validation**. On C, Schutterwald deviates by +63 %. Explanation: the published
criterion is energy spilled <= 5 % (curtailment-tolerant, an energy criterion) and the published 45 % is a median
over random configurations with inverters that disconnect, whereas GridSense uses an instantaneous
no-violation criterion at minimum load.

**6.9 Row 5 (Deakin et al., EU LV feeder, L 0.93 at 5 % risk) against the GridSense stochastic row. AtO.**
GridSense p10 lambda 0.453 {{trace protocol=protocol-v4 run=L-cigre_lv-prodist-n40 method=stochastic field=lambda_max}} (point estimate, n = 40, seed 42; no interval claimed, see section 5).
Deviation -51 %. Explanation: different networks; different adoption model (GridSense draws random adoption
per scenario and reports the p10 critical lambda, Deakin uses equal PV on a random 50 % of customers at 5 % risk
and tiny 0.3 kW loads); different voltage limit (1.05 pu against about 1.1 pu). Only the ordering "stochastic
lower than deterministic" is common to both. The deterministic GridSense panel has no row on the IEEE European
LV feeder, and the three-phase path is not cross-checked against OpenDSS (`docs/VALIDATION.md`).

**6.10 No comparison possible.** Row 7 (StwLan, Feeder 1 only): the existing 290.37 kWp of PV is part of
the network and GridSense removes existing PV, and the feeder is a subset of the transformer area. Row 8
(Sao Paulo): GridSense does not report a percent of customers and the PV size is not given; the only
qualitative common point is that overvoltage at 1.05 pu is the binding limit in both.

**6.11 Transformer-ratio view.** Published T sets: row 6 (0.476 to 1.33), row 9 (0.87), row 7 (0.31 to 0.94,
feeder only). The GridSense T of the panel networks, computed by us from the tagged total PV and the ratings
of section 4, overlaps all three published sets; that overlap is the only quantitative statement the data
supports. When the MV/LV transformer binds, T tends to 1 regardless of the network, which is also a warning
that transformer-loading binding hides voltage behaviour in Kerber Vorstadt and in the EN 50160 rows.

## 7. Sensitivities with no published counterpart

The v3 sensitivities (group G, PV power factor; group H, source voltage) have **no published value in the
sources read**, so nothing is compared for them. GridSense values for reference only: at PV power factor 0.95
lambda is 1.438 {{trace protocol=protocol-v3 run=G-cigre_lv-prodist-pf0.95 method=deterministic field=lambda_max}}
and at 0.92 it is 1.375 {{trace protocol=protocol-v3 run=G-cigre_lv-prodist-pf0.92 method=deterministic field=lambda_max}}
(both transformer-bound); source voltage values are in 6.4. What the literature read does support, qualitatively:
Hartvigsson et al. use a 1.05 pu upper voltage limit and the ENWL study a 1.05 pu transformer secondary; the
research rows record these as parameters and not as a finding on their relative weight. GridSense group H shows
that the source voltage changes the capacity strongly on cigre_lv (6.4).

## 8. What the comparison supports and does not support

Supports: (1) GridSense lambda, C and T are in the same order of magnitude as published LV values (roughly 0.6
to 2.4 kW per customer for real UK feeders, 2.3 to 7.2 kW for modelled national averages, 0.3 to 1.3 kW per kVA
of transformer); (2) the main drivers of the gaps named by the sources are the source voltage, the criterion
(statistical or curtailment-tolerant against instantaneous), the operating point, the allocation rule and
whether a transformer limit binds, and GridSense's own group H sweep shows a strong effect of the first;
(3) the two published CIGRE LV values (rows 3 and 4) use different criteria and are not comparable with each
other: the 19 % is the limit of a performance index and the >= 100 % is a lower bound at a study target, so neither
is a capacity on a like basis.

Does not support: validating any absolute GridSense capacity; claiming agreement with Hartvigsson et al. or
Benzerga et al. (coincidences); any statement for Kerber Landnetz/Vorstadt, SimBench or Schutterwald on the same
network (no published value found); any claim about three-phase, QSTS or the PRODIST DRP/DRC criterion (no
published value read for these); any claim about the power-factor sensitivity. The table is a plausibility
bracket with an explanation of why differences are expected, not a validation, and no real-measurement
validation of a GridSense network was done. The pandapower CIGRE LV variant (three 20/0.4 kV transformers)
differs from the single-feeder 200 kVA variants of rows 3 and 4; a faithful replication needs a
residential-only CIGRE run that does not exist in the repository.

## 9. Sources not verified (no number quoted from them)

Paywalled, blocked or not read; what the owner must download:

- Kerber (2011), "Aufnahmefaehigkeit von Niederspannungsverteilnetzen fuer die Einspeisung aus
  Photovoltaikkleinanlagen", TU Muenchen (Landnetz/Vorstadtnetz capacities, the natural source for two panel
  networks). The TUM mediatum server returned a bot-check page. Download
  https://mediatum.ub.tum.de/download/998003/998003.pdf and the results chapter on maximum PV per network type.
- Torquato et al. (2018), "A Comprehensive Assessment of PV Hosting Capacity on Low-Voltage Distribution
  Systems", IEEE Trans. Power Delivery 33(2) (50,000 Brazilian LV systems). Paywalled; only the FAPESP
  abstract page was found. Download the IEEE Xplore PDF (via CAPES access).
- Navarro-Espinosa and Ochoa (2016), IEEE TPWRS, doi:10.1109/TPWRS.2015.2448663. Not read (row 1 comes from
  the ENWL deliverable of the same authors). Download the IEEE Xplore PDF.
- Mulenga, Bollen, Etherden (2020), IJEPES 115, 105445 (review table of LV values). ScienceDirect returned a
  challenge page. Download the PDF via CAPES; it would give many secondary rows.
- Bollen and Ronnberg (2017), Energies 10(9), 1325; Koirala et al. (2022), RSER 155 (benchmark); Umoh et al.
  (2023), Energies 16(8) 3609. MDPI returned HTTP 403. Download the MDPI PDFs.
- Ebe et al. (2017), IEEE PowerTech, doi:10.1109/PTC.2017.7981017 (German grids, the 3.4 kW of row 2b). Not
  found openly. Download the IEEE Xplore PDF.
- Brazilian CBA/SBSE papers (for example https://www.sba.org.br/open_journal_systems/index.php/cba/article/view/3367).
  The server returned 503 and an empty file. Download the PDFs from sba.org.br, or Brazilian theses (UFRGS lume
  handle 10183/239994, UFC TCC 2025).
- Rothschedl (2023), TU Graz MSc thesis (Austrian real LV networks). Read partially; the results are
  scenario-based and no clean capacity number was extracted. Download is needed only if it is used.
- Read and excluded (not LV hosting-capacity values or no printed numbers): Taczi et al. (ICREPQ 2025,
  SimBench rural MV line), Alrushoud and Lu (arXiv 2004.10323, a 24 kV US feeder), Antic et al. (arXiv
  2307.09971, OPF case studies), Scheidler et al. (figures only).

## 10. Next steps (proposals, none done)

1. Download Kerber (2011) and Torquato et al. (2018): they have values on panel-type and Brazilian LV networks;
   add rows and compare on C and T.
2. Run, as a new dated protocol file (not part of the frozen protocols), a residential-only CIGRE LV (200 kVA,
   5 loads, PV only on R11-R18, source 1.0 pu, limits 0.9-1.1 pu, 25 % and 100 % load) to test rows 3 and 4
   directly.
3. Add the IEEE European LV feeder (three-phase) at pf 0.95 and source 1.05 pu to compare with Deakin et al.
   and ENWL; also run the panel at source 1.05 pu to test the explanation in 6.4.
4. In the dissertation report T next to lambda and flag every transformer-bound result.

## 11. Works added in the novelty review

Added 2026-12-15 from three local reading notes (git-ignored, not in the repository). The numbered rows 1 to 9 keep
their numbering and their content; two cells got a cross-reference to this section (the source cell of row 1 and of
row 9) and section 1 got one bullet. Nothing here is a new row: the works below add no value to the comparison of
sections 5 and 6, and no published figure is copied into a table. Figures that do appear are in prose, with the
caveat of the source. Each entry gives the citation as verified, a DOI or URL where the reading reached one (the
literal text "not verified" where it did not), what the work does, what it does not do relative to GridSense, and the
status of the reading (full text read, abstract only, metadata only). What a work "does not do" is stated only for
what was read; where the text was not read it says so, and no absence is inferred.

### 11.1 Bartecka, Barchi, Paska (2020)

- **Citation.** Bartecka, M., Barchi, G., Paska, J. (2020), "Time-Series PV Hosting Capacity Assessment with Storage
  Deployment", Energies 13(10), 2524, published 15 May 2020, open access (CC BY).
  doi:10.3390/en13102524. https://www.mdpi.com/1996-1073/13/10/2524/htm
- **Reading.** Full text read (MDPI HTML); bibliographic record checked in Crossref. The transformer rating and the
  numbers of the storage tables were taken from a page summary and not re-read.
- **Does.** On one real UK radial LV feeder of 131 buses (ENWL "Low Voltage Grid Models", modified by 30 added loads),
  three-phase OpenDSS driven from MATLAB, it compares a snapshot capacity with a time-series capacity over one typical
  week of 10-minute values. The time-series criterion is the EN 50160 weekly rule: a violation counts only if it
  appears in more than 5 % of the 10-minute segments of the week. The capacity is PV rated power as a percentage of
  rated load, the same ratio as the lambda of GridSense. The time-series capacity is higher than the snapshot capacity
  (about 120 % at rated load for the snapshot against 200 to 220 % for the time series, as printed). It also studies
  five battery placement strategies.
- **Does not (relative to GridSense).** One feeder, one synthetic typical week (loads from a mixture model, PV fitted
  to measurements from Bolzano), no seasons; no random-adoption Monte Carlo and no interval on the capacity (the 20
  repeats are for random battery placement only); no named or versioned criterion framework; no PRODIST, no Brazil, no
  benchmark panel; no data-availability or code statement was found in the page text; no traceability to runs.
- **Cautions.** The limit used for the capacity statement is 1.05 pu, while the EN 50160 text it quotes is +-10 %; the
  paper does not reconcile the two in the passages read. The figures above are one feeder, one limit and a percentage
  of rated load: not comparable with a GridSense capacity and not a row of section 3.
- **Bearing on GridSense.** It supports the premise that duration and snapshot criteria give different capacities, and
  shows the direction (duration above snapshot) for EN 50160. The difference between a duration criterion and a
  snapshot is therefore not a new finding of GridSense (`docs/POSITIONING.md`, section (f)). This paper is the
  "Bartecka (2020)" that the README and `docs/POSITIONING.md` previously cited as a statement by the authors.

### 11.2 ENWL / University of Manchester LVNS Deliverable 3.6 (row 1): what the full read added

This is the same document as row 1 (Navarro Espinosa and Ochoa, 2014); it is not a new entry. The PDF was downloaded
and read in full (text extraction). Additions to row 1:

- **Identity.** Title "Deliverable 3.6 'What-if Scenario Impact Studies based on real LV networks'", document ID
  UoM-ENWL_LVNS_Deliverable3.6v14, 61 pages, Low Carbon Network Fund Tier 1 project "LV Network Solutions", for
  Electricity North West Limited. The cover spells the first author "Espinoza" once; the body uses "Espinosa".
- **Date conflict.** The cover says 9 Sep 2014; the ENWL closedown page lists the University of Manchester appendices,
  this one as "Appendix I: What-if scenario impact studies based on validated and generic LV networks", all dated
  30 Jun 2014. Row 1 cites the PDF date (9 Sep 2014). The closedown report itself is also on the Ofgem site (link
  from a search, not opened).
- **Licence.** The footer of the PDF says "CONFIDENTIAL" with a copyright line for the two authors and the
  University of Manchester, although the file is publicly hosted. No reuse licence is stated: check before
  redistributing anything from it.
- **Method as read.** 128 real feeders built in OpenDSS from ENWL GIS data; 5-minute time series; penetration steps
  of 10 % of houses with 100 random runs per level; random siting and PV size; three-phase unbalanced power flow with
  single-phase house connections. The voltage check is per customer "according to EN 50160" on 5-minute daily
  profiles averaged to 10 minutes, with the sun profile drawn from the 30 sunniest days of the year. The text read
  applies a weekly standard to a single daily profile and does not say how the 95 % clause is applied per customer;
  no weekly profile was found. D3.6 must therefore not be described as a "weekly criterion" study.
- **Modelling lessons stated by the report itself.** "Utilization of single-phase (balanced) network and load
  representations underestimates the impacts of LCT", and low-resolution data (15, 30 and 60 minutes) also
  underestimate the impacts; one example in the report gives about 15 % of customers with voltage problems at 5-minute
  resolution against about 4 % at 60-minute resolution, for the same PV level. This bears directly on the balanced
  positive-sequence core of GridSense, which inherits the direction of the underestimation (no magnitude is claimed);
  see `paper/OUTLINE.md`, section 7.
- **Contrast with GridSense.** The contrast stated in `paper/OUTLINE.md` and in 6.4 is more precisely: D3.6 uses a
  daily time series with 10-minute averaging, unbalanced power flow and random PV size and site, whereas GridSense
  uses a snapshot or a series on a balanced positive-sequence model with load-proportional allocation.
- **Status.** Grey literature, not peer reviewed. Networks and load profiles were released by ENWL (May 2015, project
  page); no analysis code or reproducibility protocol was seen in the report. The peer-reviewed counterpart is
  Navarro-Espinosa, A. and Ochoa, L.F. (2016), "Probabilistic Impact Assessment of Low Carbon Technologies in LV
  Distribution Systems", IEEE Transactions on Power Systems, pages 2192-2203, May 2016,
  doi:10.1109/TPWRS.2015.2448663: metadata only (Crossref); the paper was not read, so it is not known which D3.6
  statements survived peer review.
- **DOI.** None: grey literature, a project report. URL of the PDF (the one of row 1):
  https://www.enwl.co.uk/globalassets/innovation/lvns/lvns-closedown/uom-appendices/university-of-manchester-appendix-i-lvns.pdf
- **Links.** Project page:
  https://www.enwl.co.uk/zero-carbon/smaller-projects/low-carbon-networks-fund/low-voltage-network-solutions/

### 11.3 Widen, Wackelgard, Paatero, Lund (2010): likely paper, content not verified

- **Likely citation.** Widen, J., Wackelgard, E., Paatero, J., Lund, P.D. (2010), "Impacts of distributed
  photovoltaics on network voltages: Stochastic simulations of three Swedish low-voltage distribution grids",
  Electric Power Systems Research 80(12), 1562-1571, December 2010. doi:10.1016/j.epsr.2010.07.007
- **Other candidate.** Widen, J. and Wackelgard, E. (2010), "A high-resolution stochastic model of domestic activity
  patterns and electricity demand", Applied Energy 87(6), 1880-1892, June 2010. doi:10.1016/j.apenergy.2009.11.006.
  It is said to be the demand model the first paper builds on (from a web-search summary, not verified), and it is the
  one to cite if the intended topic is high-resolution load series. Other works by the same first author surfaced in search results (a 2009 paper on
  load matching and an Uppsala thesis); they were not verified and not used.
- **Reading.** Metadata only (Crossref and OpenAlex). The abstract page and the open-access copies returned an error
  or a redirect, and OpenAlex has no abstract. **The content of the paper is not verified**: nothing about its
  findings may be quoted, and search-engine summaries of it were not used here.
- **Does (title level only).** Stochastic simulations of voltage impacts of distributed PV on three Swedish LV grids.
- **Does not.** Not verified: whether it defines a limit-based capacity metric, evaluates a duration criterion,
  publishes code, or covers Brazil, cannot be said from the metadata.
- **Action.** The owner must read the paper (doi above, through university access) before citing it, and decide which
  of the two candidates was meant.

### 11.4 Almeida Neto (2023): BDGD to LV networks in OpenDSS, not a hosting-capacity study

- **Citation.** Almeida Neto, J.C. de S. (2023), "Politicas publicas e modelamento da microgeracao fotovoltaica
  distribuida no cenario brasileiro", PhD thesis (Doutorado em Ciencias), Programa de Pos-Graduacao em Energia,
  Instituto de Energia e Ambiente, Universidade de Sao Paulo, corrected version, 288 pages; advisor R. Zilles.
  DOI: not verified (the catalogue landing page returned an error and no record page printing a DOI was reached).
  PDF read:
  https://www.teses.usp.br/teses/disponiveis/106/106134/tde-13042023-165219/publico/POLITICAS_PUBLICAS_E_MODELAMENTO_DA_MICROGERACAO_FOTOVOLTAICA_DISTRIBUIDA_NO_CENARIO_BRASILEIRO.pdf
- **Reading.** Full text downloaded and searched.
- **Does.** Studies overvoltage and transformer overload from PV microgeneration under the Brazilian net-metering
  policy (Lei 14.300). It builds five real LV networks from BDGD, one for each of five distributors, each behind one
  75 kVA transformer, loads them from BDGD energy and typical normalised curves per consumer class (average power
  from monthly energy over 8760 hours), places PV in proportion to consumption in one scenario that compensates 100 %
  of the consumed energy, and solves with OpenDSS against the PRODIST Module 8 voltage bands and transformer loading.
  Its tables list the BDGD entities it uses, which is a ready cross-check list for the GridSense loader against a real
  export. It also proposes an analytic algorithm that redistributes transformer capacity among consumer units, compared
  with OpenDSS. A program applying its routine to BDGD data is listed as future work.
- **Does not (as read).** No hosting-capacity search (a single compensation scenario, no search for a maximum PV size);
  no stochastic adoption; no year-long QSTS (typical-day hourly curves); no duration criterion (no DRP or DRC in the
  text); no EN 50160 or ANSI reading; no pre-registered protocol or traceability; no open code mentioned; five
  networks, one per utility, and no benchmark panel; phase modelling not checked. "Hosting capacity" occurs once, inside
  a reference title: the thesis is not framed as a hosting-capacity study, and a sentence saying that it "computes
  hosting capacity" would be wrong.
- **Bearing on GridSense.** It shows that BDGD-built LV transformer studies exist in the Brazilian literature, so
  GridSense claims no novelty in BDGD-to-power-flow conversion (`docs/STATE_OF_THE_FIELD.md`, section 3). Its maximum
  end-of-line voltages are a Brazilian data point on where overvoltage binds, not a hosting-capacity value, and they
  do not enter any comparison table.
- **Not to be confused with** Almeida, D.C. de (2023), MSc dissertation, UNIFEI, "Estudo dos efeitos eletricos da
  miniusina fotovoltaica da UNIFEI na rede de distribuicao": keyword "Capacidade de Hospedagem", BDGD and OpenDSS, but
  a 13.8 kV medium-voltage feeder, not LV and not "Almeida Neto". Abstract and first pages only.
  https://repositorio.unifei.edu.br/jspui/bitstream/123456789/4034/1/Disserta%c3%a7%c3%a3o_2024051.pdf

### 11.5 Abud (2023): ambiguous, content not verified

The author is T.P. Abud (Universidade Federal Fluminense). Several works could be meant by "Abud 2023"; the owner must
say which sentence the citation supports.

- **A. PhD thesis (UFF, 2023)**, "Um modelo de Bass modificado para calcular a capacidade de alojamento da geracao
  distribuida FV em redes de BT". Title, year and abstract content were seen only in search-engine snippets of
  https://www.ppgeet.uff.br/site/wp-content/uploads/2023/10/Tese_Tiago_Pires_Abud.pdf, which returned HTTP 404 on
  2026-12-15. DOI or handle: not verified. **The owner must obtain the thesis.**
- **B. Review.** Abud, T.P., Augusto, A.A., Fortes, M.Z., Maciel, R.S., Borba, B.S.M.C. (2023), "State of the Art
  Monte Carlo Method Applied to Power System Analysis with Distributed Generation", Energies 16(1), 394 (online 29
  Dec 2022, issue year 2023). doi:10.3390/en16010394. Full text read: a review of more than 90 articles, mostly on
  Monte Carlo inside stochastic optimisation; hosting capacity appears in the introduction and as one row of a
  classification table. No hits for BDGD, PRODIST, QSTS or a duration criterion; it proposes no method and no data.
- **C. Journal form of A.** Abud, T.P., Cataldo, J.M., Maciel, R.S., Borba, B.S.M.C. (2022), "A modified Bass model to
  calculate PVDG hosting capacity in LV networks", Electric Power Systems Research 209, 107966.
  doi:10.1016/j.epsr.2022.107966. Metadata verified (Crossref); abstract not read.
- **D.** Abud, T.P., Maciel, R.S., Borba, B.S.M.C. (2024), "Improved Monte Carlo techniques for distributed generation
  impact evaluation", Electrical Engineering 106(6), 7167-7179. doi:10.1007/s00202-024-02336-5. Metadata only.
- **What snippets say about A and C (secondary, not verified).** A Bass diffusion model combined with Monte Carlo to
  assess PV adoption in LV networks, adoption modelled per consumer from an economic analysis on a real Brazilian
  feeder, with OpenDSS runs. Whether they use BDGD or PRODIST, publish code, or evaluate a duration criterion is not
  stated in any snippet and is not verified: do not write that they do not.
- **Bearing on GridSense.** An examiner may ask why GridSense draws adoption at random when a Brazilian thesis models
  it as a diffusion process. GridSense's stochastic estimator is a stated, bounded choice, not a claim about adoption
  dynamics; this belongs in the limits of the paper (`paper/OUTLINE.md`, section 7).

### 11.6 Wang et al. (2022): DISCO

- **Citation.** Wang, W., Thom, D., Sedzro, K.S., Abraham, S.A., Yao, Y., Gu, J., Ghosh, S. (2022), "PV Hosting
  Capacity Estimation: Experiences with Scalable Framework", 2022 IEEE 49th Photovoltaics Specialists Conference
  (PVSC), pages 967-971, NREL/CP-6A40-81851. doi:10.1109/PVSC48317.2022.9938653 (DOI from the OSTI and Crossref
  records; the IEEE page was not opened). Preprint: https://docs.nlr.gov/docs/fy22osti/81851.pdf ; OSTI
  https://www.osti.gov/biblio/1913968
- **Tool.** DISCO, repository https://github.com/NatLabRockies/disco (formerly github.com/NREL/disco), BSD-3-Clause
  licence, OpenDSS based, with PyDSS and the JADE job runner; documentation at https://natlabrockies.github.io/disco/.
  Repository facts as seen on 2026-12-15: release v0.6.0, last push 2026-11-02. The date of the rename is not verified.
- **Reading.** Preprint read in full; the repository documentation, the licence file and two source files
  (`disco/postprocess/hosting_capacity.py` and `disco/postprocess/config/hc_thresholds.toml`) read. The code was not
  executed. The source of the dynamic thresholds, Jain et al. (2020), Applied Energy 280, 115633, was not read.
- **Does.** The documentation describes snapshot hosting capacity and snapshot impact analysis, dynamic hosting
  capacity by quasi-static time series (voltage, thermal, PV curtailment, regulator and capacitor operations, losses),
  dynamic impact analysis, and an upgrade-cost analysis (thermal and voltage upgrades from an equipment catalogue)
  with a cost-benefit flag in the pipeline. The paper's method is a stochastic Monte Carlo of PV scenarios (close,
  random and far placement, incremental by penetration level) evaluated at multiple snapshot points, with the worst
  case taken. Its case study runs the snapshot method only, on a large synthetic set of feeders (SMART-DS, San
  Francisco area); the dynamic method is described there as future work. Default limits in the code: voltage 0.95 to
  1.05 pu, counters of violations bounded by a threshold of 350 whose meaning was not verified, and 150 % instantaneous
  and 120 % moving-average loading for lines and transformers. The output is a minimum and a maximum capacity per feeder
  over the samples and a violation frequency, not a quantile with an interval. It runs in parallel on a cluster and
  stores results in SQLite.
- **Does not (as read; not found, not searched exhaustively).** No named, versioned regulatory frameworks (no PRODIST
  Module 8, EN 50160 or a weekly percentile criterion): the duration criterion is a count or moving average, not
  "95 % of the time per week"; no benchmark panel of LV networks; no pre-registered protocols and no tracing of a
  result to a commit and an input hash were seen; no BDGD or Brazil (a generic OpenDSS input could in principle
  receive a BDGD conversion: an inference, not verified).
- **Bearing on GridSense.** It contradicts any sentence of the form "no open tool does stochastic or QSTS hosting
  capacity". The reading note expects DISCO to be stronger than GridSense on upgrade costs, scale (parallel
  execution) and maturity, and an examiner may say so. The note also lists native three-phase modelling through
  OpenDSS and volt-var and volt-watt controls in QSTS among the expected strengths, but not as verified capabilities:
  they are not verified in the reading notes (the three-phase point is an inference from OpenDSS). The differences that remain are of
  design: named versioned frameworks with a duration or percentile rule, LV benchmark networks, frozen protocols and
  traceability, and a run on one machine. See `docs/STATE_OF_THE_FIELD.md`, section 8.

### 11.7 Duque et al. (2024): reference not identified

Reference not identified; the owner must supply the citing sentence or the source (a reference list, a talk, the
first name or country of the author). A "Duque" used as a second surname would be indexed under another first author.
No work with a first author Duque on PV hosting capacity or integration dated 2024 was found in five web searches and
in Crossref and OpenAlex queries covering mid-2023 to mid-2025. Two items surfaced that match neither the author
position nor the year, and **neither is to be cited as "Duque 2024"**: Salazar Duque, E.M. et al. (2023), "Risk-Aware
Operating Regions for PV-Rich Distribution Networks Considering Irradiance Variability", IEEE Transactions on
Sustainable Energy, doi:10.1109/TSTE.2023.3281890; and Davila-Sacoto, M. et al. (2023), Electronics 12(11), 2415,
doi:10.3390/electronics12112415 (Duque-Perez is the fourth author). Both: metadata only, content not verified. Nothing
in the repository cites this reference.

### 11.8 Mousa (2024): ambiguous

- **Likely citation (moderate to high confidence; the owner must confirm).** Mousa, H.H.H., Mahmoud, K., Lehtonen, M.
  (2024), "A Comprehensive Review on Recent Developments of Hosting Capacity Estimation and Optimization for Active
  Distribution Networks", IEEE Access 12, 18545-18593, published 29 Jan 2024, open access (CC BY).
  doi:10.1109/ACCESS.2024.3359431
- **Reading.** Full text read (open copy at Aalto University, text extracted); Crossref record checked.
- **Does.** A narrative review of definitions of hosting capacity, performance indices, methods (deterministic,
  stochastic, time series, streamlined, optimisation, data driven) and of commercial and open tools (PowerFactory,
  Sincal, OpenDSS, NEPLAN, CYME, Synergi), covering DER, storage, EVs and multi-energy systems. It lists voltage
  standards as bands (EN 50160 +-10 %, ANSI C84.1 +-5 %, and others).
- **Does not.** No method, network, data or code of its own, and no benchmark panel. A text search of the PDF found no
  pandapower and no DISCO. The voltage standards appear as bands without the weekly percentile condition of EN 50160;
  nothing on PRODIST, DRP and DRC, or Brazil. A statement that dynamic hosting capacity can be well above the static one
  rests on an internal source that was not traced: do not cite a number from it.
- **Bearing on GridSense.** A safe use is as an overview of tools and methods, and as support for "the literature
  treats standards as fixed bands"; no numbers. Its weakness for an examiner is broad coverage with secondary citations.
- **Other 2024 works of the same group (Crossref record only, content not read).** "Maximizing Hosting Capacity of
  Single-Phase Rooftop PVs in Unbalanced Distribution Systems", ISGT Europe 2024,
  doi:10.1109/isgteurope62998.2024.10863687; "Coordinated Allocation of PV and Capacitors with Var Capability for
  Voltage Unbalance Mitigation in LV Distribution Grids", ISGT Europe 2024, doi:10.1109/isgteurope62998.2024.10863754
  (abstract seen in a search snippet only); a MEPCON 2024 paper on PV and DSTATCOM, doi:10.1109/mepcon63025.2024.10850462.

### 11.9 Benzerga et al. (2025): a definition of hosting capacity; and the 2021 row

- **Citation.** Benzerga, A., Bahmanyar, A., Derval, G., Ernst, D. (2025), "A Unified Definition of Hosting Capacity,
  Applications, and Review", IEEE Access 13, 7819-7836 (received 31 Oct 2024, published 23 Dec 2024, volume year
  2025), open access (CC BY). doi:10.1109/ACCESS.2024.3521223. Open copy:
  https://orbi.uliege.be/bitstream/2268/315915/1/A_Unified_Definition_of_Hosting_Capacity_Applications_and_Review.pdf
- **Reading.** Full text read (ORBi copy); Crossref record checked. The IEEE page was not opened.
- **Does.** A general mathematical definition of hosting capacity in terms of scenarios, feasible and "safe"
  penetrations, with variants (first violation, a share of scenarios with violations, all violations), reformulating
  earlier definitions (including Dubey et al. with OpenDSS). It allows a violation criterion to require consecutive
  steps and a probability threshold, and it gives a worked example on a 5-customer pandapower network. It states, in its
  review, that most studies are static and do not consider duration. No code or data statement was seen.
- **Does not.** It is not a tool or an estimator and prescribes no computation; it defines no regulatory frameworks, no
  Brazilian case, no protocol, reproducibility scheme or panel.
- **Bearing on GridSense.** It supplies vocabulary that covers the three estimators of GridSense (snapshot as
  time-invariant, stochastic as sampled scenarios, QSTS as a series with an aggregation) and frames the duration
  criterion as a case of the formalism. It supports "duration is little treated" in the literature read. A planned
  table in the paper maps each GridSense estimator to the elements of that definition (`paper/OUTLINE.md`, section 3.1).
- **Same group, 2024.** Benzerga, A. et al., "Combined PV-EV-HP Hosting Capacity Analysis of a Belgian Low-Voltage
  Distribution Network", AUPEC 2024, doi:10.1109/aupec62273.2024.10807566 (open copy on ORBi, read). It uses
  15-minute series on a reconstructed Belgian network, attributes a 0.95 to 1.05 pu band to EN 50160, and states that
  the EN 50160 duration limit (10-minute mean) is not considered. A 2024 thesis of the first author at the University
  of Liege (ORBi 2268/323245) was seen in a search listing only: not verified.
- **Row 9 (Benzerga et al., 2021), venue and DOI.** Crossref resolves the exact title to the 15th International
  Conference on Compatibility, Power Electronics and Power Engineering (CPE-POWERENG 2021), 14 Jul 2021,
  doi:10.1109/CPE-POWERENG50821.2021.9501226. **From Crossref, IEEE page not opened; venue and DOI not confirmed by
  reading the paper**, which is why row 9 still says "not read". The energy-spilled criterion and
  the 45 % penetration of row 9 were not re-read and stay as they are in section 3.

### 11.10 To read before citing

- **Felber et al. (2024)**, "Data-Driven Approach for Distributed Generation Impacts Assessment in the Brazilian
  Regulatory Framework", Journal of Control, Automation and Electrical Systems 35(5), 935-948,
  doi:10.1007/s40313-024-01120-x. Crossref metadata verified; a search snippet says it turns BDGD into OpenDSS
  feeder models. **Content not read: it must be read before any sentence about a gap in BDGD-to-power-flow work or in
  Brazilian distributed-generation impact studies.** Two Brazilian undergraduate theses surfaced the same way
  (UnB 2024, Madeiro de Carvalho; UFC 2025, Santos): snippets only, not read.
- **The label of the EN 50160 band.** Three secondary readings differ: the group of Benzerga calls 0.95 to 1.05 pu
  "EN 50160"; Mousa et al. list +-10 %; Bartecka et al. quote +-10 % in the text and use 1.05 pu in the results.
  None of them is the standard, which the repository has not read (`to_verify`). Compare all three with the text of
  EN 50160 and with `docs/REGULATORY_MAP.md` before any of these labels is repeated.
- **Owner reading list, in order:** the Widen paper (11.3); the Abud thesis and the journal paper EPSR 209, 107966
  (11.5); Navarro-Espinosa and Ochoa (2016) (11.2); Felber et al. (2024); Jain et al. (2020) for the dynamic thresholds
  of DISCO (11.6); the meaning of "Duque 2024" (11.7).
