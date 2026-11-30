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

## Phase 2 (#3): exploring the raw sources

Reproduced by `uv run --frozen choam-nrr load && uv run --frozen choam-nrr scope`, which runs
the `dex` CLI in a scratch workspace (a copy of `.dex/config.yml` and the dbt project file), so
every run starts from an empty exploration cache. `tests/test_scope.py` replays the session on a
fresh warehouse and checks it equals these files, timestamps aside. `scope-manifest.json` lists
the command behind each envelope and, for each query, the probe, question and SQL of every
statement.

| File | Command | What it shows |
|---|---|---|
| `03-connect.json` | `dex connect test` | read-only, free, local DuckDB connection |
| `04-inventory.json` | `dex explore inventory --rank --all` | 19 tables: the 17 of schema `raw` plus the 2 reviewed seeds `choam-nrr load` now puts in schema `seeds` |
| `05-map.json` | `dex explore map --detail` | the draft map: grain, keys, 5 PII flags, data-quality notes, and **0 join edges** |
| `06`–`10-profile-*.json` | `dex explore profile <tables> --columns all` | every table in full, in five batches: Stripe, HubSpot, resellers, usage/FX/design partners, seeds |
| `11-relationships.json` | `dex explore relationships --verify --infer-by-overlap` | inference by name and by measured value overlap proposes **0 joins**: every cross-source key needs a normalization first, and Stripe names its own foreign keys without `_id` |
| `12`–`20-probe-*.json` | `dex explore query <statements>` | 44 aggregate probes, one question each, through the PII firewall: the spine, HubSpot records, usage → Stripe, resellers, Stripe grain, currency and FX, test accounts, the design-partner sheet, the seeds |

How the session went, and what it decided:

1. **Inventory and map.** Everything loads; Dex ranks `usage_daily` and the invoice tables
   first. The map's first surprise is the empty edge list.
2. **Profiles.** Dex reads the grain of the Stripe and HubSpot tables from their ids, but finds
   no candidate key on the three reseller files or the design-partner sheet, and proposes
   `ingested_at × workspace_id` for usage. The probes settle the business grain instead: reseller
   × period × end customer × product after restatements, and workspace × event date × credit type.
3. **PII.** Dex flags customer `email` and `name`, the owners' `Email`, coupon `name` and the
   agreements' `Notes`. It does not flag the owners' first and last names, `Company owner`,
   `Deal owner`, the agreements' `Champion`, or the reviewers' mailboxes in
   `seeds.account_overrides.reviewed_by`, and its config can only clear a flag, not add one. So
   `choam-nrr scope` blanks the value fields of those six columns in every saved envelope
   (`"pii_policy": "withheld"`). That is the only edit to Dex's output, apart from shortening
   machine-local paths.
4. **Joins.** With no inferred edge, each join was written as a probe with the documented
   normalization and measured: match, orphan and fan-out counts for Stripe → HubSpot (per spine
   step), HubSpot → parent, workspace → Stripe, reseller name → parent and agreement → parent.
5. **Firewall shaping.** `dex explore query` refuses recursive CTEs, `unnest(string_split(...))`,
   `range()`, `read_csv` and CTEs referenced from scalar subqueries. The probes walk the parent
   chain to a fixed depth and split workspace lists by position, and two probes show that this is
   enough (`chain_deeper_than_walk` = 0, at most 2 workspaces per customer). The FX calendar is
   built from the metered days, and a probe shows it has no hole.
6. **One new question.** Credit notes have no locked policy. That is raised on #1; see
   `docs/requests/000-scope-nrr.md`.

The findings, with counts and policies, are in `docs/data-quality.md`; the Scope Report and the
Draft Build Requests for #4 are in `docs/requests/000-scope-nrr.md`.
