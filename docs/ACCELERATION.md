# Batched power flow (Phase 8)

The duration-criterion QSTS (`--qsts-criterion prodist_m8_drp_drc`, `en50160_weekly`,
`prodist_m8_zero_tolerance`) can run on a batched solver written in PyTorch:

```
python scripts/run_hosting_capacity_study.py --network simbench_lv_rural1 --methods qsts \
    --qsts-network-profiles --qsts-start 2016-01-04 --qsts-days 357 \
    --qsts-criterion prodist_m8_drp_drc --qsts-backend torch --device auto
```

`--device auto` uses a GPU when PyTorch sees one and the CPU otherwise. pandapower
remains the default backend and the reference.

## What changes and what does not

| | pandapower backend | torch backend |
|---|---|---|
| Criterion, PV attribution, weekly sweep (`duration.py`) | same code | same code |
| Result type and fields | `QstsDurationResult` | the same, plus `backend`, `backend_info` |
| Power flow | sparse Newton-Raphson, one operating point per call | fixed point on the bus impedance matrix, a whole batch per call |
| Search per window | bracket, shrink, bisect a few steps (built to *avoid* power flows) | every daylight step evaluated at each trial; every event threshold bisected in parallel |
| Networks | everything pandapower supports | balanced; lines, two-winding transformers, shunts, switches, constant-power loads and static generators, several external grids |

The model is not written from scratch: it is read from the admittance data pandapower
builds for one reference power flow (`accel/model.py`), and it must reproduce that
power flow before it is used (`check_tolerance`, default 1e-6 pu) — otherwise the run
stops with `UnsupportedNetworkError` and the pandapower backend has to be used.
Refused explicitly: voltage-controlled generators, voltage-dependent (ZIP) loads,
three-winding transformers, tap-dependent impedance, controllers, storage/ward
elements and three-phase unbalanced networks.

## Agreement with pandapower

