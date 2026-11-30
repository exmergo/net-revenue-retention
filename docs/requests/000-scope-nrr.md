# 000 · Scope Report: NRR and GRR at the parent account

| | |
|---|---|
| Request Kind | `scope` |
| Issue | #3 (Phase 2 of #1) |
| Depends on | #2 (`raw/`, seeds, schema `raw`) |
| Produces | this report, [../data-quality.md](../data-quality.md), the Draft Build Requests that become the checklist of #4 |
| Evidence | `.dex/review/03-*.json` … `20-*.json`, `scope-manifest.json`, narrated in `.dex/review/README.md` |
| Reproduce | `uv run --frozen choam-nrr load && uv run --frozen choam-nrr scope` |
| Built with | open-source Dex (`exmergo-dex-core` 1.19.2) in an agent session; no Dex Enterprise run is implied |

## Request

> NRR and GRR, trailing 12 months, at the parent-account level, by acquisition motion, reseller
> and first-paid cohort. Map Stripe customers, HubSpot companies, reseller end customers, usage
> workspaces and design-partner agreements to one parent account.

Explore schema `raw` before any SQL is written: inventory, a profile of every table, PII, the
verified joins, grain probes, and measured orphan and duplicate rates on each join. This report
uses aggregate statistics only.

## Answer in one paragraph

The account spine resolves: every one of the 368 non-test Stripe customers reaches exactly one
parent (277 by metadata key, 61 by email domain, 30 by reviewed override, 0 left). The 246 that
ever paid roll up to 221 parents. Reseller names are the weak join, as expected: 91.8% match by
normalized name, 19 need the reviewed seed, and 4 stay unmapped and go to placeholder parents.
Usage joins Stripe on 397 of 455 workspaces; the other 58 are reseller workspaces, billed through
the statements. Dex's own inference finds **no join at all** in `raw`, because every key needs a
documented normalization first (and Stripe names its foreign keys without `_id`), so each join
below was measured with an explicit probe. Every measured problem is answered by a policy
already locked in #1, except one: **credit notes**, raised on #1.

## Relations involved

All 17 raw tables and the 2 reviewed seeds are in scope. Row counts are from the inventory
(`04-inventory.json`); grain is from the profiles (`06`–`10`) and the grain probes.

