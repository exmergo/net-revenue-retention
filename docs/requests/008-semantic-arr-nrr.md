# 008 · Semantic layer: ARR and NRR in MetricFlow

| | |
|---|---|
| Request Kind | `semantic_metric` |
| Issue | #4, Build Request 7 |
| PR | #11 |
| Depends on | 005, 006 |
| Plans | `pf9ceccd861` (time spine, `transform plan`), `p8efa35646d` (`semantic plan`, 38 definitions) |
| Evidence | `.dex/review/` 47–54 |
| Built with | open-source Dex (`exmergo-dex-core` 1.19.2) in an agent session; no Dex Enterprise run is implied |

## Request

`models/semantic.yml` (MetricFlow) with the balances, retention ratios, flows, counts and shares
listed in #4, sliceable by motion, channel, reseller, segment, first-paid cohort and class, each
metric's policy in its description. ARR is a month-end balance, summed across accounts and never
across months.

## What was built

Semantic models: `parent_accounts` (dimensions `motion`, `channel`, `reseller`, `segment`,
`first_paid_cohort`, `first_paid_quarter`, `is_unmapped_placeholder`), `arr_monthly`,
`nrr_account_month` (dimensions `account_class`, `nrr_scope`), `arr_movements`
(`movement_type`) and `naive_customer_month`, joined on the `parent_account` entity. Every
measure is non-additive over `month_end` (`window_choice: max`), so a query without a month reads
the latest balance instead of summing months. `metricflow_time_spine` covers the calendar.

| Kind | Metrics |
|---|---|
| balances | `arr`, `arr_committed`, `arr_usage` (constant currency), `arr_reported_currency` (+ committed / usage), `arr_naive` |
| retention ratios | `nrr`, `nrr_committed`, `nrr_reported_currency`, `nrr_naive`, `grr` |
| flows (T12M) | `new_arr`, `expansion_arr`, `contraction_arr`, `churned_arr`, `reactivation_arr` |
| counts | `parent_accounts`, `eligible_parents`, `retained_parents`, `logo_retention` |
| shares | `top5_concentration`, `unmapped_reseller_share` |

Ratio components (`nrr_base_arr`, `nrr_retained_arr`, …) are listed too, as simple metrics.

```bash
uv run --frozen dex explore semantic query nrr,grr,arr,nrr_naive --group-by metric_time__month \
  --where "{{ TimeDimension('metric_time', 'month') }} = '2026-10-01'"
uv run --frozen dex explore semantic query nrr --group-by metric_time__month,parent_account__motion
```

## Decisions

- `top5_concentration` ranks the top 5 once per month over all parents by reported ARR; sliced by
  a dimension it reads "share of this slice held by the company-wide top 5" (decided while planning
  #4, on #1).
- `nrr_naive` lives on the Stripe-customer naive fact and cannot be sliced by parent attributes.

## `expect`

From `tests/fixtures/truth.json`, checked by `tests/test_metrics.py` through
`dex explore semantic query`:

| Month | `nrr` | `grr` | `arr` | `nrr_naive` |
|---|---|---|---|---|
| 2026-09 | 1.147397 | 0.877280 | 3,066,495.40 | 0.932888 |
| 2026-10 | 1.170000 | 0.878775 | 3,124,803.69 | 0.939979 |

The same tests check NRR, GRR and logo retention by motion for both months, NRR by reseller, the
account-class counts, the shares and counts of the series, committed + usage = ARR, the flows
against NRR, and that `arr` with no month returns October's balance.
