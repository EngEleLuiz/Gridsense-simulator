# Licence manifests of the European LV sources

One JSON file per source, validated by `gridsense_sim.eu_manifest` (`python -m pytest simulator/tests/test_eu_loaders.py`).
They record the licence, what may be redistributed, the SHA-256 of each expected file and the counts the loaded network
must have. No third-party data is stored here or anywhere in the repository; real files go under the git-ignored
`data/eu/<source_id>/`. A `null` SHA-256, base voltage or transformer in a manifest means the owner has not filled it in
yet, and the loader refuses to run on it. See `docs/EU_NETWORKS.md`.