| Relation | Rows | Grain | Read by |
|---|---|---|---|
| `raw.stripe_customers` | 374 | `id` | spine, test flag, currency, workspaces |
| `raw.stripe_subscriptions` | 378 | `id` | committed ARR, trials, coupons, dunning |
| `raw.stripe_subscription_items` | 1,301 | `id` (up to 11 per subscription over its life) | committed ARR |
| `raw.stripe_prices` | 41 | `id` | committed ARR (interval), rating (tier) |
| `raw.stripe_coupons` | 4 | `id` | discounts (nested in the subscription too) |
| `raw.stripe_invoices` | 6,989 | `id` | manual invoices (status), first payment |
| `raw.stripe_invoice_lines` | 12,193 | `id` (up to 8 per invoice) | manual invoices; overage lines reconcile rating |
| `raw.stripe_credit_notes` | 112 | `id` | no locked policy (raised on #1) |
| `raw.hubspot_companies` | 524 | `Record ID` | spine, parent chain, segment, name matching |
| `raw.hubspot_deals` | 437 | `Record ID` | cross-check only |
| `raw.hubspot_owners` | 8 | `Owner ID` | nothing (PII; not staged) |
| `raw.reseller_fremen` | 937 | period × end customer × product | reseller revenue |
| `raw.reseller_guild` | 652 | period × end customer × product | reseller revenue |
| `raw.reseller_spacing` | 548 | period × end customer × product × `statement_version` (504 after restatements) | reseller revenue |
| `raw.design_partner_agreements` | 23 | none (18 agreement rows, 3 blank, 2 notes) | motion |
| `raw.usage_daily` | 121,170 | workspace × `event_date` × `credit_type` | usage ARR |
| `raw.fx_rates` | 1,244 | `date` × `currency_pair` | constant and reported currency |
| `seeds.account_overrides` | 63 | `source` × `source_key` | spine step 3, duplicate folds, reseller names |
| `seeds.plan_catalog` | 41 | `price_id` | tier, included credits, overage price |

`choam-nrr load` now also loads the two seeds, as text, into schema `seeds`, so the spine can be
measured after overrides. dbt's own `dbt seed` writes separate copies in Phase 3.

## Joins, measured

Dex verified none of these: `relationships --verify --infer-by-overlap` proposed 0 joins
(`11-relationships.json`). Each one is a probe through `dex explore query`, using the
normalization of [001-raw-sources.md](001-raw-sources.md).

| Join | Rule | Match | Orphans / unmatched | Fan-out |
|---|---|---|---|---|
| Stripe customer → HubSpot company, step 1 | first present of `metadata.hubspot_id`, `hs_company`, `crm_id`, digits only | 277 of 368 non-test | 0 orphan keys; 91 customers carry none | 12 companies hold several customers |
| … step 2 | normalized email domain = exactly one normalized HubSpot domain | 61 of the 91 left | 30 match none; 0 ambiguous | |
| … step 3 | reviewed `stripe_customer` override | 30 of the 30 left | 0 unresolved | |
| HubSpot company → parent account | fold duplicates (14 overrides), then the top of `Parent Company ID` | 524 companies → 478 parents in HubSpot; 368 customers → 331 parents | 0 orphan parent ids; depth ≤ 1 | 26 parents hold several customers |
| Usage workspace → Stripe customer | `metadata.workspace_id` split on `,`, trimmed, lowercased, `-` → `_` | 397 of 455 workspaces | 58 workspaces (12.98% of rows, 9.97% of billable credits): reseller workspaces | 0 workspaces on several customers |
| Reseller end customer → parent | normalized name matching exactly one parent's companies, else override, else placeholder | 259 of 282 names by name, 19 by override | 4 names unmapped (77 lines) | 0 ambiguous names |
| Design-partner agreement → parent | normalized name | 18 of 18 | 0 | 0 ambiguous |
| Stripe internal keys (7) | `customer`, `subscription`, `price`, `invoice` | all | 0 orphans on every key | |

The probe spine also agrees with `tests/fixtures/truth.json` for every Stripe customer that truth
places under a parent (`tests/test_scope.py`).

## Data-quality risks

Each risk is measured and answered by a locked policy, with the probe and the count, in
[../data-quality.md](../data-quality.md). The ones that shape the build:

- **Reseller names** are the weakest join: 8.2% of names do not match by name. The reviewed
  seed resolves 19 of them, and 4 names (77 statement lines) stay unmapped. Placeholder parents carry them, counted in
  `unmapped_reseller_share`, and the spine test reports them as a Standing Violation, not a
  failure.
- **Never-paid customers**: 122 of 368 non-test customers never paid an invoice. They must not
  create parents with ARR or enter the base; the spine still maps them (0 unresolved).
- **Late metering rows**: 0.92% of rows arrive in the next month's file, up to 5 days late.
  October 2026 usage holds only the rows ingested by the 2026-11-01 export, so the headline
  month's usage ARR will move when the November file lands. The policy (all ingested rows) already
  covers this; Phase 5 (#6) is where the drift shows.
- **Locale formats**: Fremen uses decimal commas on every line; thousands separators are
  documented but do not occur yet. Staging must parse them anyway, or a large invoice breaks a
  cast silently.
- **FX gaps**: 8 holiday weekdays per pair have no rate, and 10 of 29 month-ends fall back to an
  earlier rate. The rule (last rate on or before the last calendar day) is required, not optional.
- **Grain traps**: Spacing's raw file is not unique until restatements are resolved (548 → 504
  lines). Dex proposes `ingested_at × workspace_id` as the usage grain, which is unique by
  accident; the business grain is workspace × event date × credit type. Invoice lines are not
  revenue lines: 9,416 subscription lines (992 prorations) must not drive committed ARR.
- **PII**: Dex flags 5 columns. 6 more (person names, reviewer mailboxes) are withheld by policy
  because Dex does not flag them (see the PII table in the data-quality doc). `hubspot_owners` is
  read by no policy, so it is not staged.

## Open business decisions

Everything above is answered by #1 and its clarifications, except one:

1. **Credit notes.** 112 credit notes: 110 on metered-overage invoices (reason
   `product_unsatisfactory`, 0.07% to 0.13% of paid amounts per currency) and 2 on subscription
   invoices (`order_change`). No locked policy says whether a credited overage reduces usage ARR.
   Usage is rated from metering and committed ARR from subscription state, so today (and in
   `truth.json`) credit notes change nothing. Raised on #1, with a recommendation to keep it that
   way and document it. #4 does not wait on it: if #1 changes it, it becomes a Build Request of
   its own.

The design-partner sheet's start dates use five spellings, but no locked metric reads them (free
months come from Stripe coupons and trials). Staging parses them by shape: ISO; `dd/mm/yyyy` and
`dd.mm.yyyy` (a first part above 12 occurs, so day first); `mm/dd/yy`; `Month dd yyyy`.

