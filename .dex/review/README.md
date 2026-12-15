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

## Phase 3 (#4): building the governed models

One `dex transform plan` per Build Request, read, applied with `dex transform apply` and built
with `dex transform build --target dev --verify --for-plan`. Each request's doc is
`docs/requests/002-*.md` … `008-*.md`; the plans themselves (edits, declarations, diffs) are in
`.dex/plans/`, superseded drafts included. Envelopes are saved as Dex returned them, with
machine-local paths shortened. No profile envelope of this phase is saved: profiles carry values.

| Files | Build Request | Plan | What it shows |
|---|---|---|---|
| `21`–`23` | BR-1 staging | `p0c234b0898` | 19 staging models, seeds and three grain tests; 28 tests pass |
| `24`–`29` | BR-1 follow-ups | `p23f7134440`, `pe4d3399962` | `--verify` flagged a high `population_delta`: Dex drafted each reseller's statements as another reseller's parent. The populations are now recorded at contract tier |
| `30`–`32` | BR-2 spine | `p443e8b622b` | spine, canonical companies, workspace and reseller maps, `dim_parent_account`; validated, no findings |
| `33`–`35` | BR-3 spine data quality | `pe8093ed11b` | 16 declared `references` rendered as `relationships`, four singular tests; the Standing Violation warns with 4 |
| `36`–`39` | BR-4 revenue and ARR | `pb0e58c6fe4` | `compare` on `dim_parent_account` before apply: 0 rows added or removed, 7 columns added |
| `40`–`43` | BR-5 NRR | `p188c041c06` | `compare` on `int_revenue_lines` (view → table): equivalent, 9,766 rows |
| `44`–`46` | BR-6 mart data quality | `p15ca517722` | six singular tests; three ratio units corrected after `--verify` caught them |
| `47`–`52` | BR-7 semantic layer | `pf9ceccd861`, `p8efa35646d` | the MetricFlow time spine, then 38 semantic definitions through `dex semantic plan` |
| `53`, `54` | BR-7 read back | | `dex explore semantic list` and a governed query: Oct 2026 NRR 1.17, GRR 0.8788, ARR 3,124,803.69, naive 0.94 |

`choam-nrr build` rebuilds all of it; `tests/test_models.py` and `tests/test_metrics.py` check it
against `tests/fixtures/truth.json` on a fresh warehouse, the latter through real MetricFlow
queries run by `dex explore semantic query`.

## Phase 4 (#5): CLI recipes

`choam-nrr build` now loads `raw/` and builds through `dex transform build --target dev
--verify`; `choam-nrr check` runs `dex maintain verify` and queries every metric; each
`choam-nrr question <recipe>` reads governed metrics with `dex explore semantic query` and the
documented ad-hoc reads with `dex explore query`. See `docs/requests/009-cli-recipes.md`.

| Files | Command | What it shows |
|---|---|---|
| `55`–`58` | `dex config set query.max_rows 1000`, `query.max_payload_bytes 262144` (plan, then `--confirm`) | the account leaderboard (208 rows) exceeded the 50-row and 16 KiB defaults of `dex explore query`; each change is a reviewed diff with its reason in `.dex/config.yml` |
| `59`, `60` | `dex transform plan` / `apply` `pe089ee53b6` | building in the repository, `--verify` drafted parents for `fct_arr_monthly`, `fct_arr_naive_monthly` and `int_usage_rated_monthly` and reported high `population_delta`; their intended populations are now recorded at contract tier (YAML only) |
| `61` | `dex transform build --target dev --verify` (via `choam-nrr build`) | validated: 37 models, 83 tests pass, 1 warn (the Standing Violation); verification low 4, medium 1, nothing blocking |
| `62` | `dex maintain verify` | the project as built: the same five low and medium findings |
| `63`–`71` | `choam-nrr question <recipe> --withhold-names --format json` | the nine recipe envelopes on the committed sources (`account` asked by id): each lists its Dex calls, the governed metrics read and the SQL and reason of every ad-hoc read. Parent names are withheld: they equal values of `stripe_customers.name`, which Dex flags as PII, and no flagged value is committed (`tests/test_scope.py`) |

`tests/test_recipes.py` rebuilds all of it from a fresh generator run in an isolated workspace
and checks every recipe's numbers against `tests/fixtures/truth.json`.

## Phase 5 (#6): drift baseline and the November drift story

Dex Enterprise's Drift Check, run by hand. The narrative is `docs/drift-story.md`; the records are
`docs/requests/011-drift-baseline.md` and `012-november-reconcile.md`. Envelopes were written by
`choam_nrr.drift.save`: machine-local paths shortened, the Phase 2 policy columns withheld.
`.dex/snapshot.json` is the committed baseline; `.dex/mutations/` holds the mutation records
`dex maintain coverage` reads.

