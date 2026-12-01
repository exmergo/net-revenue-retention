# 009 · CLI recipes: `choam-nrr question <recipe>`

| | |
|---|---|
| Request Kind | none for the recipes (application code under `src/`, outside every Build Request Kind); `data_quality` for plan `pe089ee53b6` (population declarations) |
| Issue | #5 (Phase 4 of #1) |
| PR | #12 |
| Depends on | 002–008 |
| Plans | `pe089ee53b6` (population declarations found while dogfooding, below) |
| Evidence | `.dex/review/` 55–71 |
| Built with | open-source Dex (`exmergo-dex-core` 1.19.2) in an agent session; no Dex Enterprise run is implied |

## Request

`uv run --frozen choam-nrr question <recipe>`, in the style of `exmergo/github-repo-analytics`:
each recipe returns a JSON envelope (period, metric names, coverage, source revision, code
digest) and a human table view, reading governed metrics through Dex wherever possible, with
ad-hoc SQL only for what MetricFlow cannot express, documented. Plus `choam-nrr build` (load +
`dbt build` verified by Dex) and `choam-nrr check` (used by #6).

## What was built

```bash
uv run --frozen choam-nrr build      # load raw/ + `dex transform build --target dev --verify`
uv run --frozen choam-nrr check      # `dex maintain verify`, every metric answers, drift (#6)
uv run --frozen choam-nrr questions  # list the recipes
uv run --frozen choam-nrr question headline
uv run --frozen choam-nrr question account Ixian Robotics --format json
uv run --frozen choam-nrr question motions --month 2026-03
```

| Recipe | Answers | Governed metrics (`dex explore semantic query`) | Ad-hoc reads (`dex explore query`) |
|---|---|---|---|
| `headline` | NRR, GRR, committed and naive NRR for the month, the 12-month trend | `nrr`, `grr`, `nrr_committed`, `nrr_naive`, `nrr_reported_currency`, `logo_retention`, `arr`, `arr_reported_currency`, counts | none |
| `bridge` | the naive → governed waterfall, each step's pt and $ effect | `nrr`, `nrr_naive` (tie-out) | `fct_nrr_bridge` rows |
| `accounts` | class counts and $, top expanders and detractors, under-12-month parents | `eligible_parents`, `nrr_base_arr`, `nrr_retained_arr` by `account_class` | one row per eligible parent; one per under-12-month parent |
| `account <name>` | one parent's ARR history, attributes, Stripe customers, reseller names, sources | the ARR balances filtered on the `parent_account` entity; `nrr`, `grr` with class and scope | name lookup; spine customers; reseller names (counted); revenue lines by source |
| `motions` | NRR, GRR, logo retention by motion; design-partner free months at list price | retention metrics by `parent_account__motion`; `nrr` trend overall and for design partners | the scenario engine (`governed`, `dp_list_price`) |
| `resellers` | NRR per reseller, unmapped share, statement margin, channel moves | retention metrics, `reseller_arr_reported_currency`, `unmapped_reseller_share` by `parent_account__reseller`; retention of the moved parents (entity filter) | statement margin; channel at first paid month |
| `cohorts` | NRR by first-paid-quarter cohort | retention metrics by `parent_account__first_paid_quarter` | none |
| `sensitivity` | usage T3M×4 vs current×12; constant vs reported currency; dunning 0/30/60 days | `nrr`, `grr`, `logo_retention`, `nrr_reported_currency` (tie-out) | the scenario engine |
| `status` | readiness, build and check results, Dex verification, Standing Violations, freshness | none | freshness probe; unmapped names per reseller |

Every ad-hoc statement lives in `src/choam_nrr/recipe_sql.py` with the reason it is not a metric,
and every envelope's `sources` repeats each Dex call: the metrics and filters of a semantic query,
or the statement and its reason for an ad-hoc read. They read the governed models, never `raw`.

### The envelope

`recipe`, `question`, `period` (month, base month M−12, trend window, latest complete month),
`metrics` (governed metric names read), `coverage` (what the answer covers, and its tie-outs),
`provenance` (raw-source hash and git commit, code digest, build and check times, Dex version),
`sources`, `result`, `notes`, `tables`. `--format json` prints it; the default prints the tables.

### Build and check

- `choam-nrr build` loads `raw/` and runs `dex transform build --target dev --verify`. It fails
  on a failing node or a verification finding of high or critical severity; the Standing
  Violation (4 unmapped reseller names) is reported, as a warning. It records
  `.data/build.json` (summary, code digest, source revision, calendar) and Dex's envelope.
- `choam-nrr check` requires a successful build of the current code, then runs
  `dex maintain verify` (no blocking finding), queries every semantic-layer metric (34), and,
  once #6 commits `.dex/snapshot.json`, `dex maintain check` for drift. It records
  `.data/check.json`.
- A recipe answers only when both records match the current code digest and each other;
  `status` always answers and says why the others will not.

## Decisions

Made while building; none changes a locked policy.

- **Everything reads through Dex.** Governed numbers come from `dex explore semantic query`; the
  rest from `dex explore query`, so the PII firewall and the cost guard apply to every read.
- **`dex explore query` limits.** The account leaderboard returns one row per eligible parent
  (208) and exceeds the defaults, so `query.max_rows` is 1000 and `query.max_payload_bytes`
  256 KiB in `.dex/config.yml`, changed with `dex config set` (`.dex/review/55`–`58`).
- **Committed evidence withholds parent names.** They equal values of
  `raw.stripe_customers.name`, which Dex flags as PII, and Phase 2's rule is that no flagged value
  is committed (`tests/test_scope.py`). `--withhold-names` prints `[withheld] <parent id>`
  instead. The saved envelopes use it; an interactive answer shows names.
- **Reseller end-customer names are counted, not listed.** Dex's firewall flags
  `int_reseller_customer_map.end_customer_name` as possible PII (some names look like a person's).
  `account` reports names per reseller and resolution method; no `pii_overrides` entry was added.
- **The scenario engine checks itself.** `sensitivity` and `motions` re-derive NRR with one rule
  changed (docs/requests/010). The same SQL's `governed` variant must reproduce `nrr`, `grr` and
  `nrr_reported_currency`; otherwise the recipe refuses to answer.
- **Bridge effects** are differences of the published (6-decimal) NRRs, so the displayed steps
  add up; the $ effect of a step is the change in (current − base) ARR.
- **Leaderboard ranking**: by $ change (current − base at M−12 rates), ties by parent id;
  detractors in ascending order. Class contributions add up to NRR − 1.
- **Channel moves**: a parent's channel at its first paid month (reseller when reseller
  committed revenue exists then, else direct) differs from its channel now.
- **Freshness** reports the latest observation per source on or before the calendar's last day,
  plus a count of rows dated after it. It finds one HubSpot company with a creation date in
  2027. That is not an ARR source and changes no number. It is reported, not fixed here.

### Found by dogfooding: three undeclared populations

Building in the repository (with Dex's profile cache) instead of a fresh workspace, the build's
verification drafted parents for three models and reported `population_delta` at high severity:
`fct_arr_monthly` (dense parent × month grid), `fct_arr_naive_monthly` (dense customer × month
from first naive ARR) and `int_usage_rated_monthly` (customers × months with rated usage). Each
population is the intended one. Plan `pe089ee53b6` records it as a `Population` assumption at
`contract` tier naming the key column, as BR-1 did for the reseller staging models. YAML only;
no SQL or row changed (`.dex/review/59`–`62`).

## `expect`

From `tests/fixtures/truth.json`, checked by `tests/test_recipes.py` for Sep and Oct 2026:

| Recipe | Oct 2026 |
|---|---|
| `headline` | NRR 117.0%, GRR 87.9%, committed 104.0%, naive 94.0%, logos 86.5%, 208 parents in the base |
| `bridge` | 94.0% → 117.0%: test −0.9, duplicates +0.7, parent rollup +4.1, dunning +0.1, manual +5.1, usage +12.7, resellers +0.0, constant currency +1.2 pts |
| `accounts` | 149 expanding, 15 stable, 16 contracting, 28 churned; top expander Ixian Robotics (+$50,109.60), top detractor Tleilax Biolabs (−$112,599.96) |
| `motions` | design partner 140.6%, free trial 95.6% (logos 73.8%), direct 115.6%, reseller 105.6% |
| `resellers` | Fremen 109.0%, Guild 124.5%, Spacing 88.7%; unmapped 8.8% / 7.9% / 2.1%; margin 20.0% / 25.0% / net-only; 12 channel moves |
| `cohorts` | 2024-Q2 121.0% … 2025-Q4 136.1%; 2026 cohorts not yet in the base |
| `sensitivity` | usage current×12 118.8% (+1.8), reported currency 115.8% (−1.2), dunning 0 days 117.4% (+0.4), 60 days 117.0% (+0.0) |
| `status` | build and check pass; Standing Violation 4 (Fremen 2, Guild 1, Spacing 1) |

The generator computes the new reference numbers independently (`truth.json` sections
`by_cohort`, `sensitivity`, `dp_free_months_at_list_price`, `resellers`); `raw/` is unchanged.
