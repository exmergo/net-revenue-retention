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
uv run --frozen pytest
```

The raw sources under `raw/` are committed; `generate` reproduces them byte for byte. What they
contain, and every policy the governed models must implement, is in
[docs/requests/001-raw-sources.md](docs/requests/001-raw-sources.md). What exploring them with Dex
found, measured and with the policy that answers each problem, is in
[docs/data-quality.md](docs/data-quality.md) and the Scope Report
[docs/requests/000-scope-nrr.md](docs/requests/000-scope-nrr.md).

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). CHOAM AI and every company in the dataset are fictional.
