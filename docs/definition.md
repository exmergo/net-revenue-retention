# How NRR is defined here, and why

Net revenue retention answers one question: **of the revenue we had a year ago, how much do
those same customers pay us now?** On clean data that is one division. On a startup's real
exports it is a dozen decisions, and each one moves the number. This page lists every decision
this repository makes, the rule as it is implemented, and why.

The decisions are locked on the [master plan](https://github.com/exmergo/net-revenue-retention/issues/1)
(the "Locked decisions" table and its comments). Changing one starts as a comment there, not as a
pull request. Their executable form is [requests/001-raw-sources.md](requests/001-raw-sources.md#policies-as-executable-rules),
the reference implementation is `src/choam_nrr/generator/policy.py` and `metrics.py`, and the dbt
models reproduce it to the cent (`tests/test_models.py`, `tests/test_metrics.py`).

Numbers on this page are October 2026, from `choam-nrr question …` on the committed sources.

## The headline

| | Definition |
|---|---|
| **NRR** (`nrr`) | Trailing 12 months, at the **parent account**: Σ ARR(M) of the parents with ARR > 0 at M−12, ÷ Σ their ARR(M−12). Both sides at M−12 FX rates. A monthly series. **117.0%** |
| **GRR** (`grr`) | As NRR, each base parent's ARR(M) capped at its ARR(M−12). Expansion cannot hide churn. **87.9%** |
| **Committed NRR** (`nrr_committed`) | As NRR on committed ARR only (no usage), same base. **104.0%** |
| **Reported-currency NRR** (`nrr_reported_currency`) | ARR(M) at M's rates, ARR(M−12) at M−12's. **115.8%** |
| **Logo retention** (`logo_retention`) | Base parents with ARR > 0 at M ÷ base parents. **86.5%** |
| **Naive NRR** (`nrr_naive`) | The billing-only calculation, below. **94.0%** |

**Why trailing twelve months, not a cohort or a monthly roll-forward.** It is the definition
investors ask for at a Series A, it is insensitive to seasonality, and it is a plain ratio of two
sums, so every slice (motion, reseller, cohort, class) is the same formula over fewer parents.
`nrr = 1 + (expansion − contraction − churn) ÷ base`, and the ARR movements tie to it exactly
(`fct_arr_movements`, `assert_movements_tie_to_nrr`).

**Why a parent joins the base when its ARR(M−12) > 0.** That is the same as "first paid month
≤ M−12", and it is what makes free months (trials, design partnerships) harmless: a customer is
measured against the first year it paid, never against zero.

## ARR

ARR is a **month-end balance**, measured at the last second of the month (UTC). It is summed
across accounts and never across months: every measure in `models/semantic.yml` is
non-additive over `month_end`, so a query without a month reads the latest balance.

| Component | Rule | Why |
|---|---|---|
| **Committed** | Every active subscription item at the month-end instant: unit amount × quantity, monthly × 12 or annual × 1, net of any coupon active at that instant. Platform tier (Sietch / Landsraad / Imperium) plus seats, Agent seats included (catalogued as `seat`) | Subscription *state* is what the customer has committed to. Invoice lines would double-count prorations and miss annual plans between renewals |
| **Sales-led manual invoices** | Invoice lines with no subscription and no price, on `paid` or `open` invoices: (amount − discount) ÷ months in the line period × 12, at each month-end in the period. `void` excluded | Enterprise contracts are invoiced by hand outside Stripe subscriptions. A billing-only view never sees them (bridge step 5, +5.1 pts). The HubSpot deal amount is a cross-check only |
| **Usage** | Rated from **metering**: billable credits above the tier's included credits × the tier's overage price, by usage month. **Usage ARR at M = 4 × (usage of M−2 + M−1 + M)**. Promo credits excluded. A usage month **closes at the end of day 7 of the next month**: credits that arrive later count in the month they arrive, so a closed month never moves | Overage is invoiced a month in arrears, so invoices lag; metering is the source. Three months smooth a spiky meter without lagging a real trend for a year (bridge step 6, +12.7 pts) |
| **Reseller** | Statement lines at the end customer, **net of the reseller's margin**. Platform and seat lines are committed (net × 12), credit lines usage (T3M × 4) | The company keeps only the net; counting gross would overstate ARR by the margin (20% Fremen, 25% Guild) |

`nrr` includes usage; `nrr_committed` excludes it. Both are published because an investor will
ask how much of the expansion is consumption.

**Credit notes do not adjust ARR.** Usage is rated from metering and committed ARR from
subscription state; a credit note is a billing concession, staged (`stg_stripe__credit_notes`)
and reported, not netted. Decided on #1 after the Scope Report found 112 of them, 110 on overage
invoices at 0.07%–0.13% of the amount paid.

## Who the customer is: the parent account

| Rule | Why |
|---|---|
| Each non-test Stripe customer resolves to a HubSpot company: (1) the HubSpot id in Stripe `metadata` (`hubspot_id`, `hs_company` or `crm_id`, digits only); else (2) the normalized email domain, when it matches exactly one HubSpot company; else (3) a reviewed override in `seeds/account_overrides.csv` | Each source is right most of the time and none is right all the time. The order puts the explicit key first and the reviewed exception last. Leftovers are counted by a data test (0 today) |
| Duplicate HubSpot records fold into their canonical record (a reviewed override) | Two records for one company would split its ARR into a churn and a new logo |
| The **parent account** is the top of the canonical `Parent Company ID` chain | NRR is a statement about customers, not billing accounts. Three self-serve Stripe customers consolidating into one enterprise contract is expansion, not churn (bridge step 3, +4.1 pts) |
| An **acquisition** finance reviewed (`seeds/reviewed_acquisitions.csv`) is effective-dated. The chain stops at the acquired company, so it stays its own parent account. In the NRR of month M each company counts under the parent it had at M−12. The acquired ARR therefore reaches the acquirer only once the acquisition is 12 months old. A re-parent nobody reviewed follows HubSpot's current parent and warns | Buying a company is not your customers spending more. Counting it from the day of the deal would turn M&A into expansion: +2.9 pts on November's two acquisitions |
| Test and internal customers (`@choam.ai`, `test+…`) are excluded from every governed model | They are not revenue. Kept in the naive calculation, because billing exports keep them (bridge step 1, −0.9 pts) |

## Free months: design partners and trials

**Free months are 0 ARR, and a parent joins the NRR base 12 months after its first paid month.**

A design partner on a 100%-off coupon for six months, or a trial, has no revenue to retain yet.
Counting those months at list price would put a phantom base in the denominator; counting them
at 0 and including the parent would make its first payment look like infinite expansion. So the
clock starts at the first paid month. What this choice moves is in
[breakdowns.md](breakdowns.md#design-partners-and-free-trials): design partners at list price
would have read up to +17.7 pts higher in early 2026, and the difference is zero by May 2026.

The **motion** of a parent, used to slice NRR: `design_partner` if it matches a row of the
design-partner agreements sheet; else `reseller` if reseller revenue exists in its first paid
month; else `free_trial` if its first Stripe subscription had a trial; else `direct`.

## Resellers

**Reseller revenue rolls up to the end customer, net of the reseller's margin.**

Three resellers send monthly statements, each in its own format (German decimals and headers,
GBP with thousands separators, net-only USD with restatements). End customers are matched to a
parent by normalized company name, then by a reviewed override, else to a per-reseller
**placeholder parent** (`UNMAPPED-FREMEN`, …), which counts in ARR and NRR and is reported as
`unmapped_reseller_share`.

Why the end customer: a reseller is a channel, not a customer. A company that moves from a
reseller to a direct contract (or back) keeps its history, so a channel move is not churn plus a
new logo. Why placeholders count: dropping unmapped lines would understate ARR; inventing a match
would misattribute it. Four names are unmapped today; the data test that counts them warns at 4
and fails above (a *Standing Violation*, reported in every build until the seed maps them).

**A reseller's workspaces belong to the parent its statements name** (BR-12, for the
cost-to-serve export). The partners keep a register of the workspaces they serve, each with the
end customer as their statements name it (`raw/resellers/workspaces.csv`). The name resolves
through the same reseller customer map as the statement lines, so a workspace's usage lands on the
parent its revenue lands on, a placeholder included. A workspace a Stripe customer also lists
keeps the Stripe mapping. Test customers' workspaces stay unmapped.

## Dunning

**A cancel followed by a re-subscribe of the same Stripe customer within 30 days is continuous:**
month-ends inside the gap carry the cancelled subscription's committed ARR. No churn, no new logo.

A failed card that is fixed two weeks later is not a customer leaving, and thirty days is a
common dunning window. `sensitivity` shows how little the window moves October 2026: with no
carry (every cancel is churn) NRR reads 117.4% (+0.4 pts), at 60 days 117.0%. Its job is to keep
a fixed card from showing up as a churn and a new logo in the account-level view.

## Currency

**Governed NRR is constant currency at base-month (M−12) rates.** Both ARR(M) and ARR(M−12) are
converted at the same rates, so a weaker euro does not read as contraction. The month rate is
the last published rate on or before the month's last calendar day (rates skip weekends and
holidays). Amounts are summed per currency, converted and **rounded half up to cents per parent ×
month × component**; ratios use those rounded sums.

A reported-currency variant is published alongside (`nrr_reported_currency`, 115.8%): that is
what the bank account saw. The difference is bridge step 8 (+1.2 pts).

## The naive number, and the bridge between them

"Naive" is **a billing-only calculation**: Stripe customer grain, subscription items only (annual
÷ 12, coupons applied, trials 0), month-end spot FX, test accounts included, the same base rule.
It is what you get from a subscription-billing export with no CRM, no metering and no
statements. It is described as a billing-only calculation, never as any vendor's product output.

`choam-nrr question bridge` walks from 94.0% to 117.0%, changing one thing per step, in the
order locked on #1:

| Step | NRR | Effect |
|---|---|---|
| Naive (billing-only calculation) | 94.0% | |
| 1 Test/internal customers removed | 93.1% | −0.9 pts |
| 2 Duplicate Stripe customers merged | 93.8% | +0.7 pts |
| 3 Parent rollup | 97.8% | +4.1 pts |
| 4 Dunning continuity | 97.9% | +0.1 pts |
| 5 Sales-led manual invoices included | 103.0% | +5.1 pts |
| 6 Usage T3M×4 included | 115.7% | +12.7 pts |
| 7 Reseller revenue, net of margin | 115.8% | +0.0 pts |
| 8 Constant currency | 117.0% | +1.2 pts |

`assert_bridge_sums_naive_to_governed` holds every month to: naive + Σ steps = governed.

## Account-level NRR

For each parent in the base: its own T12M ratio, ARR(M) ÷ ARR(M−12), and a **class**: expanding
(> 110%), stable (90–110%), contracting (< 90%), churned (ARR(M) = 0). The leaderboard ranks
parents by **$ contribution** (current − base, at M−12 rates), because a 300% ratio on a $2k
account matters less than a 90% on a $100k one. Contributions add up: Σ class contributions =
NRR − 1.

A parent paying for under 12 months is not in the headline. It gets **net expansion since first
paid**, at first-paid rates, labelled `not_in_headline`.

## Concentration and coverage

| Metric | Definition |
|---|---|
| `top5_concentration` | Share of reported-currency ARR held by the month's five largest parents, ranked once over all parents. Sliced by a dimension it reads "share of this slice held by the company-wide top 5" |
| `unmapped_reseller_share` | ARR of the placeholder parents ÷ ARR from reseller statements |

## Monthly billed revenue (for ai-cost-to-serve)

`billed_revenue` (`fct_revenue_monthly`, BR-11, [015](requests/015-revenue-monthly-export.md)) is
the revenue a parent account was billed for one month, USD: **committed ARR at the month-end ÷ 12,
plus the usage billed for the month** (rated overage by usage month, closed at the end of day 7 of
the next month, and reseller credit lines net of margin). Same parents, sources and rules as ARR.
It is a **flow**, so it sums across months and accounts. It converts at the **month's average
rate** (the mean of the forward-filled daily rate), not the month-end rate the balances use.
October 2026: **$262,304.97**. Each row also carries the parent's plan `tier` at the month.

It is not used by any NRR number here. It exists for
[exmergo/ai-cost-to-serve](https://github.com/exmergo/ai-cost-to-serve), which computes gross
margin against it and reads it through `choam-nrr export cost-to-serve`, every row stamped with
the commit it came from.

## Conventions

- Balances at the last second of the month, UTC. An object is active at `t` when
  `created ≤ t` and (`ended_at` is null or `> t`).
- ARR and its splits (`arr`, `arr_committed`, `arr_usage`) are constant currency at M−12 rates,
  so committed + usage = arr. `arr_reported_currency` and its splits are published alongside.
- ARR movements (trailing twelve months, at M−12 rates): for a base parent, expansion = current −
  base when current > base, contraction = base − current when 0 < current < base, churn = base
  when current = 0. Outside the base, with ARR > 0 at M: **new** if its first paid month is
  after M−12, **reactivation** if it paid before M−12 but had 0 ARR then.

## Decided after the November drift

The November 2026 drift raised three decisions no locked row settled. They were escalated as
[#13](https://github.com/exmergo/net-revenue-retention/issues/13), decided on the
[master plan](https://github.com/exmergo/net-revenue-retention/issues/1), and applied by
[#19](https://github.com/exmergo/net-revenue-retention/issues/19). The worked example is in
[drift-story.md](drift-story.md#6-decided):

| Decision | Rule | Why |
|---|---|---|
| An "Agent seat" price | Committed ARR, counted as a seat | It is a recurring per-seat price on a live subscription, so it is billed and committed like one |
| Acquisitions | Effective-dated: a company counts under the parent it had at M−12 (see the parent account, above) | Investors exclude M&A from NRR. Restating history would have read 119.9% for 117.0% |
| A closed usage month re-delivered | Frozen at close (end of day 7 of the next month); late credits count in the month they arrive | A published month should not move. The dropped days are still counted, in November |
