# Explore, Transform, Maintain: the Dex lifecycle in this repository

Every number this repository publishes went through three steps with
[open-source Dex](https://github.com/exmergo/dex), run by a coding agent in a session and
reviewed by a person: **explore** the raw data before any SQL, **transform** it through
reviewable plans, **maintain** it against a committed baseline. This page shows each step as it
happened here, with the commands and the evidence they left.

Agents read the installed skills under `.agents/skills/{explore,transform,maintain}/SKILL.md`.
Inside this repository, always run the engine pinned in `uv.lock`: `uv run --frozen dex …`.

| Step | Dex commands | What it produced here | Request docs | Evidence |
|---|---|---|---|---|
| **Explore** | `connect test`, `explore inventory`, `map`, `profile`, `relationships --verify`, `query` | the Scope Report: 32 data-quality problems measured, each with the policy that answers it; 0 joins inferable without normalization | [000](requests/000-scope-nrr.md), [data-quality.md](data-quality.md) | `.dex/review/03`–`20` |
| **Transform** | `transform plan` → `apply` → `build --target dev --verify`; `transform compare`; `semantic plan` | 36 models, 12 singular tests, 2 macros and 34 metrics, in 16 applied plans; every file byte-equal to its plan | [002](requests/002-staging.md)–[008](requests/008-semantic-arr-nrr.md), [011](requests/011-drift-baseline.md), [012](requests/012-november-reconcile.md) | `.dex/review/21`–`54`, `72`–`80`, `90`–`97` |
| **Maintain** | `maintain verify`, `maintain snapshot`, `maintain check`, `maintain reconcile`, `transform test --mutate` | the October baseline, a mutation score, the November drift story: 4 planted drifts found, 3 decisions escalated | [011](requests/011-drift-baseline.md), [012](requests/012-november-reconcile.md), [drift-story.md](drift-story.md) | `.dex/review/81`–`89`, `98`–`109` |

The trail from each file to the plan, request, issue, pull request and evidence behind it is
[requests/README.md](requests/README.md), generated and checked by `choam-nrr trail`.

## Explore: measure before you write SQL

```bash
uv run --frozen choam-nrr load                       # raw/ -> warehouse/analytics.duckdb, schema raw
uv run --frozen dex connect test
uv run --frozen dex explore inventory --rank --all
uv run --frozen dex explore map --detail
uv run --frozen dex explore profile raw.stripe_customers --columns all
uv run --frozen dex explore relationships --verify --infer-by-overlap
uv run --frozen dex explore query "select count(*) from raw.usage_daily"
```

`choam-nrr scope` replays the whole Phase 2 session into a scratch workspace and rewrites the
measured section of [data-quality.md](data-quality.md); `tests/test_scope.py` checks the result
equals the committed evidence, timestamps aside.

What exploring found that nobody would have guessed:

- **Dex inferred 0 joins.** Every cross-source key needs a normalization first (HubSpot ids
  hidden in Stripe metadata under three keys, workspace ids spelled two ways, reseller customers
  by free-text name), and Stripe names its own foreign keys without `_id`. Each join was written
  as a probe with the documented normalization and measured: match, orphan and fan-out counts.
- **The business grain is not the candidate key.** Dex proposed `ingested_at × workspace_id`
  for usage, which is unique, but the business grain is workspace × event date × credit type,
  and the reseller files have no candidate key at all until restatements are collapsed.
- **PII the detector does not flag.** Dex flags emails and names; the owners' first and last
  names and the reviewers' mailboxes are withheld by this repository's own policy, and
  `tests/test_scope.py` checks that no flagged value appears in any committed file.

## Transform: change through a plan, prove it, then build

```bash
uv run --frozen dex transform plan "BR-4 (#4): revenue lines and ARR - …" --edits-file edits.json
uv run --frozen dex transform compare <plan-id> --model dim_parent_account   # before apply
uv run --frozen dex transform apply <plan-id>
uv run --frozen dex transform build --target dev --verify --for-plan <plan-id>
```

A plan is a set of whole-file edits that Dex validates against the real schema before anything
is written: refs resolve, columns exist, the declared grain and joins are measured. It returns
diffs, warnings and a plan id; it is stored in `.dex/plans/`. Applying writes the files;
building runs `dbt build` on the dev target and then **verifies** the built nodes: row
populations, grain, joins, warned tests.

What verification caught here that a passing `dbt build` would not have:

- **A drafted population that was wrong** (BR-1, `.dex/review/24`–`29`): Dex drafted each
  reseller's statements as another reseller's parent and reported a high `population_delta`.
  The intended populations are now declared at contract tier.
- **Three ratio columns declared as fractions** (BR-6, `44`–`46`): `account_nrr` and two
  others were declared `fraction` (0 to 1); `--verify` measured values up to 9.13, and they are
  now declared as a plain `ratio`.
- **Our own mistake** (BR-9, `95`–`97`): a declaration that replaced BR-1's assumption instead
  of adding to it. A follow-up plan restored it.

`transform compare` proved two refactors changed no row before they were applied (`37`, `41`).

The semantic layer changes the same way, through `dex semantic plan` (`50`–`52`): 38
definitions in one reviewed plan.

## Maintain: hold the build to a baseline

```bash
uv run --frozen choam-nrr check      # dex maintain verify + every metric answers + maintain check
uv run --frozen choam-nrr drift      # November lands with planted drift: maintain check + reconcile
uv run --frozen dex maintain snapshot  # only after reviewing a new state; commit .dex/snapshot.json
```

`.dex/snapshot.json` is the accepted October baseline, committed like a lockfile. `maintain
check` re-measures schema, volume, grain, verified joins and semantic definitions against it.
Two coverage contracts (a `relationships` test at `warn` against a reviewed seed) make value
drift visible too: a new price nobody catalogued, a company re-parented under a group nobody
reviewed.

The November story is [drift-story.md](drift-story.md): 13 findings, every one held to a named
cause; 4 planted drifts, 3 of their consequences, 3 recurring by design, 3 standing.
`maintain reconcile` proposed 0 mechanical and 13 advisory edits. The mechanical part went
through `dex transform` (BR-9); the three business decisions went to a person, as
[#13](https://github.com/exmergo/net-revenue-retention/issues/13). Once they were decided on the
master plan, one Build Request ([#19](https://github.com/exmergo/net-revenue-retention/issues/19),
BR-10) applied them through `dex transform`. Every rewrite was held to October row for row, and
`choam-nrr drift --resolve` replays November before and after finance's review: 119.9%, then
117.0% with every closed month unchanged to the cent.

`dex transform test --mutate` measured the tests (`86`): of 264 defects planted in 24 models, 54
are caught. That number is the honest starting point for test coverage, not a claim of it.

## Your change, step by step

1. **Agree the definition first.** If no locked row on the [master plan](https://github.com/exmergo/net-revenue-retention/issues/1)
   covers it, comment there. Then open a [Build Request](https://github.com/exmergo/net-revenue-retention/issues/new?template=build-request.yml)
   with its kind, grain or `expect`.
2. **Explore** any table you have not profiled in this session.
3. **Plan, compare, apply, build with `--verify`.** Read the diffs and warnings; keep the plan id.
4. **Save the envelopes** you relied on under `.dex/review/` (machine-local paths shortened), and
   write `docs/requests/NNN-*.md` with the Request Kind, issue, PR, plan(s) and evidence.
5. **Run** `choam-nrr build`, `check`, `trail --write`, and `pytest`.
6. **A definition change re-pins the baseline** (`maintain snapshot`) after the findings are
   reviewed, and the pull request lists each accepted finding.
