# 015 · Monthly billed revenue per parent, and the cost-to-serve export

| | |
|---|---|
| Request Kind | `model` + `semantic_metric` (BR-11, `fct_revenue_monthly` and `billed_revenue`) |
| Issue | #26 (the Build Request), for exmergo/ai-cost-to-serve |
| PR | #27 |
| Depends on | 005, 008, 014 |
| Plans | model `pe90dd1f353`; metric `pf4bb644b51` (`semantic define`, 1 semantic model + 3 metrics); tier `pc5d59ca8a6` |
| Evidence | `.dex/review/` 144–160 |
| Built with | open-source Dex (`exmergo-dex-core` 1.19.2) in an agent session; no Dex Enterprise run is implied |

AI cost-to-serve and gross margin for CHOAM AI are built in a second repository,
[exmergo/ai-cost-to-serve](https://github.com/exmergo/ai-cost-to-serve), on the same parent
accounts and workspaces. Its revenue is this repository's governed output, never recomputed
there. This request adds the model, its metric and the export. No locked NRR policy changes:
ARR, NRR and every existing truth key are untouched.

## The rule

Monthly billed revenue of a parent account in month M, USD:

- **committed**: the governed committed ARR at the month-end ÷ 12. That is subscriptions net of
  coupons, dunning carries, sales-led manual invoices and committed reseller lines net of margin,
  the same sources and parents as `fct_arr_monthly`;
- **usage**: the usage billed for M, meaning rated overage by usage month (closed at the end of day 7
  of M+1, #19) and reseller credit lines net of margin;
- **converted at M's average FX rate**: the mean of the forward-filled daily rate over the days of
  the month that carry one, in millionths, rounded half up. Revenue is a flow, so it is not converted at
  the month-end rate that the ARR balances use. Each component is rounded half up to cents per
  parent × month after summing currencies, in integer arithmetic on both sides.
- **tier**: the tier of the latest platform item (by creation, then id) live at the month-end on
  the parent's Stripe subscriptions, the way `int_usage_rated_monthly` picks the tier it rates; else
  the highest tier on the parent's reseller lines of the month; else NULL (32 parent-months,
  revenue from manual invoices or carries only).

The grid is every parent with non-zero revenue in some month × every calendar month, 0 elsewhere,
as `fct_arr_monthly` grids its paying parents.

## What was built

| Plan | What | Result |
|---|---|---|
| `pe90dd1f353` | `fct_revenue_monthly` + declaration (grain, population, roles, four assumptions) | `missing: []`, no contradiction. `build --verify`: `validated`, 0 introduced findings (`145`–`147`) |
| `pf4bb644b51` | `semantic define`: semantic model `revenue_monthly`; metrics `billed_revenue`, `billed_revenue_committed`, `billed_revenue_usage` | `validated` (`148`–`150`). `billed_revenue` Sep 2026 **256,151.33**, Oct 2026 **262,304.97**: the `expect` values exactly (`151`) |
| `pc5d59ca8a6` | `fct_revenue_monthly` gains `tier` | see below (`152`–`155`) |

The semantic model is authored, not derived: the derivation refused a composite grain with no
single primary entity, so `revenue_monthly` names its primary entity
`parent_account_id || '|' || month_start` the way `arr_monthly` does.

**The tier plan was compared before it was applied.** `transform compare` stated
`added: none, removed: none, changed_columns: [], key: unchanged`. It reported 0 rows added and 0
removed, and returned `unexpected` for `schema_changed` alone, the new column, which no expectation
clause can allow (the same case as 014's `stg_usage_daily`). The build after the apply measured
the same thing: `fct_revenue_monthly` 8,062 → 8,062 rows, 0 keys added or removed, 0 existing
columns changed. Its `built_unverified` names only that comparison.

## The export

`choam-nrr export cost-to-serve --out <dir>` (`src/choam_nrr/export.py`). Every read goes through
`dex explore query`, each with its reason in the module, and every row carries `source_sha`, the
commit. An export from a dirty tree is refused. Two runs write identical bytes.

| File | Rows (Oct 2026 build) | Read |
|---|---|---|
| `nrr_revenue_monthly.csv` | 8,062 (278 parents × 29 months) | `fct_revenue_monthly` ⋈ `dim_parent_account` ⋈ `fct_nrr_account_month` (the month-end's class, `not_in_base` outside the base), three months per read to stay under `query.max_rows` |
| `nrr_workspace_map.csv` | 391 | `int_stripe_workspace_map`, split at a reviewed acquisition's roll-up month (none before November) |
| `nrr_stripe_invoiced_monthly.csv` | 29 | the naive basis over there: non-void Stripe invoice totals by creation month, test customers included, at the month-end rate. Deliberately not governed |

## Truth

The generator's reference implementation gains the rule first (`policy.month_average_rates_micro`,
`policy.revenue_cents`, `metrics._revenue_truth`, `metrics._parent_tiers`). `truth.json` gains
`revenue_monthly` (per parent and month: committed, usage, total, tier) and
`revenue_monthly_total`. Every raw file is byte-identical.

- `tests/test_models.py::test_fct_revenue_monthly_equals_truth_to_the_cent`: every parent and
  month, the tier, the monthly totals, the full grid.
- `tests/test_metrics.py::test_expect_billed_revenue` (Sep, Oct) and
  `test_billed_revenue_is_a_flow_summed_across_months` (by quarter).
- `tests/test_export.py`: determinism, the columns and `source_sha`, revenue equal to truth, the
  NRR class equal to the account truth, the workspace map equal to the spine.

## Baseline re-pinned

`choam-nrr check` passed before the re-pin with the additions reported as low drift:
`model_added` and `declaration_added` on `fct_revenue_monthly`, and four `definition_added`
(the semantic model and the three metrics). These are the intended changes, so the October baseline is
re-pinned with `choam_nrr.drift.baseline` (`156`–`160`: `explore map --full`, `explore relationships --verify --use-project`, `maintain snapshot` then the PII sanitization,
`maintain check`, `maintain verify`). Against it, `maintain check` reports the same five
Standing Findings as before and nothing else.
