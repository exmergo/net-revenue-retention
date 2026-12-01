# Net revenue retention, built with Dex

**The billing dashboard says NRR is 94%. Governed, at the parent account, it is 117%.**

This repository shows how a Seed-stage startup gets an investor-grade net revenue retention number ready for its Series A, from raw data that is messy in every way real startup data is. The company is **CHOAM AI**, a fictional AI agent platform for engineering teams. Its billing export, CRM, reseller statements, design-partner sheet, usage metering and FX rates are generated deterministically, and every model and metric on top of them is built and kept healthy with [Dex](https://github.com/exmergo/dex): explore, transform, maintain.

> [!NOTE]
> Work in progress. The build is tracked as one issue per phase: see the [master plan](https://github.com/exmergo/net-revenue-retention/issues?q=label%3Aplan).

Stack: DuckDB, dbt, MetricFlow, and Dex. Free to run locally, with no SaaS and no paid warehouse.

```bash
bash scripts/bootstrap.sh
uv run --frozen choam-nrr generate   # deterministic raw sources + tests/fixtures/truth.json
uv run --frozen choam-nrr load       # raw/ -> warehouse/analytics.duckdb, schemas raw and seeds
uv run --frozen choam-nrr scope      # replay the Dex exploration -> .dex/review/, docs/data-quality.md
uv run --frozen choam-nrr build      # load + `dex transform build --verify`: staging -> spine -> ARR -> NRR
uv run --frozen choam-nrr check      # `dex maintain verify`, every metric answers, `maintain check` vs .dex/snapshot.json
uv run --frozen choam-nrr drift      # November 2026 lands with planted drift: `maintain check` + `reconcile`
uv run --frozen choam-nrr question headline
uv run --frozen dex explore semantic query nrr,grr,arr,nrr_naive --group-by metric_time__month
uv run --frozen pytest
```

`choam-nrr questions` lists the recipes: `headline`, `bridge` (the naive → governed waterfall),
`accounts`, `account <name>`, `motions`, `resellers`, `cohorts`, `sensitivity` and `status`.
Each prints a table, or with `--format json` an envelope with its period, the governed metrics
it read, coverage, source revision, code digest and every Dex call behind it. See
[docs/requests/009-cli-recipes.md](docs/requests/009-cli-recipes.md).

The raw sources under `raw/` are committed; `generate` reproduces them byte for byte. What they
contain, and every policy the governed models must implement, is in
[docs/requests/001-raw-sources.md](docs/requests/001-raw-sources.md). What exploring them with Dex
found, measured and with the policy that answers each problem, is in
[docs/data-quality.md](docs/data-quality.md) and the Scope Report
[docs/requests/000-scope-nrr.md](docs/requests/000-scope-nrr.md).

The governed dbt project (staging, account spine, revenue lines, ARR, NRR, the naive → governed
bridge, data tests) and the MetricFlow layer in `models/semantic.yml` were built one Build Request
at a time through `dex transform plan` / `apply`: see
[docs/requests/002-staging.md](docs/requests/002-staging.md) through
[008-semantic-arr-nrr.md](docs/requests/008-semantic-arr-nrr.md). They reproduce
`tests/fixtures/truth.json` to the cent.

Keeping it healthy is Phase 5: `.dex/snapshot.json` is the committed drift baseline, taken with
`dex maintain snapshot` on the October build, and `choam-nrr drift` replays **Dex Enterprise's
Drift Check by hand**: `choam-nrr generate --drift 2026-11` lands November with four planted
changes (a reseller renames a column, Stripe sells an uncatalogued price, HubSpot re-parents two
companies, metering re-delivers a closed month), `dex maintain check` reports each, and
`dex maintain reconcile` proposes the fixes. Mechanical ones went through `dex transform`; the
three business decisions are [#13](https://github.com/exmergo/net-revenue-retention/issues/13).
The story is [docs/drift-story.md](docs/drift-story.md).

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). CHOAM AI and every company in the dataset are fictional.
