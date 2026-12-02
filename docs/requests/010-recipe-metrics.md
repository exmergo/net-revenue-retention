# 010 · Draft: metrics the recipes compute ad hoc

| | |
|---|---|
| Request Kind | `semantic_metric` (draft, not built) |
| Issue | #5 (Phase 4 of #1) |
| PR | #12 |
| Evidence | none: a draft, not built |
| Depends on | 005, 006, 008, 009 |
| Status | Served today by documented `dex explore query` reads (`src/choam_nrr/recipe_sql.py`) |
| Built with | open-source Dex (`exmergo-dex-core` 1.19.2) in an agent session; no Dex Enterprise run is implied |

Four recipes need numbers the semantic layer does not publish. Each is answered today by ad-hoc
SQL through Dex's firewall, tested against `tests/fixtures/truth.json`. This doc records them as
Draft Build Requests, so they can move into MetricFlow one request at a time.

## 1. Scenario NRR (`sensitivity`, `motions`)

**Need.** NRR, GRR and logo retention with one locked policy changed:

| Variant | The one change |
|---|---|
| `usage_current_x12` | usage ARR = usage of month M × 12, instead of months M−2..M × 4 |
| `reported_currency` | ARR(M) at M's own month-end rates (already published as `nrr_reported_currency`) |
| `dunning_0d` | no dunning carry: every cancel is churn |
| `dunning_60d` | the carry applies to cancel → re-subscribe gaps of up to 60 days |
| `dp_list_price` | design partners' free months (the 100% `DP100-*` coupons) at list price instead of 0 |

**Why ad hoc today.** A scenario is a what-if on the policy, not a metric of the business. The
governed models implement the locked policy only. The engine (`recipe_sql.SCENARIOS`) re-derives
ARR from `int_revenue_lines` with the one change. Its `governed` variant must reproduce `nrr`,
`grr` and `nrr_reported_currency` exactly before any scenario is reported.

**If built.** One `fct_nrr_scenario_account_month` (variant × parent × month, the
`fct_nrr_account_month` columns) and a `scenario` dimension, with `nrr`, `grr`,
`logo_retention` defined over it, filtered to `scenario = 'governed'` for the headline.

**What the data shows (Oct 2026).** Usage current×12: +1.8 pts. Reported currency: −1.2.
Dunning 0 days: +0.4 (a carried base month shrinks the base). The 60-day window equals 30: no
gap between 31 and 60 days exists. Design-partner free months at list price: +16 to +18 pts on
design-partner NRR from Nov 2025 to Jan 2026, then nothing from May 2026, once every free period
has left the base month.

## 2. Reseller statement margin (`resellers`)

**Need.** Gross, margin and net of each reseller's statements over the trailing 12 periods, and
margin / gross.

**Why ad hoc today.** Statement amounts are not ARR, and no semantic model reads
`int_reseller_lines`. Spacing Partners sends net-only statements, so its margin is not observed.

**If built.** A semantic model on `int_reseller_lines` (time `period_month`, dimension
`reseller`) with measures `statement_gross`, `statement_margin`, `statement_net` (local currency,
one currency per reseller), and a `reseller_margin_rate` ratio metric.

## 3. Channel at first paid month (`resellers`)

**Need.** Parents whose channel at their first paid month differs from their channel now
(12 today: 4 direct → reseller, 8 reseller → direct), and their retention.

**Why ad hoc today.** `dim_parent_account` carries `channel` (latest paid month) and `reseller`
(earliest statement line), not the starting channel.

**If built.** A `first_paid_channel` column on `dim_parent_account` and a dimension of the same
name. Retention of the moved parents is then `nrr` filtered on
`first_paid_channel <> channel`.

## 4. Bridge views (`bridge`)

**Need.** The nine views of the naive → governed bridge for one month.

**Why ad hoc today.** The bridge is nine counterfactual definitions of ARR; the semantic layer
publishes the two ends (`nrr_naive`, `nrr`). `fct_nrr_bridge` materializes all nine, and the
recipe reads it with one statement, tied out to both metrics.

**If built.** A `bridge_step` semantic model on `fct_nrr_bridge` with `bridge_nrr`
(non-additive across steps) and a `bridge_view` dimension.

## Not requested

Leaderboards, the account lookup, freshness and the unmapped-name count read rows or probe
sources. They stay ad hoc by design.