| Files | Command | What it shows |
|---|---|---|
| `72`–`74` | BR-8 `p729f779b14` plan / apply / build | the catalogue contract on `stg_stripe__prices` (superseded: Dex folds that join instead of measuring it) |
| `75`–`77` | BR-8 `pd4bc0d1c20` | the contract moved to the prices sold, `stg_stripe__subscription_items.price_id` |
| `78`–`80` | BR-8 `p6be2a07ee6` | `stg_plan_catalog`, the one target the contract can name; validated, 87 tests pass |
| `81`–`85` | `explore map --full`, `explore relationships --verify --use-project`, `maintain snapshot`, `maintain check`, `maintain verify` | the October baseline: 27 declared joins measured; the check reports only the three Standing Findings |
| `86` | `transform test --mutate <model>` per model | 264 defects planted in 24 models: 32 caught by their own tests, 54 with downstream tests |
| `87` | `choam-nrr generate --drift 2026-11` | the overlay's manifest: what was planted |
| `88` | `maintain check` (November, before any fix) | 13 findings: the four planted drifts, three consequences, three recurring, three standing; nothing missing or unexplained |
| `89` | `maintain reconcile` | plan `p2163081342`: 0 mechanical, 13 advisory |
| `90`–`94` | BR-9 `pdcd8e92315` plan, `compare` ×2, apply, build | Fremen's renamed column and English amounts; usage re-deliveries; both rewrites equivalent on October |
| `95`–`97` | BR-9 follow-up `p79e81bf2f2` | restores BR-1's Fremen `Population` assumption, which `94` showed BR-9 had replaced |
| `98` | `transform build --verify` on November | validated: only the Standing Violation and the two coverage contracts warn |
| `99`–`103` | the baseline steps on November | the new baseline, accepted after review: only the Standing Findings |
| `104`–`108` | the baseline steps on October | the committed `.dex/snapshot.json`, re-pinned on the reconciled project |
| `109` | `choam-nrr drift` | against the committed baseline: four planted findings, no consequence, `held: true` |

`tests/test_drift.py` replays all of it on a fresh generator run in an isolated workspace.

## Phases 6 and 7 (#7): the trail, docs and CI

No model, test or metric changed, so no plan. These envelopes record the project as released,
written by `choam_nrr.drift.save` on a fresh `choam-nrr build` and `check`. The record is
`docs/requests/013-trail-docs-ci.md`; `choam-nrr trail` checks that every file in this folder
is cited by a request doc and every governed file is byte-equal to the plan that wrote it.

| File | Command | What it shows |
|---|---|---|
| `110` | `dex maintain verify` | low 4, medium 1, nothing blocking: unchanged since Phase 4 |
| `111` | `dex maintain check` | against the committed October baseline: only the three Standing Findings |
| `112` | `dex explore semantic query eligible_parents,nrr,grr,nrr_committed,nrr_naive` | Sep and Oct 2026: the Build Request form's `expect` (191, 208 parents in the base) and the headline (NRR 1.17, GRR 0.8788, committed 1.04, naive 0.94) |

## BR-10 (#19): the November decisions, applied

The three decisions escalated as #13, locked on #1 and applied through `dex transform`. The
record is `docs/requests/014-november-decisions.md`; the narrative is section 6 of
`docs/drift-story.md`. Envelopes were written by `choam_nrr.drift.save`.

| Files | Command | What it shows |
|---|---|---|
| `113`–`117` | freeze `p8eb386fab7`: plan, `compare` ×2, apply, build | `int_usage_rated_monthly` equivalent on October; `stg_usage_daily` 0 rows added or removed (the new `booked_month` column reads as `schema_changed`); validated |
| `118`–`120` | seed `p423e10ac4b`: plan, apply, build | the empty `reviewed_acquisitions` seed, a prerequisite of its own so the models could be compared |
| `121`–`124` | acquisitions `p5e441c872f`: plan, `compare` ×5, apply, build | every comparison refused (`firewall_refused`: the spine's recursive CTE); validated, nothing introduced |
| `125` | row diff, before and after `p5e441c872f` (not a Dex envelope) | eight models identical row for row on October |
| `126` | `transform test --mutate stg_usage_daily` | 7 mutants, none caught |
| `127`–`129` | data tests `p3b24d68ce2`: plan, apply, build | the close rule and the delivered days, tested; 91 tests pass |
| `130` | `transform test --mutate stg_usage_daily` | the two distinguishable survivors caught; four equivalent on October's data |
| `131`–`135` | the baseline steps on October | the committed `.dex/snapshot.json`, re-pinned on the decided project: five Standing Findings |
| `136` | `choam-nrr drift --resolve` | four planted findings, nothing unexplained; as landed 119.9%, reviewed 117.0%; every closed month unchanged; `held: true` |
| `137`, `138` | `transform build --verify` on November, as landed and after the review | as landed the two contracts warn (12, 2); reviewed, nothing but the Standing Violation warns |
| `139`–`143` | the baseline steps on the reviewed November | the accepted November baseline: three Standing Findings, no orphan on any declared join |

## BR-11 (#26): monthly billed revenue and the cost-to-serve export

Request doc [015](../../docs/requests/015-revenue-monthly-export.md).

| File | Command | What it shows |
|---|---|---|
| `144` | `explore profile` on the five inputs | `int_revenue_lines`, `stg_fx_daily`, `int_month_ends`, `int_parent_acquisitions`, `dim_parent_account` profiled before any SQL |
| `145`–`147` | plan `pe90dd1f353`: plan, apply, `build --verify` | `fct_revenue_monthly` declared with nothing missing; `validated`, 0 introduced findings |
| `148`–`150` | plan `pf4bb644b51` (`semantic define`): plan, apply, build | `revenue_monthly` and the three `billed_revenue*` metrics; `validated` |
| `151` | `explore semantic query billed_revenue,...` | Sep 2026 256,151.33, Oct 2026 262,304.97: the `expect` values |
| `152`–`155` | plan `pc5d59ca8a6` (tier): plan, `transform compare`, apply, build | 0 rows added or removed; `unexpected` only for the new column; 8,062 → 8,062 rows, no existing column changed |
| `156`–`160` | the baseline steps on October (`choam_nrr.drift.baseline`) | `.dex/snapshot.json` re-pinned and sanitized with the new model and metrics; five Standing Findings, as before |

