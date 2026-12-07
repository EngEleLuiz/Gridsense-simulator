# data-manifests

Manifests written by `scripts/bdgd_shortlist.py` for the Brazilian feeder shortlist (checklist item A8b).
The selection rule is a DRAFT: see "Selection of the Brazilian feeders (DRAFT)" in `docs/BDGD.md`.

- `shortlist.json` is the authoritative file: status (`ok` or `no_valid_shortlist`, with the reasons), the
  thresholds used, one record per source (label, distributor, region, edition, date, SHA-256 and how it was
  computed: the bytes of a file, or, for a directory such as a `.gdb`, the sorted relative paths plus bytes),
  one record per evaluated candidate (identifier, rank, pass/fail per criterion, quality counters, issue codes
  with severity and count) and the selected feeders.
- `feeders/<source>__<id>.json` is the manifest of one selected feeder: its source record, criteria, counters and
  quality issue codes. Files of an earlier run that is no longer selected are not deleted; trust `shortlist.json`.

**No data values are stored here:** no coordinates, loads, energy, customer names, conductor or transformer
parameters. Counters are counts and shares of the quality report. Raw BDGD files stay on the owner's machine.
