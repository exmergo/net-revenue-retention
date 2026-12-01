# 005 · Revenue lines and ARR

| | |
|---|---|
| Request Kind | `model` |
| Issue | #4, Build Request 4 |
| PR | #11 |
| Depends on | 003 |
| Plan | `pb0e58c6fe4` (compared before apply: `37-*`) |
| Evidence | `.dex/review/` 36–39 (`37`: `compare` before apply) |
| Built with | open-source Dex (`exmergo-dex-core` 1.19.2) in an agent session; no Dex Enterprise run is implied |

## Request

`int_revenue_lines` (subscription, manual invoice, usage, reseller net, with currency and source),
`fct_arr_monthly` at `parent_account_id, month_end` (committed / usage / total, constant and
reported currency) and `fct_arr_naive_monthly` at `stripe_customer_id, month_end`.

## What was built

| Model | Grain | What it holds |
|---|---|---|
| `int_month_ends` | `month_index` | the calendar; balances at the last second of the month, UTC |
| `int_subscription_arr_monthly` | subscription × month | committed ARR in micro units (minor × 100), exact under percentage coupons; trials 0; test customers flagged (billing level) |
| `int_dunning_carries` | cancelled subscription | cancel + re-subscribe of the same customer within 30 days carries the cancelled ARR (as of 1 s before it ended) over the gap |
| `int_usage_rated_monthly` | customer × service month | rated from metering: billable credits less the tier's included credits, × overage price, half up |
| `int_revenue_lines` | `revenue_line_id` | `subscription`, `dunning_carry`, `manual_invoice` (paid and open, `(amount − discount) × 12 ÷ months`), `usage_metering`, `reseller` (net; platform and seats committed, credits usage) |
| `int_parent_arr_local_monthly` | parent × currency × month | local committed ARR and usage ARR = 4 × (M−2 + M−1 + M) |
| `fct_arr_monthly` | `parent_account_id, month_end` | `*_reported` at the month's rates, `arr*` at M−12 rates (NULL in the first 12 months), reseller part, `is_top5`, `is_active` |
| `fct_arr_naive_monthly` | `stripe_customer_id, month_end` | the billing-only calculation, with its NRR base columns |
| `dim_parent_account` | `parent_account_id` | + `first_paid_month`, cohort, quarter, `motion`, `channel`, `reseller` |

FX: local amounts are summed per currency, converted at the month-end rate (last published on or
before the last day) and rounded half up to cents per parent × month × component.

## Decisions

- **`arr`, `arr_committed`, `arr_usage` are constant currency** (M−12 rates), so committed + usage
  = arr; reported-currency columns are published beside them (decided while planning #4, on #1).
- `fct_arr_monthly` is dense: every calendar month for every parent that ever paid (0 outside its
  paid months), so counts and movements read zeros rather than missing rows (default tier).
- `dim_parent_account` keeps its 388 rows: `transform compare` found 0 rows added and 0 removed.
  Its only finding is `schema_changed`, the seven columns this request adds, which the
  expectation syntax cannot allow, so the build reports `comparison_contradicted` for it.

## Result

`fct_arr_monthly` equals `truth.json` to the cent for every parent and month (278 parents, both
currencies); every naive customer-month equals `naive_customers`; motion, channel, reseller,
segment, name and first paid month equal truth for every parent. Build `--verify`: 72 tests pass;
three `row_fanout` findings (low) are the intended expansion of entities to entity × month.
