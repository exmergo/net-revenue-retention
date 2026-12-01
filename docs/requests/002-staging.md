# 002 · Staging: one model per raw source

| | |
|---|---|
| Request Kind | `model` |
| Issue | #4 (Phase 3 of #1), Build Request 1 |
| PR | #11 |
| Depends on | #2 (`raw/`, seeds), #3 (Scope Report, profiles) |
| Plan | `p0c234b0898` (applied), then `p23f7134440` and `pe4d3399962` (declarations only: reseller populations) |
| Evidence | `.dex/review/` 21–29 |
| Built with | open-source Dex (`exmergo-dex-core` 1.19.2) in an agent session; no Dex Enterprise run is implied |

## Request

One staging model per raw source with every parse in staging and the grain stated, plus the two
reviewed seeds through `dbt seed`, as refined by the Scope Report (#3).

## What was built

| Model | Grain | Notes |
|---|---|---|
| `stg_stripe__customers` | `stripe_customer_id` | `is_test`, `email_domain`, metadata HubSpot keys as digits, normalized `workspace_ids`. **Email and name are not carried** |
| `stg_stripe__subscriptions`, `__subscription_items`, `__prices`, `__coupons`, `__invoices` | their Stripe id | epoch seconds become UTC timestamps (`make_timestamp`, session-time-zone proof); nested discount flattened; coupon name not carried |
| `stg_stripe__invoice_lines` | `invoice_line_id` | `kind`: subscription / metered_overage / manual; summed `discount_amount` |
| `stg_stripe__credit_notes` | `credit_note_id` | staged, read by no ARR model (see Decisions) |
| `stg_hubspot__companies` | `hubspot_company_id` | normalized domain, name and segment; owner not carried |
| `stg_hubspot__deals` | `deal_id` | cross-check only; flags normalized; owner not carried |
| `stg_reseller__fremen`, `__guild`, `__spacing` | period × end customer × product | locale amounts, periods, net of margin; Spacing keeps the latest `statement_version` per period |
| `int_reseller_lines` | `reseller_line_id` (reseller × period × end customer × product) | the three layouts unioned |
| `stg_design_partners` | `company_name` | agreement rows only; dates parsed by shape; free period in days; champion and notes not carried |
| `stg_usage_daily` | workspace × event date × credit type | the business grain, not Dex's `ingested_at × workspace_id` |
| `stg_fx_daily` | `date_day` × `currency` | forward-filled to every calendar day through `var('calendar_end')`; USD = 1 |
| seeds `account_overrides`, `plan_catalog` | | column types pinned in `seeds/_seeds.yml` |

`dbt_project.yml` gains `macro-paths` and the calendar vars `calendar_start` (2024-06-01) and
`calendar_end` (2026-10-31). Phase 5 moves `calendar_end`; nothing else hard-codes a month. Two
macros carry the documented normalization rules: `normalize_company_name` and `normalize_domain`.

Singular tests: `assert_usage_daily_grain_unique`, `assert_reseller_lines_grain_unique`,
`assert_fx_daily_has_no_gap`.

## Decisions

- **Personal data** (decided while planning #4): staging derives `is_test` and `email_domain` and
  drops `email` and `name`; HubSpot owners, deal owners, the agreements' champion and notes and the
  coupon name are not carried either. Dex could not judge whether `is_test` and `email_domain`
  inherit the email's PII flag (it reports them `unresolved`); that is a person's call, left open.
- **Credit notes** do not adjust ARR (recorded on #1): staged, reported, never netted.
- **Dex's drafted parents** for the reseller staging models were each other (Fremen's "parent"
  was Guild's statement), which `--verify` reported as a high `population_delta`. The two
  follow-up plans record the real population (each reseller's own statements) at contract tier.
  They changed YAML only, and were applied before `transform compare` ran, so their comparison
  obligation stayed `not_compared`; the rows are covered by `tests/test_models.py`.

## Result

Build `--verify` (`23-*`, `29-*`): 19 nodes built, 28 tests pass. The foreign keys are declared
without `references` here; BR-3 adds them.
