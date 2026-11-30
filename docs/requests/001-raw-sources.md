# 001 · Raw sources and ground truth

| | |
|---|---|
| Request Kind | `model` (source data) |
| Issue | #2 (Phase 1 of #1) |
| Depends on | nothing |
| Produces | `raw/`, `seeds/account_overrides.csv`, `seeds/plan_catalog.csv`, `tests/fixtures/truth.json`, schema `raw` in `warehouse/analytics.duckdb` |
| Evidence | `.dex/review/01-connect.json`, `.dex/review/02-inventory.json` |
| Built with | open-source Dex in an agent session; no Dex Enterprise run is implied |

## Request

Simulate CHOAM AI's ground truth with a deterministic generator (fixed seed, standard library only),
render it into very messy raw sources, and write the governed answer to `truth.json`. Phase 3's
dbt models must reproduce `truth.json` exactly; its Oct and Sep 2026 values become the `expect`
values of the `semantic_metric` requests.

```bash
uv run --frozen choam-nrr generate   # raw/, seeds/, tests/fixtures/truth.json (byte-identical every run)
uv run --frozen choam-nrr load       # raw/ -> warehouse/analytics.duckdb, schema raw
```

## Result (Oct 2026, all within ±1pt of #1)

| Metric | Target | Truth |
|---|---|---|
| Naive NRR | ~94% | 94.00% |
| Governed NRR | ~117% | 117.00% |
| Committed NRR | ~104% | 104.00% |
| GRR | ~88% | 87.88% |
| Ex-design-partner | ~140% | 140.61% |
| Ex-free-trial | ~95% | 95.61% (logo retention 73.8%, the lowest) |
| Direct | ~115% | 115.61% |
| Reseller | ~105% | 105.61% |
| ARR, Oct 2026 | ~$3M | $3.09M reported, $3.12M at Oct 2025 rates |