## Draft Build Requests, in order

These refine the list in #4 and become its checklist. One `dex transform plan` per request, each
recorded as `docs/requests/NNN-*.md` with its plan id and `.dex/review/` evidence.

1. **BR-1 `model`: staging.** One model per source, every parse in staging, grain stated:
   - `stg_stripe__customers` (`is_test`, metadata keys as digits, workspace list normalized),
     `stg_stripe__subscriptions`, `stg_stripe__subscription_items`, `stg_stripe__prices`,
     `stg_stripe__coupons`, `stg_stripe__invoices`, `stg_stripe__invoice_lines` (with `kind`:
     subscription / metered_overage / manual), `stg_stripe__credit_notes`.
   - `stg_hubspot__companies` (normalized domain, name and segment), `stg_hubspot__deals`.
     `hubspot_owners` is not staged.
   - `stg_reseller__fremen`, `stg_reseller__guild`, `stg_reseller__spacing` (latest
     `statement_version` only; locale amounts, periods, net of margin), unioned in
     `int_reseller_lines`, grain reseller × period × end customer × product.
   - `stg_design_partners` (agreement rows only; dates parsed by shape; free period in days).
   - `stg_usage_daily`, grain workspace × event date × credit type.
   - `stg_fx_daily`, forward-filled to every calendar day.
   - Seeds `account_overrides` and `plan_catalog` through `dbt seed`.
2. **BR-2 `model`: account spine.** `int_stripe_customer_spine` (with the resolving rule),
   `int_hubspot_canonical_company` (duplicate folds, parent chain), `int_reseller_customer_map`
   (name / override / placeholder), then `dim_parent_account`, grain `parent_account_id`, with
   motion, channel, reseller, segment, `first_paid_month`, and design-partner and trial flags.
3. **BR-3 `data_quality` on the spine:**
   - every non-test Stripe customer maps to exactly one parent (measured: 0 unresolved);
   - no test or internal account in a governed model;
   - every parent with revenue has a source;
   - Stripe-internal keys and the workspace map are unique and resolve (measured: 0 orphans,
     0 fan-out);
   - unmapped reseller names: a **Standing Violation with a count** (measured: 4 names).
4. **BR-4 `model`: revenue lines and ARR.** `int_revenue_lines` (subscription, manual invoice,
   rated usage, reseller net; currency and source), `fct_arr_monthly`, grain
   `parent_account_id, month_end` (committed / usage / total, constant and reported currency),
   and `fct_arr_naive_monthly`, grain `stripe_customer_id, month_end`.
5. **BR-5 `model`: NRR.** `fct_nrr_account_month`, `fct_arr_movements`, `fct_nrr_bridge`, as
   listed in #4.
6. **BR-6 `data_quality` on the marts:** ARR ≥ 0; capped ≤ base; GRR ≤ NRR; the bridge steps
   sum from naive to governed; `fct_arr_monthly` equals `truth.json` to the cent.
7. **BR-7 `semantic_metric`: ARR and NRR** in MetricFlow, with the metrics, dimensions and
   `expect` values listed in #4.

## Acceptance

- [x] Every envelope saved as `.dex/review/NN-*.json`, with `.dex/review/README.md` narrating
  the session; `choam-nrr scope` reproduces them, and `tests/test_scope.py` checks that a fresh
  session equals the committed evidence (timestamps aside).
- [x] [../data-quality.md](../data-quality.md): each measured problem, its count and the locked
  policy that answers it; the measured tables are generated from the envelopes.
- [x] This Scope Report: relations, grain and joins, risks with aggregates only, open decisions
  (one, raised on #1), Draft Build Requests in order.
- [x] No warehouse values beyond aggregates: `tests/test_scope.py` checks that no value of a PII
  column (flagged by Dex or by policy) appears in the evidence or the docs.
