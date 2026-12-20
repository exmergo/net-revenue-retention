# Net revenue retention, built with Dex

Net revenue retention on messy SaaS data. Out-of-the-box billing says 94% (bad). But if you
build it yourself and define it properly, it's 117% (good). Built with
[Dex](https://github.com/exmergo/dex).

![Billing says 94%. Built properly, 117%. The eight-step bridge between them.](docs/assets/nrr-bridge.png)

## The story

CHOAM AI is a Dune-inspired startup. It sells AI agents to engineering teams, and it's raising a
Series A. Investors want its NRR.

The billing dashboard says 94%. That's a company losing money on the customers it already has.
Nobody funds that.

But the data is messy, the way real startup data is. Some customers are in Stripe twice. Three
small accounts merge into one enterprise contract, and billing sees three churns. Big deals are
invoiced by hand. Usage is billed a month late. Sixty customers buy through resellers, whose
statements arrive in German, in pounds, or restated two months later. A card fails, the
customer comes back two weeks later, and billing calls it churn.

Fix those one at a time and NRR is 117%. That's a company whose customers grow with it.

The data is synthetic. Every problem in it was planted on purpose, and the right answer is
known to the cent, so you can check the work.

## From 94% to 117%

Eight fixes, each changing one thing:

```text
#  Step                                     Base ARR    Current ARR     NRR     Effect
-  ----------------------------------  -------------  -------------  ------  ---------
0  Naive (billing-only calculation)    $1,817,700.32  $1,708,600.18   94.0%          -
1  Test/internal customers removed     $1,767,313.59  $1,644,952.20   93.1%   -0.9 pts
2  Duplicate Stripe customers merged   $1,767,313.59  $1,656,868.52   93.8%   +0.7 pts
3  Parent rollup                       $1,767,313.55  $1,728,723.27   97.8%   +4.1 pts
4  Dunning continuity                  $1,775,053.55  $1,738,203.27   97.9%   +0.1 pts
5  Sales-led manual invoices included  $2,106,876.33  $2,171,091.75  103.0%   +5.1 pts
6  Usage included                      $2,187,406.19  $2,531,466.61  115.7%  +12.7 pts
7  Reseller revenue, net of margin     $2,347,920.17  $2,717,926.45  115.8%   +0.0 pts
8  Constant currency                   $2,347,920.17  $2,747,065.65  117.0%   +1.2 pts
```

Usage is the big one. Billing counts subscriptions, so the compute customers buy on top never
shows up. Leave usage out and NRR is still 104% (that's the number for an investor who doesn't
trust consumption revenue).

Every rule behind every step is written down, with its reason, in
[docs/definition.md](docs/definition.md). They were all agreed on the
[master plan](https://github.com/exmergo/net-revenue-retention/issues/1) before anyone wrote
SQL.

## Where the number comes from

Six source systems and the reviewed seeds go in. Every dollar of revenue passes through one
model, `int_revenue_lines`, then fans out into the tables and the 34 metrics you can query. The
dashed path is the billing-only calculation, the 94%. It skips almost all of it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/nrr-lineage-dark.png">
  <img alt="Lineage from six source systems and the reviewed seeds through the account spine and int_revenue_lines to the marts and the governed metrics: NRR 117.0% on the governed path, 94.0% on the dashed billing-only path." src="docs/assets/nrr-lineage-light.png">
</picture>

Every box and arrow comes from dbt's own manifest. The two calendar helpers that feed almost
every model are left out.

To dig in, open the [interactive lineage](https://exmergo.github.io/net-revenue-retention/).
Click any model, source or metric to see only what feeds it and what it feeds, along with its
grain, tests, columns and the rule it implements. Or read
[the same lineage as diagrams, one per question](docs/lineage.md).

## Who grows, and who leaves

Of the 208 customers that were around a year ago, 149 spend more now. 28 left. One of them,
Tleilax Biolabs, is almost half of all the churn on its own. The biggest grower, Ixian
Robotics, is at 247%: four Stripe customers that turned into one enterprise contract.

Design partners kept every one of their logos and grew 40%. Free-trial customers lost a
quarter of theirs in the first paid year. Resellers sit in between. The detail is in
[docs/breakdowns.md](docs/breakdowns.md).

## Try it

You need Git, [uv](https://docs.astral.sh/uv/getting-started/installation/), and macOS or Linux
(Windows works through WSL). It takes about two minutes and runs on your laptop. No SaaS, no
paid warehouse, no LLM API.

```bash
git clone https://github.com/exmergo/net-revenue-retention.git
cd net-revenue-retention
bash scripts/bootstrap.sh

uv run --frozen choam-nrr generate             # make the raw exports
uv run --frozen choam-nrr build                # load them into DuckDB and build the models
uv run --frozen choam-nrr check                # make sure the build is right
uv run --frozen choam-nrr question headline    # 117%
```

Then ask it other things. `bridge` shows the table above. `accounts` ranks who grew and who
left. `account Ixian Robotics` tells one customer's story. `motions`, `resellers`, `cohorts`
and `sensitivity` slice it other ways. `status` tells you what it knows is still imperfect.
And `uv run --frozen choam-nrr drift --resolve` replays November, before and after the
decisions it forced (more on that below).

Got a question the recipes don't answer? Point your coding agent at the repo. There are 34
metrics defined once in [`models/semantic.yml`](models/semantic.yml), and
[AGENTS.md](AGENTS.md) tells the agent how to query them through Dex.

## How Dex built it

A coding agent ran [Dex](https://github.com/exmergo/dex), and a person reviewed every pull
request. Dex does three things: explore, transform, maintain.

**Explore.** Look at the data before writing SQL. Dex measured 32 problems in the raw exports.
It also refused to guess a single join between the six sources, because every key needed
cleaning first. It was right. ([data quality](docs/data-quality.md))

**Transform.** Every model, test and metric went in through a plan that was reviewed, built
and checked row by row before it landed. That caught things the dbt tests let through, like
ratios declared as fractions with values up to 9.13. ([lifecycle](docs/lifecycle.md))

**Maintain.** Then November showed up with four changes nobody announced: a renamed column, a
price nobody had seen, a company moved under a new parent, and a closed month delivered again.
Dex caught all four, and every finding had a real cause. Three needed a person to decide,
and [the decisions](#drift-worked-through) went back through Dex.
([drift story](docs/drift-story.md))

You can trace every file back to the plan that wrote it, the issue that asked for it, the pull
request that shipped it, and the evidence behind it. CI checks that the chain is unbroken.
([request trail](docs/requests/README.md), [audit trail](.dex/review/README.md))

## Drift, worked through

October was published at 117%. Then November's exports arrived with four changes nobody
announced. Dex caught all four ([drift story](docs/drift-story.md)). One was mechanical and was
fixed through Dex. Three were business decisions, and Dex doesn't guess those. They became
[#13](https://github.com/exmergo/net-revenue-retention/issues/13), for a person to decide.

| What Dex found | What was decided | What it would have done to October |
|---|---|---|
| A new "Agent seat" price nobody had catalogued | It's a seat: committed ARR | nothing yet; from November, about $14k a year at list price |
| Two companies moved under existing customers in HubSpot | They're acquisitions. They count toward the buyer's NRR only once the deal is a year old | 117.0% → 119.9%, from M&A dressed up as expansion |
| The metering vendor re-sent September, including days it had dropped | Closed months are frozen. Late usage counts in the month it arrives | +$3,009 of ARR in a month already published |

Each decision went on the [master plan](https://github.com/exmergo/net-revenue-retention/issues/1),
then into one Build Request ([#19](https://github.com/exmergo/net-revenue-retention/issues/19)).
It went through Dex like every other change, and October was checked row for row before
anything landed. Replay it yourself:

```bash
uv run --frozen choam-nrr drift --resolve
```

It prints what Dex found, then October side by side: as published, as November landed, and
after finance's review.

Before anyone reviews November, October reads 119.9% and the build warns twice. Once finance has
reviewed the price and the two acquisitions, it reads 117.0%. Every month that had already closed
matches what was published, to the cent.

One thing is still open, and the build says so: four reseller customer names aren't mapped to
anyone yet. Their revenue still counts, and the build warns about them every time until a person
maps them.

## Want this on your own data?

This repo was built with open-source Dex. No Dex Enterprise workflow ran here. But every piece
of work was written the way [Dex Enterprise](https://trydex.ai/enterprise) takes it in, so you
can see what that would look like. On your own dbt project, it runs the same loop in your CI,
on your warehouse, under your keys, and nothing merges without your review.
[docs/dex-enterprise.md](docs/dex-enterprise.md) maps each request here to the workflow that
would run it. Or just [book a demo](https://trydex.ai/book-demo?type=dex-enterprise).

## The details

The README is for people. The rest is written for agents and for anyone who wants to check the
work:

- [AGENTS.md](AGENTS.md): how an agent answers questions and changes the project
- [docs/definition.md](docs/definition.md): every policy, and why
- [models/semantic.yml](models/semantic.yml): the 34 governed metrics
- [docs/lineage.md](docs/lineage.md): the lineage, one diagram per question, and every node in a table ([interactive](https://exmergo.github.io/net-revenue-retention/))
- [docs/breakdowns.md](docs/breakdowns.md): customers, design partners, trials, resellers, cohorts
- [docs/data-quality.md](docs/data-quality.md): every problem in the raw data, measured
- [docs/lifecycle.md](docs/lifecycle.md): explore, transform, maintain, as it happened here
- [docs/drift-story.md](docs/drift-story.md): what November broke and how it was fixed
- [docs/dex-enterprise.md](docs/dex-enterprise.md): each request, and the Enterprise workflow that would run it
- [docs/requests/](docs/requests/README.md) and [.dex/review/](.dex/review/README.md): the request trail and the raw evidence

## Contribute

```bash
bash scripts/bootstrap.sh
uv run --frozen pytest -q                # about three minutes, all local
uv run --frozen ruff check . && uv run --frozen ruff format --check .
uv run --frozen choam-nrr trail          # every file traces to a plan
```

The tests rebuild everything from scratch and check it against the known answer. No network,
no credentials. Please read [CONTRIBUTING.md](CONTRIBUTING.md) and the
[code of conduct](CODE_OF_CONDUCT.md).

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). CHOAM AI and every company in it are
fictional, inspired by Dune.
