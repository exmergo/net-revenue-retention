# 016 · Reseller workspaces in the cost-to-serve workspace map

| | |
|---|---|
| Request Kind | `model` (BR-12, `int_reseller_workspace_map`) |
| Issue | #29 (the Build Request), for exmergo/ai-cost-to-serve |
| PR | #30 |
| Depends on | 002, 004, 015 |
| Plans | models `p25c7de8ed2` |
| Evidence | `.dex/review/` 161–171 |
| Built with | open-source Dex (`exmergo-dex-core` 1.19.2) in an agent session; no Dex Enterprise run is implied |

The cost-to-serve export (015) mapped workspaces to parents through Stripe customers only.
Reseller workspaces have no Stripe customer, so they were left out: 54 workspaces with usage in
Aug to Oct 2026, 10.3% of that quarter's credits. In
[exmergo/ai-cost-to-serve](https://github.com/exmergo/ai-cost-to-serve) their inference cost
would have gone to `unattributed` while their parents' revenue arrives through the reseller
statements. This request maps them. No locked NRR policy changes: ARR, NRR and every existing
truth key are untouched.

## The rule

- **Source.** The partners keep a register of the workspaces they serve
  (`raw/resellers/workspaces.csv`): reseller, the end customer as their statements name it, and
  the workspace id as they wrote it.
- **Resolution.** The end customer resolves through `int_reseller_customer_map` exactly as the
  statement lines do: normalized name, then a reviewed override, else `UNMAPPED-<RESELLER>`. A
  workspace's usage lands on the parent its revenue lands on, a placeholder included.
- **Stripe wins.** A workspace a non-test Stripe customer also lists keeps the Stripe mapping
  (a reseller customer that moved to a direct contract keeps its workspace).
- **Spelling.** Workspace ids are normalized as usage metering's are (trim, lowercase,
  `-` → `_`). End-customer names are kept as written.
- Test customers' workspaces stay unmapped.

## What was built

| Plan | What | Result |
|---|---|---|
| `p25c7de8ed2` | `stg_reseller__workspaces` (the register, normalized) and `int_reseller_workspace_map`, with declarations; source `raw.reseller_workspaces` | `missing: []`, no contradiction. `build --verify`: `validated`, 0 introduced findings (`163`–`165`) |

The register holds 63 rows, every name one the statements carry (`162`). 5 workspaces are also
on a Stripe customer (channel moves) and keep that mapping, so the map adds **58**: fremen 23,
guild 19, spacing 16, of which 4 resolve to a placeholder parent. After it, the only usage
workspaces with no parent are the 6 on test customers (`166`).

`int_reseller_workspace_map` declares no population parent: its rows are the register's minus
the workspaces Stripe claims, recorded as a request-tier assumption on `workspace_id`.

## The export

`nrr_workspace_map.csv` gains the 58 workspaces with an empty `stripe_customer_id`, under the
same validity rule (from the calendar start; a reviewed acquisition splits the window): 449 rows
at the October 2026 build. No column changes. Every read still goes through
`dex explore query`, its reason in `src/choam_nrr/export.py`.

## Truth

The generator records each partner's register as it builds reseller customers
(`World.reseller_workspaces`, the end customer named as on the first statement) and renders it.
Every existing raw file is byte-identical. `truth.json` gains `reseller_workspace_map` (per
workspace: reseller, end customer, parent), computed by `metrics._reseller_workspace_truth` with
the spine's own name resolution.

- `tests/test_models.py::test_int_reseller_workspace_map_equals_truth`
- `tests/test_models.py::test_every_non_test_usage_workspace_is_mapped`
- `tests/test_export.py::test_every_paying_customer_workspace_maps_to_its_truth_parent`: the 58
  reseller workspaces on their truth parents.

The Phase 2 scope session (000) replays against a fresh load and must equal its committed
evidence. The register arrived after it, so `tests/test_scope.py` leaves it out of the replay
(`LATER_SOURCES`): that evidence still records what Phase 2 scoped.

## Baseline re-pinned

`choam-nrr check` passed before the re-pin with the additions reported as low drift:
`table_added` (`raw.reseller_workspaces`), `model_added` and `declaration_added` on both
models. These are the intended changes, so the October baseline is re-pinned with
`choam_nrr.drift.baseline` (`167`–`171`: `explore map --full`, `explore relationships --verify
--use-project`, `maintain snapshot` then the PII sanitization, `maintain check`,
`maintain verify`). Against it, `maintain check` reports the same five Standing Findings as
before and nothing else.

The lineage (`docs/lineage.md`, `docs/lineage.html`) places both models with the reseller and
parent-account policies of `docs/definition.md`, which gains the rule under *Resellers*.
