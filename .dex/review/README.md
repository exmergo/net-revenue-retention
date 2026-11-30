# Dex review evidence

Envelopes saved from the agent sessions that built this repository with open-source Dex. Each
phase adds its own numbered files; machine-local absolute paths are shortened to repo-relative
ones before committing.

## Phase 1 (#2): raw sources loaded

After `choam-nrr generate` and `choam-nrr load`:

| File | Command | What it shows |
|---|---|---|
| `01-connect.json` | `dex connect test` | the DuckDB connector from `.dex/config.yml` opens `warehouse/analytics.duckdb` read-only, free and local |
| `02-inventory.json` | `dex explore inventory --rank --all` | all 17 tables of schema `raw` are visible, ranked by size and shape, nothing excluded |

The full exploration (profiles, PII, verified joins, grain probes) is Phase 2 (#3).
