# Net revenue retention, built with Dex

**The billing dashboard says NRR is 94%. It's 117%.**

![The billing-only NRR reads 94%; governed at the parent account it is 117%](docs/assets/social-preview.png)

This repository takes a Seed-stage startup's NRR from a billing export to an investor-grade
number for its Series A, on data that is messy in every way real startup data is. The company
is **CHOAM AI**, a fictional AI agent platform for engineering teams. Its Stripe export, HubSpot
CRM, three resellers' statements, design-partner sheet, usage metering and FX rates are
generated deterministically, and every model and metric on top of them was built and is kept
healthy with [Dex](https://github.com/exmergo/dex): explore, transform, maintain.

What you get:

- 📉 **The bridge from 94% to 117%.** Eight steps, each changing one thing: test accounts, duplicate customers, parent rollup, dunning, manual invoices, usage, resellers, currency.
- 🧾 **Every policy written down.** How NRR is defined on messy data, and why: [docs/definition.md](docs/definition.md).
- 🏢 **Account-level NRR.** Who expands, who doesn't, ranked by $ contribution.
- 🤝 **Design partners, free trials and resellers.** What each does to the number: [docs/breakdowns.md](docs/breakdowns.md).
- 🧮 **34 governed metrics** in MetricFlow, queryable by you or your agent through Dex, equal to an independent ground truth to the cent.
- 🛰️ **A drift story.** November lands with four unannounced changes; Dex finds each one.
- 🔗 **A complete request trail.** Every model, test and metric traces to a reviewed Dex plan, an issue, a pull request and evidence.

Stack: DuckDB, dbt, MetricFlow and Dex. It runs locally for free: no SaaS, no paid warehouse,
no LLM API.

## Why the naive number undercounts

A billing export knows subscriptions. NRR is about customers. Between the two sit a dozen
decisions, and on CHOAM AI's data every one of them was hiding revenue:

- three self-serve Stripe customers consolidate into one enterprise contract, and look like
  three churns;
- enterprise deals are invoiced by hand, outside subscriptions;
- agents burn compute credits, billed a month in arrears;
- about sixty customers buy through three resellers, whose statements arrive in German, in
  pounds, net only, or restated two months later;
- a card fails, and the customer re-subscribes two weeks later.

The governed number counts at the **parent account**, includes manual invoices, usage and
reseller revenue (net of margin), treats a 30-day dunning gap as continuous, and compares
like with like in constant currency. Each choice is in [docs/definition.md](docs/definition.md)
with its reason, and each was locked on the [master plan](https://github.com/exmergo/net-revenue-retention/issues/1)
before any SQL was written.

## Real answers

Everything below is real output of the warehouse you build in
[Try it in two minutes](#try-it-in-two-minutes). October 2026 is the latest complete month.

### The headline

`uv run --frozen choam-nrr question headline`:

```text
Net revenue retention, 2026-10 (trailing 12 months, parent account)
Metric                               Value
-----------------------------------  -------------
NRR (governed, constant currency)    117.0%
GRR                                  87.9%
NRR, committed only                  104.0%
NRR, naive billing-only calculation  94.0%
Naive -> governed                    +23.0 pts
Logo retention                       86.5%
ARR (reported currency)              $3,091,690.56
Parents in the NRR base              208
Paying parent accounts               236
```

### From 94% to 117%, one step at a time

`uv run --frozen choam-nrr question bridge`:

```text
#  Step                                Base keys       Base ARR    Current ARR     NRR     Effect
-  ----------------------------------  ---------  -------------  -------------  ------  ---------
0  Naive (billing-only calculation)          201  $1,817,700.32  $1,708,600.18   94.0%          -
1  Test/internal customers removed           195  $1,767,313.59  $1,644,952.20   93.1%   -0.9 pts
2  Duplicate Stripe customers merged         195  $1,767,313.59  $1,656,868.52   93.8%   +0.7 pts
3  Parent rollup                             177  $1,767,313.55  $1,728,723.27   97.8%   +4.1 pts
4  Dunning continuity                        180  $1,775,053.55  $1,738,203.27   97.9%   +0.1 pts
5  Sales-led manual invoices included        180  $2,106,876.33  $2,171,091.75  103.0%   +5.1 pts
6  Usage T3Mx4 included                      180  $2,187,406.19  $2,531,466.61  115.7%  +12.7 pts
7  Reseller revenue, net of margin           208  $2,347,920.17  $2,717,926.45  115.8%   +0.0 pts
8  Constant currency                         208  $2,347,920.17  $2,747,065.65  117.0%   +1.2 pts
```

Usage is the biggest step (+12.7 pts): a billing-only view counts subscription items, so the
agent compute customers buy above their tier never reaches it. Committed-only NRR is 104.0%,
the number to quote to an investor who discounts consumption.

### Who expands, and who doesn't

`uv run --frozen choam-nrr question accounts` classes each of the 208 parents in the base:

```text
Class        Parents       Base ARR    Current ARR      $ change    NRR pts
-----------  -------  -------------  -------------  ------------  ---------
expanding        149  $1,808,905.05  $2,486,045.64   $677,140.59  +28.8 pts
stable            15    $190,439.72    $192,394.32     $1,954.60   +0.1 pts
contracting       16    $111,140.40     $68,625.69   -$42,514.71   -1.8 pts
churned           28    $237,435.00          $0.00  -$237,435.00  -10.1 pts
```

Expansion is broad; churn is concentrated. One account, Tleilax Biolabs ($112,600 of base
ARR), is 4.8 of the 10.1 churn points. The top expander, Ixian Robotics (246.6%), is the
parent-rollup story: four Stripe customers that became one enterprise contract.

### Design partners, free trials, resellers

`uv run --frozen choam-nrr question motions`:

```text
Motion             NRR    GRR  Committed   Logos  Base
--------------  ------  -----  ---------  ------  ----
design_partner  140.6%  98.9%     116.9%  100.0%    18
free_trial       95.6%  73.8%      83.5%   73.8%    61
direct          115.6%  88.0%     105.4%   91.1%   101
reseller        105.6%  83.7%      92.9%   89.3%    28
```

Design partners keep every logo and expand 40%. Free-trial customers lose a quarter of their
logos in the first paid year. Free months count as 0 ARR, so a design partner joins the base 12
months after it first pays; at list price instead, company-wide NRR would have read up to 7
points higher at the turn of 2026. Resellers are counted at the end customer, net of a 20–25%
margin, so a customer moving from a reseller to a direct contract keeps one history. The detail
is in [docs/breakdowns.md](docs/breakdowns.md).

### And what it will not pretend

`uv run --frozen choam-nrr question status` refuses to let a recipe answer from a build that
was not checked, and reports what it knows is imperfect:

```text
Item                                                Value
--------------------------------------------------  ---------------------------------
Ready to answer                                     yes
dbt nodes                                           pass 87, success 39, warn 1
dex maintain verify                                 low 4, medium 1; nothing blocking
Semantic metrics answering                          34
Drift check                                         3 finding(s), 3 standing or recurring set aside; nothing blocking
Standing Violation: assert_unmapped_reseller_names  4 (fremen 2, guild 1, spacing 1)
```

Four reseller end-customer names are not mapped to any parent. Their revenue counts, in a
placeholder parent per reseller, and the test that counts them warns in every build until a
person maps them. Every recipe also answers as a JSON envelope (`--format json`) with its
period, the governed metrics it read, coverage, source revision, code digest and every Dex
call behind it.

## Try it in two minutes

**Prerequisites:** Git, [uv](https://docs.astral.sh/uv/getting-started/installation/), macOS or
Linux (Windows via WSL).

```bash
git clone https://github.com/exmergo/net-revenue-retention.git
cd net-revenue-retention
bash scripts/bootstrap.sh                      # uv sync --locked: Python, dbt, MetricFlow, Dex

uv run --frozen choam-nrr generate             # the raw exports, byte for byte the committed raw/
uv run --frozen choam-nrr build                # load into DuckDB + `dex transform build --verify`
uv run --frozen choam-nrr check                # `dex maintain verify`, every metric, drift vs baseline
uv run --frozen choam-nrr question headline
```

Then try the other recipes (`uv run --frozen choam-nrr questions` lists them): `bridge`,
`accounts`, `account Ixian Robotics`, `motions`, `resellers`, `cohorts`, `sensitivity`,
`status`. `uv run --frozen choam-nrr drift` replays the November drift story.

## Query the governed metrics

Recipes answer the common questions. For anything else, query the semantic layer through Dex:
**34 metrics** defined once in [`models/semantic.yml`](models/semantic.yml), compiled by
MetricFlow, each with its policy in its description. Discover them rather than guess:

```bash
uv run --frozen dex explore semantic list
```

Query several at once, by month:

```bash
uv run --frozen dex explore semantic query nrr,grr,nrr_committed,nrr_naive \
  --group-by metric_time__month \
  --where "{{ TimeDimension('metric_time', 'month') }} >= '2026-07-01'" \
  --order-by metric_time__month
```

```text
metric_time__month   nrr     grr     nrr_committed  nrr_naive
2026-07-01           1.1065  0.8559  1.0080         0.8999
2026-08-01           1.1395  0.8758  1.0327         0.9289
2026-09-01           1.1474  0.8773  1.0318         0.9329
2026-10-01           1.1700  0.8788  1.0400         0.9400
```

Slice by any dimension of the parent account (`motion`, `channel`, `reseller`, `segment`,
`first_paid_cohort`, `first_paid_quarter`) or of the account-month (`account_class`):

```bash
uv run --frozen dex explore semantic query nrr,grr,logo_retention,eligible_parents \
  --group-by parent_account__segment \
  --where "{{ TimeDimension('metric_time', 'month') }} = '2026-10-01'"
```

```text
parent_account__segment  nrr     grr     logo_retention  eligible_parents
Enterprise               1.1754  0.8614  0.9474          38
Mid-Market               1.1866  0.9151  0.8846          78
SMB                      1.1239  0.8446  0.8132          91
Unknown                  1.5772  1.0000  1.0000          1
```

Each answer is a JSON envelope (`data.columns`, `data.cells`, warnings, cost); the tables above
are condensed from it. ARR is a month-end balance: every measure is non-additive over time, so a
query without a month reads the latest balance instead of summing months.

### The lowest level of detail

`build` writes everything to `warehouse/analytics.duckdb`: schema `raw` (the 17 exports as
found), `seeds` (the reviewed mapping sheets) and `main` (staging views, the account spine, the
revenue lines, and the marts the metrics read: `fct_arr_monthly`, `fct_nrr_account_month`,
`fct_arr_movements`, `fct_nrr_bridge`, `fct_arr_naive_monthly`, `dim_parent_account`).

```bash
uv run --frozen python -c "import duckdb; print(duckdb.connect('warehouse/analytics.duckdb', read_only=True).sql('''
  select account_class, count(*) as parents, sum(base_arr) as base_arr, sum(current_arr) as current_arr
  from fct_nrr_account_month where month_end = date '2026-10-31' and is_eligible
  group by 1 order by sum(current_arr) - sum(base_arr) desc'''))"
```

```text
┌───────────────┬─────────┬───────────────┬───────────────┐
│ account_class │ parents │   base_arr    │  current_arr  │
├───────────────┼─────────┼───────────────┼───────────────┤
│ expanding     │     149 │    1808905.05 │    2486045.64 │
│ stable        │      15 │     190439.72 │     192394.32 │
│ contracting   │      16 │     111140.40 │      68625.69 │
│ churned       │      28 │     237435.00 │          0.00 │
└───────────────┴─────────┴───────────────┴───────────────┘
```

Ad-hoc SQL is for exploring. For numbers you report, use the recipes or the governed metrics:
they already handle the traps.

## Have Dex Enterprise run this for you

**This repository was built with open-source Dex in an agent session**: a coding agent ran the
`dex` CLI, and a person reviewed every pull request. No Dex Enterprise workflow ran here. But
every phase was written the way [Dex Enterprise](https://trydex.ai/enterprise) takes work in:

- the exploration (#3) is a **Scope** Request, and its [Scope Report](docs/requests/000-scope-nrr.md) holds the Draft Build Requests that became the next phase;
- each model, test and metric change is a **Build** Request with its Request Kind, grain and `expect` values, closed by one pull request carrying its plan and evidence;
- the [November drift story](docs/drift-story.md) is **Fix**: a drift check against the accepted baseline, mechanical fixes through Dex, and the business decisions filed as an issue ([#13](https://github.com/exmergo/net-revenue-retention/issues/13)).

On your own dbt project, Dex Enterprise runs that loop in your own CI, on your warehouse, under
your keys and your model provider account: a goal or a ticket on an issue, a draft pull request
or a report back, drift checked on a schedule, and nothing merged without your review. The
issue forms here ([Build Request](https://github.com/exmergo/net-revenue-retention/issues/new?template=build-request.yml),
[Scope Request](https://github.com/exmergo/net-revenue-retention/issues/new?template=scope-request.yml))
are in its request format. [docs/dex-enterprise.md](docs/dex-enterprise.md) maps each request
in this repository to the workflow that would run it. [Book a demo](https://trydex.ai/book-demo?type=dex-enterprise).

## How it works

```mermaid
flowchart LR
  Gen[Deterministic generator] --> Raw[raw/: Stripe, HubSpot, resellers, metering, FX, design partners]
  Raw --> DuckDB[DuckDB]
  DuckDB --> dbt[dbt: staging, spine, ARR, NRR, bridge]
  dbt --> MF[MetricFlow: 34 metrics]
  MF --> Dex[Dex governed queries]
  Dex --> Answers[Recipes, people and agents]
  Gen --> Truth[tests/fixtures/truth.json]
  Truth -. equals, to the cent .-> MF
  Dex --> ETM[Explore / Transform / Maintain]
  ETM --> dbt
```

**Everything that defines a number lives in Git**: the [SQL models](models/), the
[semantic layer](models/semantic.yml), the reviewed [seeds](seeds/), the accepted baseline
[`.dex/snapshot.json`](.dex/snapshot.json). The DuckDB file is rebuilt from `raw/` every time.

**Every model and metric change went through Dex** ([lifecycle guide](docs/lifecycle.md)):

| Step | What it does | Here |
|---|---|---|
| [**Explore**](.agents/skills/explore/SKILL.md) | Measure the warehouse before writing SQL: inventory, profiles, PII, verified joins, grain | 32 problems measured, each with its policy ([data-quality.md](docs/data-quality.md)); Dex inferred 0 joins, because every key needs a normalization first |
| [**Transform**](.agents/skills/transform/SKILL.md) | Change models and metrics through a reviewed plan, a dev build and row-level verification | 16 applied plans; every governed file is byte-equal to the plan that wrote it |
| [**Maintain**](.agents/skills/maintain/SKILL.md) | Check schema, volume, grain, joins and definitions against the committed baseline | the November drift: 13 findings, each held to a cause; 3 decisions escalated |

### What Dex did in this project

The [audit trail](.dex/review/README.md) holds the raw envelope for each of these:

- **It refused to guess a join.** Name and value-overlap inference found none between the six
  sources: HubSpot ids hide in Stripe metadata under three keys, workspace ids are spelled two
  ways, reseller customers are free-text names. Each join became a measured probe
  ([steps 11–20](.dex/review/README.md#phase-2-3-exploring-the-raw-sources)).
- **It proved refactors before they landed.** `transform compare` showed a model rewrite added
  0 rows and removed 0 before apply ([step 37](.dex/review/37-br4-revenue-arr-compare.json)).
- **Its verification caught what dbt tests passed.** A drafted population that was another
  reseller's, three ratios declared as fractions with values up to 9.13, and a declaration of
  ours that silently dropped an earlier one ([lifecycle](docs/lifecycle.md#transform-change-through-a-plan-prove-it-then-build)).
- **It found every planted drift, and nothing without a cause.** A renamed column, an
  uncatalogued price, a re-parented company and a re-delivered closed month
  ([drift story](docs/drift-story.md)).
- **It measured the tests honestly.** Of 264 defects planted in 24 models, 54 are caught
  ([step 86](.dex/review/86-baseline-transform-test-mutate.json)).

`uv run --frozen choam-nrr trail` checks the whole chain, and CI runs it: every model, test,
macro and metric traces to an applied plan, a [request](docs/requests/README.md), an issue, a
pull request and evidence.

## Know what the numbers mean

- **NRR is trailing twelve months at the parent account**, both sides at the base month's FX
  rates. It is a monthly series, not a cohort.
- **Free months are 0 ARR.** A design partner or trial joins the base 12 months after its
  first paid month, so its first payment is never "expansion from zero".
- **Usage ARR is the last three months × 4**, rated from metering, promo credits excluded.
  Committed-only NRR (104.0%) is published alongside for anyone who discounts consumption.
- **Resellers count at the end customer, net of margin.** Unmapped names count too, in a
  placeholder parent per reseller, and are reported until someone maps them.
- **A 30-day dunning gap is not churn.**
- **The naive number is a billing-only calculation**, Stripe customer by Stripe customer. It is
  not any vendor's product output.
- **Three decisions are still open** ([#13](https://github.com/exmergo/net-revenue-retention/issues/13)):
  how to count an agent seat, whether acquisitions restate history (+2.9 pts if they do), and
  whether a re-delivered closed month restates it. Until decided, October's published number stands.
- **The data is synthetic.** CHOAM AI and every company in it are fictional; the generator plants
  each problem on purpose, and `tests/fixtures/truth.json` holds the answer the models must
  reproduce.

### Further reading

- [Definition](docs/definition.md): every policy and why
- [Breakdowns](docs/breakdowns.md): account-level NRR, design partners and trials, resellers, cohorts
- [Data quality](docs/data-quality.md): every problem in the raw sources, measured
- [Dex lifecycle](docs/lifecycle.md): explore, transform, maintain as it happened here
- [Drift story](docs/drift-story.md): November 2026 lands with four unannounced changes
- [Dex Enterprise](docs/dex-enterprise.md): each request here, and the workflow that would run it
- [Request trail](docs/requests/README.md): every file to its plan, request, issue, PR and evidence

## Contribute

```bash
bash scripts/bootstrap.sh
uv run --frozen pytest -q                                               # ~2 minutes, all local
uv run --frozen ruff check . && uv run --frozen ruff format --check .
uv run --frozen choam-nrr trail                                         # the request trail is complete
```

The tests regenerate the raw sources in an isolated directory, build them into a fresh DuckDB
through Dex, and check models, metrics (real MetricFlow queries), recipes and the drift story
against `truth.json`. They need no network or credentials. Please read
[CONTRIBUTING.md](CONTRIBUTING.md) and the [code of conduct](CODE_OF_CONDUCT.md).

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). CHOAM AI and every company in the
dataset are fictional.
