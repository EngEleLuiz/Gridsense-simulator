# Contributing

Short rules for changes to GridSense. The release rules (who tags, what a release needs) are in
[`CHANGELOG.md`](CHANGELOG.md); the experiment rules are in
[`docs/EXPERIMENT_PROTOCOL.md`](docs/EXPERIMENT_PROTOCOL.md). Everyone taking part follows the
[Code of Conduct](CODE_OF_CONDUCT.md).

## Set up and run the tests

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e "simulator[dev,fast]"                    # exact versions of a tested environment: environment.lock.txt
make test-simulator        # python -m pytest simulator/tests -q -ra
make lint                  # ruff, configured in ruff.toml (syntax errors and undefined names block in CI)
```

Run the package tests of what you touched (`python -m pytest -q -x` inside `simulator/`) before you
commit. Every behavior change comes with a test that fails without it; extend the existing tests and
fixtures. Never delete a test, remove an assertion, loosen a tolerance or add a skip or xfail to make a
change pass: if a test looks wrong, say so in the pull request and fix it in its own commit.

## The gate

A change is ready when all of these hold:

1. the whole simulator test suite passes (`tests/test_validation_opendss.py` needs the `validation`
   extra and may be left out when OpenDSS is not installed);
2. no frozen protocol file changed (see below);
3. no raw or licensed data is added (nothing under `data/`, no file over 1 MB outside `docs/`);
4. added lines are ASCII English (see below);
5. `ruff check` is clean on the Python files you changed;
6. `python scripts/check_traceability.py ... --require-tags` reports no problem (command below);
7. `python scripts/build_results_summary.py --check` and `python scripts/freeze_environment.py --check` pass;
8. you are not on `main`, the tree is clean and nothing is tagged.

## Traceability tags

A number in the documentation that is cited as a result carries a trace tag right after it, for example
`{{trace protocol=protocol-v2 run=A-cigre_lv-prodist_m8_bt method=deterministic field=lambda_max}}`, so it
can be mapped to a result row with its git commit, protocol SHA-256 and device. Never type a result by
hand. Check the tags and the tables with:

```bash
python scripts/check_traceability.py --results data/protocol-v2 data/protocol-v3 data/protocol-v4 data/validation \
    --docs docs README.md --require-tags
```

It must report 0 problems. Add `--strict-tables` to see untagged decimals in tables; a table of inputs or
settings is marked `<!-- trace: parameters -->`, a table of wall times `<!-- trace: timing -->`.

After new results, rebuild the committed summary and the SHA-256 manifest of the result files
(`make results-summary`, that is `python scripts/build_results_summary.py`) and the environment lock
(`make env-lock`). `data/` itself is never committed.

## Frozen protocols

`protocol/protocol-v1.json`, `protocol-v2.json`, `protocol-v3.json`, `protocol-v4.json` and
`docs/HYPOTHESES.md` (once frozen) are never edited after the runs that use them. A new experiment is a new
protocol file (`protocol-v5.json`, ...) and a new results directory; hypotheses are frozen before the runs.
Regulation values are data with a source and a `to_verify` flag in `protocol/criteria/`: do not guess them.

## Language and text

Everything in the repository (code, comments, documentation, commit messages) is English, and the text you
add is plain ASCII: no accented letters, no typographic symbols (multiplication sign, en dash, middle dot,
arrows, superscripts). Write `x`, `-`, `->` and `^2`. The gate skips `docs/pt` and `research`.

## Data, secrets and commits

- Never commit raw or licensed data (BDGD, LCL, uk_pv, downloaded series) or generated results: only
  manifests, recipes, schema notes, and the small files under `provenance/`.
- Never commit secrets: `.env`, credentials, tokens, keys. Use `.env.example` for defaults.
- One concern per commit, conventional messages (`feat(bdgd): ...`, `fix(A3): ...`, `docs(A11): ...`).
- Only the owner pushes and tags releases.
