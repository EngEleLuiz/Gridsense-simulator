# Curtailment metrics (item A13)

Module: `simulator/gridsense_sim/hosting_capacity/curtailment.py`. It is an
additive, opt-in estimator: no existing function, protocol file or result row
changes, and no study runner calls it. Its contract is in the module docstring;
this page is the short version.

## What it answers

If every PV bus may export at most a fixed number of kW, how much of the
available PV energy is lost, in how many hours, and how much PV can be installed
before the loss passes a tolerance?

## Definitions and units

The same definitions and units are in `curtailment.METRICS` (machine readable)
and in the `metrics` block of `curtailment.result_to_dict`.

<!-- trace: parameters -->
| Metric | Definition | Unit |
|---|---|---|
| `curtailed_energy_share` | Energy not injected under the per-bus export cap divided by the available PV energy over the study period. Energy is the sum over buses and time steps of power times step duration. Available is what the same PV would inject without the cap, at the same installed capacity. | dimensionless fraction from 0 to 1 (also given in percent) |
| `hours_curtailed` | Number of time steps in which any bus is curtailed, times the step duration in hours. | hours |
| `hosting_capacity_at_tolerance` | Largest installed capacity whose curtailed energy share is at most the tolerance (0 %, 3 % and 5 % by default). | `lambda_` (total PV / total nominal load, dimensionless) and kW |

The step duration is `24 / steps_per_day` hours. The kW value is
`lambda_ x total_base_mw x 1000`. Each capacity carries the bisection flags
`bounded` and `resolved` of `search.py`. If the tolerance is never exceeded
within the search limits, the result says `bounded = false` and gives **no**
capacity (`null`): the last feasible value is never reported as a capacity
(review finding N1).

## Modes

| Mode | Status |
|---|---|
| `export_cap` (default) | Implemented. |
| `voltage_limited` | Name accepted, raises `NotImplementedError` (see below). |

### Export cap

Each PV bus has an absolute cap in kW (one scalar for every PV bus, or a mapping
that covers every PV bus; values finite and positive). The injection of bus `i`
at step `t` is `min(lambda_ * a_i * pv(t), cap_i)`, with `a_i` the allocation of
`allocation.py` and `pv(t)` the series of `timeseries.py`, at unity power factor.
The cap is absolute: a cap relative to the installed capacity would make the
share independent of `lambda_`.

Monotonicity (full argument in the module docstring): the capped injection is
non-decreasing in `lambda_`; the share can be written as
`sum over (i, t) of (a_i p_t - c_i / lambda_)+` divided by a quantity that does
not depend on `lambda_`, which is non-decreasing; the set of curtailed steps only
grows. So `search.bisect_max_feasible` applies to the energy criterion. The
capped injection is no longer proportional to `lambda_`, so the proportionality
contract of the package docstring does **not** carry over to network violations
evaluated on capped injections unless it is re-verified.

### Voltage-limited (refused)

Curtailment that keeps voltages inside limits (Volt-Watt-like) is not
implemented. The package docstring says voltage-dependent control breaks the
proportionality the search relies on. Here the curtailed power of one bus would
depend on voltages set by every injection and by the network, and monotonicity
of the share in `lambda_` cannot be shown. A bisection without that guarantee
could return a value that is not the largest feasible capacity. A test pins the
refusal.

## What the metric is and is not

* It judges the **energy criterion only**. It does not run a power flow and does
  not claim the network is feasible at the reported capacity
  (`network_feasibility_checked` is `false` in the output). A network check on
  capped injections is left out on purpose: its monotonicity is not verified.
* It is **not a regulatory metric** and is not equivalent to any rule of any
  jurisdiction. The shares and hours depend on the series, the caps and the
  allocation chosen by the study.
* The capacity is not the hosting capacity of the other estimators (those use
  network limits). Do not put them in the same column without saying so.

## Practice context (statements by the owner; sources to be added)

These are the reasons for choosing the tolerances and the metrics. They are
recorded as stated by the owner and carry no citation yet; a source must be added
before any of them is quoted in a paper.

* German EnWG section 11(2): curtailment of up to 3 % of annual energy.
* NGED reports curtailment in hours.
* A New York flexible interconnection proposal expresses curtailment as a
  percentage of energy (1.8 % in an example).
* RAP and Ember ask for hosting capacity at 0 % and at 5 % curtailment.

## Example

```python
from gridsense_sim.hosting_capacity import find_curtailment_hosting_capacity, proportional_to_load
from gridsense_sim.hosting_capacity.curtailment import result_to_dict

result = find_curtailment_hosting_capacity(proportional_to_load(net), series, caps_kw=5.0)
print(result_to_dict(result)["values"]["hosting_capacity_at_tolerance"])
```
