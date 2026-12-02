# Contributing

Participation follows the [code of conduct](CODE_OF_CONDUCT.md). Report vulnerabilities
privately as described in [SECURITY.md](SECURITY.md).

The value of this repository is its definitions and the trail behind each number, so how a
change is made matters as much as the change.

## Before you write code: agree the definition

The NRR policies are locked on the [master plan](https://github.com/exmergo/net-revenue-retention/issues/1)
(label `plan`) and explained in [docs/definition.md](docs/definition.md). To change one, or to
add one no locked row covers, **comment on the master plan first**. Then open a
[Build Request](https://github.com/exmergo/net-revenue-retention/issues/new?template=build-request.yml)
(one Request Kind, its `grain` or `expect`) or, for a goal that is not yet a change, a
[Scope Request](https://github.com/exmergo/net-revenue-retention/issues/new?template=scope-request.yml).
A pull request that invents a policy can't be reviewed.

## Set up Dex

Every model, test and metric is changed through [Dex](https://github.com/exmergo/dex).

1. **Install [`uv`](https://docs.astral.sh/uv/getting-started/installation/).**
2. **Bootstrap:** `bash scripts/bootstrap.sh`. It installs the Dex engine pinned in `uv.lock`, so
   `uv run --frozen dex …` runs the version CI uses.
3. **Give your coding agent the Dex skills**, so it can Explore, Transform and Maintain:
   - **Claude Code:** `/plugin marketplace add exmergo/exmergo-agent-plugins`, then
     `/plugin install dex@exmergo` (`/dex:explore`, `/dex:transform`, `/dex:maintain`).
   - **Codex:** `npx skills add exmergo/dex --agent codex`.
   - **Any other agent:** `npx skills add exmergo/dex`, or point it at [AGENTS.md](AGENTS.md).

   The skills are also vendored under `.agents/skills/`, pinned by `skills-lock.json`.
4. **Build and check:** `uv run --frozen choam-nrr generate`, `build`, `check`, as in the
   README. `uv run --frozen dex connect test` confirms Dex sees the warehouse.

Inside this repository, always run Dex as `uv run --frozen dex`, so the engine matches the lock
file even if your agent's plugin is newer.

## Making the change

The full walk-through is [docs/lifecycle.md](docs/lifecycle.md#your-change-step-by-step). In short:

1. **Explore** every table you have not profiled in this session before writing SQL against it.
2. **Plan** with `dex transform plan` (or `dex semantic plan` for metrics), read the diffs,
   warnings and row attribution, use `dex transform compare` for a refactor, then **apply** the
   plan id and **build** with `--target dev --verify`. Never hand-edit a model, test, macro or
   `models/semantic.yml`: `choam-nrr trail` fails when a governed file differs from what its last
   plan applied.
3. **Keep the evidence.** Save the Dex envelopes you relied on as the next numbered files in
   `.dex/review/` (machine-local paths shortened, no PII value; `choam_nrr.drift.save` does both)
   and add a row to `.dex/review/README.md`.
4. **Write the request doc**, `docs/requests/NNN-*.md`, with the header rows `Request Kind`,
   `Issue`, `PR`, `Plan(s)`, `Evidence` and `Built with`. Then `uv run --frozen choam-nrr trail
   --write` and commit the regenerated `docs/requests/README.md`.
5. **Hold it to the truth.** A change to the numbers changes the generator's reference
   implementation (`src/choam_nrr/generator/`) and `tests/fixtures/truth.json` in the same pull
   request, and the models must reproduce it to the cent.
6. **Re-pin the baseline** (`dex maintain snapshot`) only when the pull request intends to change
   what the drift check accepts, and list each accepted finding in the pull request.

## Before you open the pull request

```bash
uv run --frozen ruff check . && uv run --frozen ruff format --check .
uv run --frozen choam-nrr trail
uv run --frozen pytest -q
```

The tests need no network or credentials. They regenerate the raw sources in an isolated
directory and build them into a fresh DuckDB through Dex. CI runs the same on Python 3.11 and
3.12.

Do not commit DuckDB files, `.data/`, `target/`, the Dex query ledgers or `.dex/cache.json`
(it holds profiled values). Dex's plans, snapshot and review envelopes are engineering evidence
and stay in Git.

Declare dependencies in `pyproject.toml` and commit the regenerated `uv.lock`. A Dex, dbt or
MetricFlow upgrade is a change to how metrics execute: rebuild, run `choam-nrr check` against the
committed baseline and explain every finding. Workflow actions are pinned by commit SHA.

Keep the Apache-2.0 notices. CHOAM AI and every company in the data are fictional; keep them so.
