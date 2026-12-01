# 011 · Drift baseline: coverage contracts, snapshot, mutation score

| | |
|---|---|
| Request Kind | `model` + `data_quality` (BR-8: `stg_plan_catalog` and two coverage contracts; two Build Requests under Enterprise) + the Fix baseline (`maintain snapshot`) |
| Issue | #6 (Phase 5 of #1) |
| PR | #14 |
| Depends on | 002–009 |
| Plans | `p729f779b14` (superseded), `pd4bc0d1c20`, `p6be2a07ee6` |
| Evidence | `.dex/review/` 72–80 (BR-8), 81–85 (baseline), 86 (mutation), 104–108 (committed baseline) |
| Built with | open-source Dex (`exmergo-dex-core` 1.19.2) in an agent session; no Dex Enterprise run is implied |

## Request

Keep the numbers healthy with `/dex:maintain`: commit a `.dex/snapshot.json` a drift check can
be held to, with `maintain verify` clean, and record what the tests catch with
`dex transform test --mutate`.

## BR-8: make value drift checkable

`maintain check` compares structure, row counts, keys and verified joins with the snapshot. A
new price or a re-parented company is a new *value* in an existing column: no axis sees it
unless a join the snapshot measured starts to orphan. So the baseline declares two coverage
contracts against reviewed seeds. Each is a dbt `relationships` test at `severity: warn`: the
build shows the gap, and the drift check reports it as `join_orphans_increased` against a
baseline measured at 0%.

| Contract | Test | Reviewed set |
|---|---|---|
| Every price sold is catalogued | `stg_stripe__subscription_items.price_id` → `stg_plan_catalog.price_id` | `seeds/plan_catalog.csv` |
| Every corporate group is reviewed | `stg_hubspot__companies.parent_company_id` → `reviewed_parent_companies.hubspot_company_id` | `seeds/reviewed_parent_companies.csv` (new) |

- **`seeds/reviewed_parent_companies.csv`** is emitted by the generator beside the other reviewed
  seeds: the 14 HubSpot companies that are another company's parent at export, with their
  number of children. Raw sources are unchanged; `truth.json` gains its row count only.
- **`stg_plan_catalog`** is a pass-through of the catalogue seed, declared with the seed as its
  `population.parent`. It exists because `choam-nrr load` also copies the seeds into schema
  `seeds` for exploration, so a join to `plan_catalog` matches two objects and Dex skips it
  rather than guess (a note of the relationships envelope).
- **Superseded draft.** The first plan (`p729f779b14`) held the catalogue contract on
  `stg_stripe__prices`. Dex folded that join (two 1:1 price lists) instead of measuring it, and a
  price that is never sold changes no number, so `pd4bc0d1c20` moved the contract to the
  prices sold.

Each plan validated with nothing introduced: 87 tests pass, 1 warns (the Standing Violation,
4 unmapped reseller names), verification low 4, medium 1, as in Phase 4.

## The baseline

`choam_nrr.drift.baseline` (also run by `tests/test_drift.py`):

| Step | Command | Result |
|---|---|---|
| `81` | `dex explore map --full` | 58 objects, every one with column detail |
| `82` | `dex explore relationships --verify --use-project` | 27 declared joins, 3 semantic, 23 inferred; every one verified with its orphan fraction |
| `83` | `dex maintain snapshot` | `.dex/snapshot.json`: 58 datasets, 50 relationships, 49 grain baselines; 39 models (36 with declarations), 5 semantic models and 34 metrics fingerprinted |
| `84` | `dex maintain check` | only the three Standing Findings |
| `85` | `dex maintain verify` | low 4, medium 1, nothing blocking |

**Standing Findings.** `maintain check` measures null fractions on every run instead of diffing
them, so three findings are reported against the baseline itself. Each is by design and is
named, with its reason, in `choam_nrr.drift.STANDING`; `choam-nrr check` sets them aside and
lists them:

| Finding | Reason |
|---|---|
| `fully_null_column` `stg_reseller__spacing.gross_minor` (high) | Spacing Partners reports net amounts only |
| `fully_null_column` `stg_reseller__spacing.margin_minor` (high) | the same |
| `mostly_null_column` `raw.hubspot_deals."Is design partner"` (low, 96.6%) | only design-partner deals set the flag |