* **Per power flow:** voltages agree to about 1e-8 pu and loadings to about 1e-4 % on
  the network panel (pandapower's own convergence tolerance is the limit).
  `tests/test_accel_solver.py` enforces 1e-7 pu.
* **Per study:** both backends report the lower end of a bracket of width
  `<= --tolerance` around the same threshold, reached by different bisection
  sequences. Capacities therefore agree **within the tolerance**, not bit for bit.
  `tests/test_qsts_batched.py` enforces it on three network/criterion pairs.
* **Censored windows** (no exceedance found): the pandapower backend reports the cap
  it would have tried next, the torch backend the largest penetration it actually
  evaluated. Both are lower bounds and both are flagged `bounded = false`.
* **Non-convergence** is treated as a violation by both. The penetration at which a
  solver stops converging is not the same for the two iterations; it lies far above
  the voltage limits on the panel, so it does not decide any capacity there. A result
  whose binding step did not converge should be read with that in mind.

Because power flows are cheap on this backend, a tighter search costs little:
`--tolerance 0.001` is practical here and removes most of the bracket width.

## Precision

`--torch-dtype float64` (default) is the only setting for reported results.
`float32` is faster on consumer GPUs but accurate to about 1e-5 pu, which is larger
than the event margin of the studies (1e-6 pu): an event can flip. Use it to explore.

## Installing PyTorch

CPU only (works everywhere, already a large speed-up):

```
pip install -e "simulator[gpu]"
```

GPU (NVIDIA): install the CUDA build **before** the line above, with the command the
selector at <https://pytorch.org/get-started/locally/> gives for your system
(Windows / Pip / your CUDA version). Then check:

```
python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

Use a Python version for which PyTorch publishes CUDA wheels for your platform
(3.12 at the time of writing). `--device cuda` fails with a clear message when
PyTorch cannot see a GPU; `--device auto` silently falls back to the CPU and records
the device that actually ran in `backend_info`.

### AMD GPUs (ROCm)

ROCm builds of PyTorch expose AMD GPUs through the same `torch.cuda` API, so the
device is still called `cuda` and no code changes. `backend_info` records
`gpu_backend: "rocm"` and the HIP version, so a result says which kind of GPU
produced it.

* **Windows 11:** AMD publishes PyTorch wheels for a short list of Radeon RX 7000 /
  9000 cards and Ryzen AI APUs, with Python 3.12 and a matching Adrenalin driver.
  Follow AMD's "PyTorch via PIP installation" page for Windows and the Windows
  support matrix (both under rocm.docs.amd.com, "ROCm on Radeon and Ryzen"),
  installing the ROCm SDK wheels and `torch` from `repo.radeon.com` **before** this
  project. Cards outside the list (for example the RX 6000 series) are not supported
  on Windows.
* **Linux:** ROCm supports more cards; install the ROCm build of PyTorch following
  the ROCm documentation for your distribution and card.

Step-by-step instructions, including how to keep pip from replacing the ROCm build
with a CPU one, are in [`SETUP.md`](SETUP.md).

**Precision on consumer GPUs.** Reported results use `float64`. Consumer Radeon and
GeForce cards execute `float64` at a small fraction of their `float32` rate, so on
the small feeders of the panel a good CPU is often as fast. Measure before choosing:

```
python scripts/check_environment.py      # checks GPU == CPU in float64, times both, recommends a device
```

**Choosing the device for a frozen protocol.** The protocol runs ask for
`--device auto`. Set `GRIDSENSE_DEVICE=cpu` (or `cuda`, `cuda:1`) to send them to a
chosen device without editing the protocol file, whose hash is recorded with every
result. An explicit `--device` on the command line always wins.

## Benchmark

```
python scripts/benchmark_power_flow.py                       # per power flow, panel
python scripts/benchmark_power_flow.py --end-to-end cigre_lv # one PRODIST week, both backends
```

`--runs N` (default 3) repeats the pandapower and OpenDSS timing and reports the median;
`--repeats` does the same for the batched solves. Without PyTorch the batched solver is
skipped and reported as "not measured" (`--end-to-end` needs it).

The script reports pandapower's time per power flow (and whether numba is installed),
the batched solver's time per operating point for each batch size, device and
precision, and the largest voltage difference to pandapower. Two effects are kept
apart on purpose:

* **algorithm** — batched matrix products instead of one sparse solve per point; this
  is available on a CPU;
* **hardware** — the same batched algorithm on a GPU.

On small feeders (tens of buses) the CPU is expected to be as fast as a GPU or faster,
because a batch is a few megabytes and the transfer dominates. The GPU pays off with
large networks (thousands of buses, where the dense products are the cost) and large
batches. Report measured numbers from your machine, with the baseline stated
(pandapower with numba), not the numbers of this page.

The per-power-flow accuracy (largest voltage difference to pandapower, per network) is
quoted below only from a committed benchmark report (see "Batched solver on a GPU
machine"). The capacities of the two backends are not quoted on this page: the script
writes them, with the git commit and the device that ran, to
`data/validation/benchmark-<UTC date>.json`
(`python scripts/benchmark_power_flow.py --end-to-end cigre_lv`), and a capacity is cited
here only with a `source=validation` trace tag to that report.

### Three engines on three network sizes

The script also times OpenDSS (`opendssdirect`) on the same operating points. The
circuit is translated once; each point sets the load and PV kW, solves and reads the
voltages of the scope buses, so the per-power-flow cost is comparable with the
pandapower column (translation is not counted). `--no-opendss` skips it. The largest
voltage difference to pandapower is 3.7e-5 pu or less on these three networks (the two
engines model the transformer magnetising branch slightly differently, see
`gridsense_sim/validation/opendss.py`). `lv_schutterwald` (14 external grids) is not
translated by that module and is reported as "not supported", not timed.

Measured on one machine in one session (machine-dependent, no frozen protocol; the table is
marked `<!-- trace: timing -->` rather than tagged to a validation report):

* hardware: 13th Gen Intel Core i5-1335U (12 logical CPUs), WSL2 (Linux 6.18.58.1-microsoft-standard-WSL2), no GPU;
* software: Python 3.14.4, numpy 2.4.6, scipy 1.18.1, pandapower 3.5.6 with numba 0.68.1,
  opendssdirect.py 0.9.4 on dss-python 0.15.7 (DSS C-API backend 0.14.5);
* method: mean wall time per power flow over 30 random operating points (seed 0, after one
  warm-up solve); the value is the median of 3 such runs (`--runs 3`, the default), for
  pandapower and for OpenDSS alike;
* raw output: `provenance/benchmarks/power_flow_20261206T123617Z.json` (git commit `99b624b`, clean tree).

<!-- trace: timing -->

| network | buses | pandapower (ms / power flow) | OpenDSS (ms / power flow) | batched solver, torch CPU, batch 1008 |
|---|---:|---:|---:|---:|
| `kerber_landnetz` | 15 | 19.6 | 0.13 | not measured here (PyTorch not installed in this session) |
| `simbench_lv_urban6` | 59 | 23.4 | 0.67 | not measured here (PyTorch not installed in this session) |
| `kerber_vorstadt` | 294 | 22.9 | 2.13 | not measured here (PyTorch not installed in this session) |

On networks of this size OpenDSS is roughly one to two orders of magnitude faster per power
flow than a pandapower `runpp`, and its cost grows with the network. Without PyTorch the
script still times pandapower and OpenDSS and prints the batched solver as "not measured".
The table is the output of
`python scripts/benchmark_power_flow.py --networks kerber_landnetz simbench_lv_urban6 kerber_vorstadt --batch-sizes 1008 --runs 3 --output-dir provenance/benchmarks`
(the committed JSON above). The batched solver was not timed in that session; it was
timed with the same command on a machine with PyTorch, see "Batched solver on a GPU
machine" below.

<!-- trace: timing -->

| study | pandapower backend | torch backend (CPU) |
|---|---:|---:|
| `cigre_lv`, one synthetic PRODIST week (1008 readings), DRP/DRC | 74 s, 2845 power flows | 0.5 s, 10761 power flows |
| `simbench_lv_semiurb4`, own profiles, 14 days, DRP/DRC (whole command) | 87 s | 13 s |
| `simbench_lv_rural1`, own profiles, 357 days, tau = 0 (whole command) | not re-run here (protocol-v1 run D) | 14 s |

The torch backend runs *more* power flows (it bisects every event instead of a few
steps) and is still faster. The last two rows include start-up (imports, reading the
SimBench profiles), which is most of the torch time. The annual pandapower reference
was not re-run during development, so that row has no measured agreement yet.

### Batched solver on a GPU machine

The same command was run on a second machine that has PyTorch (ROCm build) and a GPU. The
machine-dependent timings below come from the committed report
`provenance/benchmarks/power_flow_20261206T143543Z.json` (added in git commit `f90345c`;
the report records the run at git commit `3b474d6`, clean tree, created 2026-12-06T14:34:53+00:00).
Values are copied from its `per_power_flow` entries and rounded. The accuracy columns are
the largest absolute voltage difference to pandapower (`opendss_max_abs_dv_pu` and the
batched entries' `max_abs_dv_pu`).

* hardware: Windows-11-10.0.26300-SP0, AMD64 Family 25 Model 33 Stepping 2 (AuthenticAMD),
  16 logical CPUs, 8 torch CPU threads; GPU: AMD Radeon RX 9060 XT (torch device `cuda`,
  ROCm/HIP backend, HIP 7.2.53211-158bd99533);
* software: Python 3.12.10, numpy 2.4.6, scipy 1.18.1, pandapower 3.5.6 with numba 0.68.1,
  torch 2.9.1+rocm7.2.1, opendssdirect.py 0.9.4 on dss-python 0.15.7, pandas 2.3.3,
  simbench 1.6.3;
* method: pandapower and OpenDSS as above (30 operating points, seed 0, median of 3 runs);
  batched solver with batch 1008, float64, median of 5 timed repeats.

<!-- trace: timing -->

| network | buses | pandapower (ms / PF) | OpenDSS (ms / PF) | OpenDSS max dv vs pandapower (pu) | batched CPU (us / PF) | batched CPU max dv (pu) | batched GPU (us / PF) | batched GPU max dv (pu) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `kerber_landnetz` | 15 | 27.8 | 0.24 | 3.7e-5 | 4.8 | 3.4e-8 | 5.5 | 3.4e-8 |
| `simbench_lv_urban6` | 59 | 32.6 | 1.14 | 2.0e-5 | 19.9 | 2.6e-9 | 6.5 | 2.6e-9 |
| `kerber_vorstadt` | 294 | 32.8 | 3.50 | 1.1e-5 | 111.9 | 9.1e-9 | 18.0 | 9.1e-9 |

These are not comparable with the first table: another machine, another operating system
and another Python. Within this table the batched solver agrees with pandapower to 3.4e-8 pu
or better on these three networks, and the GPU is faster than the CPU only on the two larger
networks, as expected from the discussion above.

## Acceptance: protocol v2

`protocol/protocol-v2.json` is `protocol-v1` with `--qsts-backend torch` added to the
19 runs that use a duration criterion (`scripts/derive_protocol.py`; the v1 file is
not touched). Same networks, same data, same criteria:

```
python scripts/run_protocol.py --protocol protocol/protocol-v2.json --list
python scripts/run_protocol.py --protocol protocol/protocol-v2.json
python scripts/compare_protocols.py data/protocol-v1 data/protocol-v2 --only-backend-changes
```

Results go to `data/protocol-v2/`. The acceptance criterion for the solver is that
every duration-QSTS capacity of v2 agrees with the corresponding v1 capacity within
the protocol tolerance (0.01). Runs with a three-phase network (group B) and the
deterministic and stochastic methods still use pandapower.

## Limits of this phase

* Balanced networks only. The three-phase path (`runpp_3ph`) is not batched; Brazilian
  LV feeders with many single-phase consumers are therefore modelled as balanced
  (see `docs/BDGD.md`).
* Only the duration-criterion QSTS is accelerated. The deterministic and stochastic
  methods and the classic `zero_tolerance` QSTS use pandapower.
* Dense matrices: memory grows with (injection buses) x (buses + branches). Fine for
  LV networks up to a few thousand buses; a medium-voltage feeder with tens of
  thousands of buses needs a sparse formulation.