Naive → governed bridge, Oct 2026 (each step changes one thing, in the order locked in #1):

| Step | NRR | Δ pts |
|---|---|---|
| Naive (billing-only calculation) | 94.00% | |
| 1 Test/internal customers removed | 93.08% | −0.92 |
| 2 Duplicate Stripe customers merged | 93.75% | +0.67 |
| 3 Parent rollup | 97.82% | +4.07 |
| 4 Dunning continuity | 97.92% | +0.11 |
| 5 Sales-led manual invoices included | 103.05% | +5.12 |
| 6 Usage T3M×4 included | 115.73% | +12.68 |
| 7 Reseller revenue, net of margin | 115.76% | +0.03 |
| 8 Constant currency | 117.00% | +1.24 |

## Sources and planted mess

Raw window: first revenue Jun 2024 through Oct 2026, exported 2026-11-01. Counts are in
`truth.json` → `meta.row_counts` and `meta.planted`.

| Source | Files | Grain | Mess |
|---|---|---|---|
| Stripe | `raw/stripe/{customers,prices,coupons,subscriptions,subscription_items,invoices,invoice_lines,credit_notes}.jsonl` | one API object per line | epoch seconds, minor units; `metadata` keys `hubspot_id` / `hs_company` / `crm_id` (`HS-` prefix) or none; workspace ids `ws_…` or `WS-…`, comma lists; 6 test/internal customers; duplicate customers per company; EUR/GBP/USD; annual plans; 100%-off design-partner coupons; trials; mid-term prorations; dunning cancels re-created days later; overage invoiced in arrears; sales-led manual invoices outside subscriptions, some voided and re-issued |
| HubSpot | `raw/hubspot/{companies,deals,owners}.csv` | company / deal / owner | export headers (`Record ID`, …); parent/child companies; free-text segment (`Ent`, `enterprise `, `MM`, `Small business`); 14 duplicate company records (other casing and domain); domains as `https://www.…/`, `www.…`, upper case; deal flags `Is design partner` / `Pilot` / `Reseller` inconsistently filled; lost deals |
| Fremen Distribution GmbH | `raw/resellers/fremen/YYYY-MM.csv` | end customer × product × month | `;`-separated, German headers, `1.234,50` amounts, gross plus `Provision %` |
| Guild Navigators Ltd | `raw/resellers/guild/YYYY-MM.csv` | same | GBP, `Oct 2025` periods, gross plus margin, thousands separators |
| Spacing Partners Inc | `raw/resellers/spacing/YYYY-MM.csv` | same | USD net only; 2025-08 and 2026-03 restated two months later (`statement_version` 2) |
| Design partners | `raw/design_partners/agreements.csv` | one row per agreement | Google Sheets export: mixed date formats, "3 months" vs "90 days", blank rows, note rows |
| Usage metering | `raw/usage/YYYY-MM.csv` | workspace × day × credit type (sparse) | filed by **ingestion** month, so late rows land in the next file; `promo` and `billable` credits; reseller workspaces have no Stripe customer |
| FX | `raw/fx/rates.csv` | date × pair (`EURUSD`, `GBPUSD`, USD per unit) | business days only, plus missing holidays |
| Seeds | `seeds/account_overrides.csv`, `seeds/plan_catalog.csv` | reviewed mapping / price catalogue | the RevOps-reviewed sheet; deliberately leaves 4 reseller end-customer names unmapped |

Hero accounts: **Ixian Robotics** (three self-serve Stripe customers consolidate into one enterprise
contract in Mar 2026), **Tleilax Biolabs** (churns in May 2026), **Richese Systems** (Spacing
Partners end customer, billed direct from Jan 2026).

`choam-nrr load` loads everything as found: CSVs as text (`all_varchar`), Stripe with native JSON
types and nested `metadata`, and multi-file sources with `_source_file`. Staging owns every parse.

## Policies as executable rules

The locked definitions of #1, plus the clarifications agreed while planning this request (posted
on #1). `src/choam_nrr/generator/policy.py` and `metrics.py` are the reference implementation.

**Instants.** A month-end balance is measured at the last second of the month, UTC. An object is
active at instant `t` when `created <= t` and (`ended_at` is null or `ended_at > t`).

**Test accounts.** `lower(trim(email))` ends with `@choam.ai` or starts with `test+`. Excluded
from every governed model; included in the naive calculation.

**Account spine.** For each non-test Stripe customer, in order: (1) the first present of
`metadata.hubspot_id`, `hs_company`, `crm_id`, digits only, that is a HubSpot `Record ID`;
(2) the normalized email domain equal to exactly one normalized HubSpot domain (lowercase; strip
`http(s)://`, `www.`, path); (3) a `stripe_customer` override. Then a `hubspot_company` override
folds a duplicate record into its canonical company, and the parent account is the top of the
canonical `Parent Company ID` chain. `parent_account_id` is that top company's `Record ID`.

**Company names** (reseller end customers, design-partner sheet): lowercase; `&` → `and`; every run
of characters outside `[a-z0-9]` → one space; fold `b v` → `bv`; drop trailing legal tokens
`inc incorporated ltd limited llc gmbh ag corp corporation co plc sa sas bv`. A reseller name
matching companies of exactly one parent maps there; else a `reseller_customer` override keyed
`<reseller>|<raw name>` (`fremen`, `guild`, `spacing`); else the placeholder parent
`UNMAPPED-FREMEN` / `UNMAPPED-GUILD` / `UNMAPPED-SPACING`, counted in ARR, NRR and
`unmapped_reseller_share`.

**Committed ARR** (micro units = minor × 100, exact). Per active subscription item at month-end:
`unit_amount × quantity × (12 if monthly else 1) × (100 − percent_off)`, where the coupon applies
when `discount.start <= t` and (`discount.end` is null or `> t`). A subscription with
`trial_end > t` contributes 0 (free months are 0 ARR).

**Dunning.** A subscription ended at `t1` followed by another subscription **of the same Stripe
customer** created in `(t1, t1 + 30 days]`: every month-end in `[t1, created of the next)` carries
the ended subscription's committed ARR as of `t1 − 1s`. No churn, no new logo.

**Manual invoices.** Invoice lines with no subscription and no price, on invoices with status
`paid` or `open` (`void` excluded): `(amount − discount) × 12 ÷ months(period)` at each month-end
with `period.start <= t < period.end`; `months` is the calendar-month count of the line period. The
HubSpot deal amount matches the invoice and is a cross-check only.

**Usage** (rated from metering, not from invoices). Workspace → Stripe customer via
`metadata.workspace_id` (split on `,`, trim, lowercase, `-` → `_`). Per customer and service month
(by `event_date`, all ingested rows): billable credits (promo excluded) minus the included credits
of the latest platform item overlapping the month (`created <= month-end`, `ended_at > month
start`; latest by `created`, then id), priced per 1,000 credits at that tier's overage price in the
customer's currency, `(over × price + 500) div 1000` minor units. Stripe overage invoice lines
reconcile to this for every month through Sep 2026; October is not yet invoiced at export.
**Usage ARR at M = 4 × (usage of M−2 + M−1 + M).** Reseller workspaces are excluded here: their
usage arrives in the statements.

**Resellers.** Keep the highest `statement_version` per reseller and period (a restatement
replaces the whole period). Net = Fremen `gross × (100 − Provision %) / 100`, Guild `gross −
margin`, Spacing `net_usd`. Platform and seat lines are committed (`net × 12`), credit lines are
usage (T3M × 4). Currency is the reseller's (EUR, GBP, USD).

**FX.** The month rate is the last published rate on or before the month's last calendar day.
Amounts convert per parent × month × component (committed, usage): sum local amounts per currency,
convert, **round half up to cents**. Ratios use those rounded sums. Governed = constant currency at
M−12 rates for both sides; reported-currency variant = each side at its own month-end rate.

**NRR, GRR.** Base at M: parents with ARR(M−12) > 0 (this equals "first paid month ≤ M−12").
`nrr = Σ ARR(M) / Σ ARR(M−12)`; `nrr_committed` uses committed only, same base; `grr` caps each
parent at its base; logo retention = base parents with ARR(M) > 0 / base parents.

**Attributes.** `motion`: `design_partner` if the parent matches an agreements-sheet row by name;
else `reseller` if reseller committed revenue exists in its first paid month (placeholders too);
else `free_trial` if its earliest Stripe subscription had a trial; else `direct`. `channel`:
`reseller` if reseller committed revenue exists in its latest month with ARR, else `direct`.
`reseller`: the reseller of its earliest statement line. `segment`: the top company's segment,
normalized to Enterprise / Mid-Market / SMB / Unknown. `first_paid_month`: first month-end with
governed ARR > 0. Account class: churned (current 0), expanding (> 110%), contracting (< 90%),
otherwise stable.

**Naive** (described as a billing-only calculation, never as any vendor's output): Stripe customer
grain, subscription items only with coupons, trials 0, no dunning carry, month-end spot FX, test
accounts included, same base rule.

## truth.json

`meta` (seed, version, months, raw row counts, planted counts) · `parents` (attributes, Stripe
customers, per month committed / usage / total in reported currency and at M−12 rates) · `series`
(Jun 2025–Oct 2026: governed, committed, reported-currency and naive NRR, GRR, logo retention,
eligible parents, ARR balances, top-5 concentration, unmapped reseller share) · `by_motion` ·
`by_reseller` · `bridge` (nine views per month) · `accounts` (Sep and Oct 2026: eligible
parents with base, current, capped, ratio, class, $ and pt contribution; under-12-month parents with
expansion since first paid) · `naive_customers` · `fx_month_end`.

## Calibration

`python -m choam_nrr.generator.calibrate` solves five knobs so the planted findings hold, and they
are frozen in `config.py` (generation itself never searches): churn count → GRR; seat growth →
naive; manual-contract growth → committed; agent-credit growth per motion → NRR per motion (the
overall 117% follows from the motion mix); `SIZE_SCALE` sets the ~$3M ARR. All growth is anchored
at Oct 2025, so no knob moves another target's base.

## Acceptance

- [x] `tests/test_generator_truth.py`: every target ±1pt; trials have the lowest logo retention;
  ARR ≈ $3M; every bridge step moves in its planted direction (step 2 may go either way); heroes
  behave; the documented spine rules resolve every planted mess as intended; two runs are
  byte-identical; the committed `raw/`, seeds and truth equal a fresh run.
- [x] `tests/test_load_duckdb.py` (dogfood on DuckDB): `choam-nrr load` builds schema `raw` with
  the planted row counts; SQL alone, over the loaded tables, reproduces the naive series and every
  customer's naive ARR to the cent; SQL-rated metering equals the Stripe overage invoices; the
  planted test accounts, restatements, late rows, metadata keys and currencies are measurable.
- [x] `dex connect test` and `dex explore inventory --rank --all` see all 17 raw tables
  (`.dex/review/`).
