# Agent guide

This repository computes CHOAM AI's net revenue retention from messy, synthetic exports, with
dbt, MetricFlow and DuckDB, built and kept healthy with Dex. Read [README.md](README.md) first,
then [docs/definition.md](docs/definition.md) before you touch a number.

## Answering a question

1. `uv run --frozen choam-nrr question status`: is the build checked and ready? If not, run
   `choam-nrr build` then `choam-nrr check`.
2. Prefer a recipe (`uv run --frozen choam-nrr questions` lists them): `headline`, `bridge`,
   `accounts`, `account <name or id>`, `motions`, `resellers`, `cohorts`, `sensitivity`,
   `status`. Use `--format json` to read the envelope: period, governed metrics, coverage,
   provenance and every Dex call.
3. When no recipe fits, query the governed metrics. Discover names, never guess them:
   `uv run --frozen dex explore semantic list`, then
   `uv run --frozen dex explore semantic query <metrics> --group-by metric_time__month[,<dimension>]`.
   - ARR metrics are month-end balances, non-additive over time: always group by or filter on
     `metric_time__month`, never sum across months.
   - Ratios (`nrr`, `grr`, `nrr_committed`, `nrr_reported_currency`, `nrr_naive`,
     `logo_retention`, `top5_concentration`, `unmapped_reseller_share`) are fractions: 1.17 is
     117%.
   - `nrr_naive` is "a billing-only calculation". Never call it any vendor's output.
   - NRR exists from 2025-06 (the first month with a 12-month base). Oct 2026 is the latest
     complete month; Nov 2026 exists only in the drift story.
4. Ad-hoc SQL goes through `uv run --frozen dex explore query`, read-only and PII-guarded, and
   only for what the metrics cannot express. Say so in the answer.

## Changing the project

- Use the installed Dex skills in `.agents/skills/{explore,transform,maintain}/SKILL.md`. Run
  the engine with `uv run --frozen dex ...` (pinned in `pyproject.toml`).
- Explore before writing SQL against any table you have not profiled in this session.
- Change models, tests and the semantic layer through `dex transform plan` / `apply` (and
  `dex semantic plan`), never by hand-editing. `choam-nrr trail` fails if any governed file
  differs from what its last applied plan wrote. Save the envelopes you rely on under
  `.dex/review/` (next number; `choam_nrr.drift.save` shortens paths and withholds PII).
- Definitions are locked in the master-plan issue (label `plan`); every one is explained in
  [docs/definition.md](docs/definition.md). Do not invent a policy; if one is missing, ask.
- Each issue is closed by its own PR, which adds its `docs/requests/NNN-*.md` (header rows
  `Request Kind`, `Issue`, `PR`, `Plan(s)`, `Evidence`, `Built with`) and its `.dex/review/`
  evidence, then runs `uv run --frozen choam-nrr trail --write`.
- New requests are written in Dex Enterprise's format (the issue body is one YAML request
  document): see `.github/ISSUE_TEMPLATE/` and [docs/dex-enterprise.md](docs/dex-enterprise.md).
  Policies go in `description`; `expect` values must be exact.
- This repository was built with open-source Dex in agent sessions. Never write that a Dex
  Enterprise workflow ran here.

## Checks before a PR

```bash
uv run --frozen ruff check . && uv run --frozen ruff format --check .
uv run --frozen choam-nrr trail
uv run --frozen pytest -q
```

## Exporting revenue to ai-cost-to-serve

`uv run --frozen choam-nrr export cost-to-serve --out <dir>` writes monthly billed revenue per
parent (`fct_revenue_monthly`, metric `billed_revenue`, a flow summed across months), the
workspace map and the naive Stripe basis, every row stamped with the commit. Commit first: an
export from a dirty tree is refused. See [docs/requests/015](docs/requests/015-revenue-monthly-export.md).

## Where things are

| Path | What |
|---|---|
| `src/choam_nrr/generator/` | the deterministic generator and reference implementation of every policy |
| `raw/`, `seeds/`, `tests/fixtures/truth.json` | the committed sources and the answer the models must reproduce |
| `models/`, `data_tests/`, `macros/` | the dbt project; `models/semantic.yml` is the MetricFlow layer |
| `src/choam_nrr/recipes.py`, `recipe_sql.py` | the recipes, and every ad-hoc read with its reason |
| `src/choam_nrr/export.py` | `choam-nrr export cost-to-serve`, and every read behind it with its reason |
| `src/choam_nrr/drift.py`, `.dex/snapshot.json` | the drift classification and the accepted baseline |
| `src/choam_nrr/trail.py` | the request-trail check and the Enterprise request shape |
| `src/choam_nrr/lineage.py`, `docs/lineage.md`, `docs/lineage.html` | the lineage from dbt's manifest: diagrams by question, a table of every node, and the interactive page (graph data embedded as JSON). After a model, test or metric change, `choam-nrr build` then `choam-nrr lineage --write` |
| `.dex/plans/`, `.dex/review/`, `docs/requests/` | every Dex plan, the saved envelopes, and one doc per request |
