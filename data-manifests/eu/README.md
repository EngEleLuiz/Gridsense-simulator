# Licence manifests of the European LV sources

One JSON file per source, validated by `gridsense_sim.eu_manifest` (`python -m pytest simulator/tests/test_eu_loaders.py`).
They record the licence, what may be redistributed, the SHA-256 of each expected file and the counts the loaded network
must have. No third-party data is stored here or anywhere in the repository; real files go under the git-ignored
`data/eu/<source_id>/`. A `null` SHA-256, base voltage or transformer in a manifest means the owner has not filled it in
yet, and the loader refuses to run on it. See `docs/EU_NETWORKS.md`.

Every manifest records `owner`, `url`, `retrieved_on` (the date the page or package file was read) and `version`. The
licence is quoted as the source states it; where none is published, `licence_status` is `not_found`, `licence_name` and
`licence_url` stay `null`, `notes` names the pages checked and the access date, and redistribution stays `not_allowed`.
A code licence is not recorded as a data licence unless the source says it covers the data.
