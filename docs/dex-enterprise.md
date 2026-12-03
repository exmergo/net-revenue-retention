# Dex Enterprise: the workflow behind this repository's issues

> [!IMPORTANT]
> **This repository was built with open-source Dex in an agent session.** A coding agent ran
> the `dex` CLI (`exmergo-dex-core` 1.19.2, pinned in `uv.lock`) with the Explore, Transform and
> Maintain skills, and a person reviewed and merged each pull request. **No Dex Enterprise
> workflow ran on this repository.** What follows maps each piece of work here to the
> Enterprise workflow that would run it, so you can see what that would look like on your own
> project. It describes the product; it does not report a run.

[Dex Enterprise](https://trydex.ai/enterprise) is the agentic harness around open-source Dex,
deployed on your own infrastructure. It has three workflows:

| Workflow | Starts from | Leaves behind |
|---|---|---|
| **Scope** | a goal, written on an issue | a Scope Report on the issue: the data that exists, its grain and joins, data-quality risks, the decisions still open, and Draft Build Requests. It never changes the project and never puts a data value in the report |
| **Build** | a Build Request, written on an issue | a **draft pull request** with the dbt change, built on your dev target and verified; or *Needs Clarification* on the issue when a business definition is missing, instead of a guess |
| **Fix** | a schedule | a drift check against the baseline your team accepted (schema, volume, grain, semantics): mechanical fixes as draft pull requests, anything that needs judgment as an issue that names the decision |

It runs in your own CI (GitHub Actions), as an app you register, with your own warehouse
credentials and your own model provider account. The record of every run stays in your
environment. It opens draft pull requests and **never merges them**: your reviewers and branch
rules decide, as for anyone on the team.

## The same trail, made by hand

The master plan of this repository ([#1](https://github.com/exmergo/net-revenue-retention/issues/1))
was written so that every phase issue reads as a Scope or Build Request, and every phase was
closed by one pull request carrying what an Enterprise run leaves behind:

| An Enterprise run leaves | Here, by hand |
|---|---|
| the request, on the issue | the phase issue, and `docs/requests/NNN-*.md` with its Request Kind, issue, PR, plans and evidence |
| a grounded, validated plan | the Dex plan in `.dex/plans/<plan-id>.json`, applied with `dex transform apply` |
| a dev build that was verified | `dex transform build --target dev --verify`, its envelope in `.dex/review/` |
| a draft pull request | the phase pull request, reviewed and merged by a person |
| a drift check against an accepted baseline | `.dex/snapshot.json` and `choam-nrr drift` ([drift-story.md](drift-story.md)) |

[requests/README.md](requests/README.md) is the resulting trail: every model, data test, macro
and metric traces to an applied plan, a request doc, an issue, a pull request and evidence, and
is byte-equal to what its plan applied. `choam-nrr trail` checks it and CI runs that check.

## Each request, and the workflow that would run it

| Request | Here | Workflow | What changes under Enterprise |
|---|---|---|---|
| [000](requests/000-scope-nrr.md) Scope Report (#3) | an agent ran `dex explore …`; the report and 44 probes were written up and committed | **Scope** | The issue's goal is the Scope Request (the [Scope Request form](https://github.com/exmergo/net-revenue-retention/issues/new?template=scope-request.yml) prefills this one). The report is posted on the issue, with the Draft Build Requests that became #4's checklist |
| [001](requests/001-raw-sources.md) Raw sources (#2) | a Python generator writes the synthetic exports | none | Generating source data is application code, outside every Build Request Kind. In a real company the exports already exist |
| [002](requests/002-staging.md), [003](requests/003-account-spine.md), [005](requests/005-revenue-and-arr.md), [006](requests/006-nrr.md) staging, spine, ARR, NRR (#4) | one Dex plan per Build Request, each writing several models | **Build**, kind `model` | A `model` request names one model and its `grain`, so each of these is several Build Requests, one per model. The grain is the requester's decision: a request without it is refused, not guessed |
| [004](requests/004-spine-data-quality.md), [007](requests/007-mart-data-quality.md) data quality (#4) | `pe8093ed11b`, `p15ca517722` | **Build**, kind `data_quality` | As written: up to 16 existing models and the rules in the requester's words. A rule the data already breaks is reported as a Standing Violation, like the four unmapped reseller names here |
| [008](requests/008-semantic-arr-nrr.md) semantic layer (#4) | one `semantic plan` with 38 definitions | **Build**, kind `semantic_metric` | One Build Request per metric, each with `expect` values from `tests/fixtures/truth.json`. Build checks the built metric against them exactly and never shows them to the model, so it cannot write a metric that merely returns them |
| [009](requests/009-cli-recipes.md) CLI recipes (#5) | Python under `src/`, plus one declarations plan | none (recipes); `data_quality` (`pe089ee53b6`) | Application code is outside every Build Request Kind; it is ordinary engineering. The population declarations are a `data_quality` request |
| [010](requests/010-recipe-metrics.md) draft metrics (#5) | four Draft Build Requests, not built | **Build**, kind `semantic_metric` | Ready to submit: each names its metric, definition and expected values |
| [011](requests/011-drift-baseline.md) drift baseline (#6) | BR-8, then `maintain snapshot` | **Build** (`model` + `data_quality`), then **Fix**'s baseline | BR-8 is two requests: `stg_plan_catalog` (`model`) and the two coverage contracts (`data_quality`). The accepted baseline is what every scheduled Fix check compares against |
| [012](requests/012-november-reconcile.md) November drift (#6) | `choam-nrr drift` replays the check by hand; BR-9 fixed the mechanical part; three decisions became #13 | **Fix**, then **Build** `model` | On a schedule, Fix would report the four drifts against the accepted baseline. Here `maintain reconcile` classed all 13 proposals as advisory (0 mechanical, because these staging models were written through `transform plan`, not scaffolded by Dex), so the fixes would come back as proposals for a person, who turned them into BR-9: a `model` Build Request. The three business decisions would be filed as an issue that names them, like [#13](https://github.com/exmergo/net-revenue-retention/issues/13). The baseline moves only when a person approves it |
| [013](requests/013-trail-docs-ci.md) trail, docs, CI (#7) | this documentation and CI | none | Documentation and CI are not a Build Request Kind |
| [014](requests/014-november-decisions.md) November decisions (#19, closes #13) | the decisions locked on #1, then BR-10: four plans through `dex transform`, `choam-nrr drift --resolve` | **Build**, kind `model` | The issue body is the request, word for word: three policies in `description`, `grain` set, no key Enterprise would refuse. Build would answer with a draft pull request built and verified on dev. Here the rewrites were held to October row for row, since `transform compare` refused the recursive spine. The reviewed facts (the prices, the acquisition dates) are seeds a person signs off, never something Build would invent |

## Writing a request Enterprise can read

The issue forms in this repository use Enterprise's request format: **the issue body is the
request**, one YAML document, and the title and comments are prose around it.

- [Build Request](https://github.com/exmergo/net-revenue-retention/issues/new?template=build-request.yml):
  `schema_version: 2`, one `kind` (`semantic_metric`, `model` or `data_quality`), and that
  kind's fields: `metric` and `expect`, `model` and `grain`, or `models` and `rules`.
- [Scope Request](https://github.com/exmergo/net-revenue-retention/issues/new?template=scope-request.yml):
  `kind: scope`, a `goal`, and optionally the `relations` you already know.

Two rules worth knowing before you write one:

- **Policies go in the description.** The format refuses any key it does not know, because a
  request may not name an authority (an actor, a repository, a budget). Write each policy as a
  line of `description` (or of `rules`); a `policies:` key would be refused.
- **State `expect` values you know exactly.** They are compared exactly, at the key the engine
  returns (`2026-10-01T00:00:00` for a month). A count or a balance to the cent works; an NRR
  rounded to 1.17 does not equal the engine's 1.1699995958…

`tests/test_trail.py` holds both forms to that format: each renders, as GitHub writes it, into
a document of the right shape, and the Build Request's `expect` values hold exactly against the
governed metric queried through Dex on a fresh DuckDB build. That checks the shape and the
numbers; it is not an Enterprise run.

## Have Dex Enterprise run this for you

On your own dbt project, the same loop runs without an agent session for each change: a goal
or a ticket on an issue, a draft pull request or a report back, and drift checked on a schedule,
in your CI, on your warehouse, under your keys. [Book a demo](https://trydex.ai/book-demo?type=dex-enterprise)
or read more at [trydex.ai/enterprise](https://trydex.ai/enterprise).

To do it yourself with open-source Dex, as this repository did, start with
[lifecycle.md](lifecycle.md).
