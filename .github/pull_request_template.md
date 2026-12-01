## What changes

<!-- One or two sentences. "Closes #N" for the issue this pull request answers. -->

## Request trail

- Request doc: `docs/requests/NNN-*.md` (Request Kind, Issue, PR, Plan(s), Evidence, Built with)
- Dex plan(s): `p…`
- Evidence: `.dex/review/NN-*.json`

## Checklist

- [ ] The definition is locked on the master plan (label `plan`), or this PR does not change one.
- [ ] Models, tests and metrics changed only through `dex transform plan` / `dex semantic plan` → `apply`; I read the diffs, warnings and row attribution.
- [ ] `dex transform build --target dev --verify` reported `verification.ran: true`, nothing blocking.
- [ ] The envelopes I relied on are saved under `.dex/review/`, machine-local paths shortened, no PII value committed.
- [ ] `uv run --frozen choam-nrr trail --write` reports `complete: true`, and the regenerated `docs/requests/README.md` is committed.
- [ ] `uv run --frozen pytest -q`, `ruff check .` and `ruff format --check .` pass.
- [ ] `choam-nrr check` passes, or this PR changes a definition and includes the reviewed `.dex/snapshot.json`.
- [ ] Docs (`docs/definition.md`, `docs/breakdowns.md`, `AGENTS.md`) describe any new metric or policy.

## Baseline

- [ ] No baseline change
- [ ] Baseline re-pinned (`dex maintain snapshot`): findings reviewed and listed below

<!-- Paste the `maintain check` findings you accepted, with why each is intended. -->