**What is committed.** The snapshot holds column ranges and small value domains. Dex leaves out
the values of the columns it flags as personal data; `choam_nrr.drift.sanitize_snapshot`
withholds the Phase 2 policy columns too (owner names, `Champion`, the reviewers' mailboxes in
both copies of `account_overrides`), as the evidence does. Drift is judged on counts and
fractions, never on those values. `.dex/drift.json`, the last check's report, is run state and
is ignored.

**The committed snapshot is the October baseline, re-pinned after BR-9** (012), so it
fingerprints the reconciled project; `81`–`85` were taken before BR-9, `104`–`108` after
(the same three Standing Findings, nothing blocking).

## Mutation baseline

`dex transform test --mutate <model>` on every dbt model (the semantic layer is not mutated:
`maintain coverage --mutate` stops on its nodes, which have no relation). Each run plants up to
20 defects one at a time and records which the model's own tests, and its downstream models'
tests, catch.

| Model | Planted | Caught by its tests | Caught downstream | Survived | of which change no output |
|---|---:|---:|---:|---:|---:|
| `stg_design_partners` | 5 | 2 | 0 | 3 | 0 |
| `stg_fx_daily` | 3 | 0 | 0 | 3 | 1 |
| `stg_hubspot__companies` | 1 | 0 | 0 | 1 | 1 |
| `stg_hubspot__deals` | 1 | 0 | 0 | 1 | 0 |
| `stg_reseller__fremen` | 1 | 0 | 0 | 1 | 0 |
| `stg_reseller__guild` | 1 | 0 | 0 | 1 | 0 |
| `stg_reseller__spacing` | 4 | 0 | 1 | 3 | 0 |
| `stg_stripe__invoice_lines` | 1 | 0 | 0 | 1 | 0 |
| `int_bridge_arr_monthly` | 20 | 0 | 7 | 13 | 8 |
| `int_dunning_carries` | 20 | 0 | 0 | 20 | 14 |
| `int_hubspot_canonical_company` | 14 | 0 | 0 | 14 | 10 |
| `int_parent_arr_local_monthly` | 12 | 0 | 6 | 6 | 0 |
| `int_reseller_customer_map` | 10 | 0 | 0 | 10 | 4 |
| `int_revenue_lines` | 20 | 1 | 1 | 18 | 9 |
| `int_stripe_customer_spine` | 15 | 8 | 0 | 7 | 6 |
| `int_stripe_workspace_map` | 3 | 0 | 0 | 3 | 2 |
| `int_subscription_arr_monthly` | 17 | 0 | 2 | 15 | 10 |
| `int_usage_rated_monthly` | 15 | 0 | 0 | 15 | 8 |
| `dim_parent_account` | 20 | 5 | 0 | 14 | 4 |
| `fct_arr_monthly` | 20 | 0 | 5 | 15 | 9 |
| `fct_arr_movements` | 15 | 5 | 0 | 10 | 3 |
| `fct_arr_naive_monthly` | 15 | 5 | 0 | 10 | 8 |
| `fct_nrr_account_month` | 20 | 1 | 0 | 19 | 10 |
| `fct_nrr_bridge` | 11 | 5 | 0 | 6 | 4 |
| **24 models** | **264** | **32** | **22** | **209** | **111** |

**Catch rate.** Of 264 planted defects (1 more was rejected as not compiling), the models' own
tests catch 32 (12.1%); with the tests of the models downstream, 54
(20.5%). 111 of the survivors change no output row on today's data (Dex checks
each against the unmutated model), so of the 152 defects that do change a row, 54 are
caught (**35.5%**). 11 models have no SQL Dex can mutate (pass-through staging,
`int_month_ends`, `int_reseller_lines`; `stg_usage_daily` before BR-9), and the MetricFlow time
spine stops dbt as the semantic nodes do; none is scored.

The low score is the finding: the suite holds contracts (keys, joins, ties between marts), and
the truth tests in `tests/test_models.py` hold the numbers, but dbt's own tests would let most
logic defects in the intermediate models through. Each survivor names the test that would catch
it (`.dex/review/86`, `suggested_test`); `.dex/mutations/` keeps the records `maintain coverage`
reads. Raising it is follow-up work, not part of this baseline.

## Decisions

- **Coverage contracts warn, never fail.** A new price or a new corporate group is a business
  decision (012), not a broken build; `warn` keeps it visible in every build until it is made.
- **The reviewed hierarchy is a seed, not a policy.** The spine still follows HubSpot's current
  parent (locked); the seed only records which groups were reviewed for the published numbers,
  so an unreviewed one is reported.
