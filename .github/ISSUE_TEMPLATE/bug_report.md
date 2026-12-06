---
name: Bug report
about: Something in the simulator, a script or a result does not behave as documented
title: "bug: "
labels: bug
assignees: ""
---

## What you ran

The exact command (copy it, with all flags), and the working directory.

```bash

```

## Expected and actual

- Expected:
- Actual (paste the traceback or the wrong numbers; no screenshots of text):

## Where it happens

- Network (for example `cigre_lv`, `simbench_lv_semiurb4`):
- Protocol file and run name (for example `protocol-v2`, `A-cigre_lv-prodist_m8_bt`), or "not a protocol run":
- Method (deterministic, probabilistic, time series, other):
- Git commit (`git rev-parse HEAD`) and whether the tree was clean:

## Environment

Output of `python scripts/check_environment.py --quick` (use the full check if the problem involves the
GPU or timings):

```text

```

## Frozen protocols

- [ ] This touches a frozen protocol (`protocol/protocol-v1.json` to `protocol-v4.json`, a frozen
      `docs/HYPOTHESES.md`) or its committed results.
- [ ] It does not.

If it does, do not edit the frozen file. Describe the problem here; a fix is a new protocol file.

## Anything else

Data involved (name only; do not attach raw or licensed data such as BDGD, LCL or uk_pv), and what you
already tried.
