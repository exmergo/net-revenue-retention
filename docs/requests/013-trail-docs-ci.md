# 013 · Request trail, docs, CI and launch

| | |
|---|---|
| Request Kind | none (documentation, CI and application code, outside every Build Request Kind) |
| Issue | #7 (Phases 6 and 7 of #1) |
| PR | #15 |
| Depends on | 000–012 |
| Evidence | `.dex/review/` 110–112 |
| Built with | open-source Dex (`exmergo-dex-core` 1.19.2) in an agent session; no Dex Enterprise run is implied |

## Request

Make the trail checkable and the repository ready to publish: issue forms in Dex Enterprise's
request format; a map from each request here to the Enterprise workflow that would run it,
explicit that this repository was built with open-source Dex in an agent session; every model
and metric traced to a request, a plan ID, a PR and evidence; the README, the definition, the
breakdowns, the lifecycle and the agent guide; the community files; CI. Ask before the
repository goes public.

No model, test, macro or metric changes, so no Dex plan.

## What was built

| Piece | Where |
|---|---|
| Issue forms | `.github/ISSUE_TEMPLATE/build-request.yml` (one Request Kind; `grain`, `expect`; policies in `description`), `scope-request.yml`, `bug.yml`, `config.yml` |
| Enterprise map | [../dex-enterprise.md](../dex-enterprise.md); README section "Have Dex Enterprise run this for you" |
| Request trail | `choam-nrr trail` (`src/choam_nrr/trail.py`) and the generated index [README.md](README.md) |
| Docs | `README.md`, [../definition.md](../definition.md), [../breakdowns.md](../breakdowns.md), [../lifecycle.md](../lifecycle.md), `AGENTS.md` |
| Community | `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `.github/pull_request_template.md`, `.github/dependabot.yml` |
| CI | `.github/workflows/ci.yml`: `uv sync --locked`, ruff, the trail, then pytest in named steps (generator truth, scope replay, build, metrics = truth, recipes, drift caught, trail), Python 3.11 and 3.12 |
| Launch | repository description and topics; social preview `docs/assets/social-preview.png` (rendered from `social-preview.html`) |

## The trail check

`choam-nrr trail` reads `.dex/plans/`, the request docs and `.dex/review/`, and fails on any gap:

1. every governed file (`models/**`, `data_tests/`, `macros/`, `dbt_project.yml`,
   `seeds/_seeds.yml`) was written by an applied plan and is **byte-equal** to what the last plan
   that wrote it applied;
2. every applied plan is named in a request doc's Plan(s) row;
3. every request doc has a Request Kind, Issue, PR, Evidence and Built-with row; every evidence
   file it cites exists, and every file in `.dex/review/` is cited;
4. every metric in `models/semantic.yml` traces to the plan that defined it.

Result on this branch: 14 request docs, 16 applied plans, 90 governed files and 34 metrics, no
gap. Every file matched its plan byte for byte the first time it was checked: nothing had been
hand-edited since Phase 3. Seven plans were never applied (six drafts superseded by a later plan
for the same request, and the advisory reconcile plan); the index lists them.

The completeness pass fixed the docs, not the models: request docs 000–012 gained their `PR`
row and a uniform `Evidence` row, 003–008 their `Built with` row, and the Request Kind of 009,
011 and 012 now uses Enterprise's vocabulary (`build` and `maintain` are not Request Kinds:
recipes are application code, BR-8 is a `model` and a `data_quality` request, drift is Fix).

## The issue forms

Dex Enterprise reads the **issue body as the request**: one YAML document. GitHub writes a form
answer as `### <label>`, a blank line, then the text; `###` is a YAML comment, so a form with one
textarea yields exactly the request document. Any other input (a dropdown, a checkbox) would add
lines that break it, so each request form has one textarea, prefilled.

Two rules from the request format shaped the forms:

- **No `policies` key.** Unknown keys are refused (a request names no authority), so policies
  are lines of `description` or `rules`. The form says so.
- **`expect` is compared exactly.** NRR 1.17 would not equal the engine's 1.1699995958…, so the
  prefilled Build Request asks for `eligible_parents`, a count: 191 in Sep and 208 in Oct 2026.

`tests/test_trail.py` renders each form as GitHub does, checks the document's shape, and queries
`eligible_parents` through Dex on a fresh DuckDB build to check the stated values exactly, as
Build's acceptance would (`.dex/review/112`). It checks the shape and the numbers; it is not an
Enterprise run.

## Evidence

| File | Command | What it shows |
|---|---|---|
| `110` | `dex maintain verify` | the project as released: low 4, medium 1, nothing blocking (unchanged since Phase 4) |
| `111` | `dex maintain check` | against the committed October baseline: only the three Standing Findings |
| `112` | `dex explore semantic query eligible_parents,nrr,grr,nrr_committed,nrr_naive` | Sep and Oct 2026: the Build Request form's `expect` values (191, 208) and the headline |

## Decisions

- **Vendored skills are not linted.** `ruff` on `main` failed only on `.agents/skills/*/scripts`,
  vendored from `exmergo/dex` and pinned by `skills-lock.json`; they are excluded in
  `pyproject.toml` rather than restyled.
- **`src/choam_nrr.egg-info/` is untracked.** It was committed by accident; `.gitignore` already
  excluded it.
- **Labels.** Scope Requests reuse `kind:scope`; a `build-request` label was added.
- **Not public yet.** Making the repository public is asked for, not done.
