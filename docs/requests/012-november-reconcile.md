# 012 · November 2026: drift check, reconcile, new baseline

| | |
|---|---|
| Request Kind | Fix (Drift Check: `maintain check` + `reconcile`) + `model` (BR-9, staging rewrites) |
| Issue | #6 (Phase 5 of #1); decisions escalated to #13 |
| PR | #14 |
| Depends on | 011 |
| Plans | reconcile `p2163081342` (advisory, not applied); BR-9 `pdcd8e92315`, follow-up `p79e81bf2f2` |
| Evidence | `.dex/review/` 87–103, 109 |
| Built with | open-source Dex (`exmergo-dex-core` 1.19.2) in an agent session; no Dex Enterprise run is implied |

The narrative is [docs/drift-story.md](../drift-story.md). This doc is the record.

## Drift Check

```bash
uv run --frozen choam-nrr drift          # generate --drift 2026-11 into .data/drift-2026-11,
                                         # load over a copy of the warehouse, maintain check
                                         # and reconcile against .dex/snapshot.json
```

`maintain check` on the November warehouse, before any fix (`88`; the overlay's manifest is `87`):
13 findings.

| Cause | Findings |
|---|---|
| planted 1, schema | `column_added` `raw.reseller_fremen.Kunde` |
| planted 2, semantic | `join_orphans_increased` items.price_id → `stg_plan_catalog`, 0% → 0.91% |
| planted 3, spine | `join_orphans_increased` companies.parent_company_id → `reviewed_parent_companies`, 0% → 5.88% |
| planted 4, volume | `row_count_changed` `raw.usage_daily` +12.0% |
| consequences of 1 | `key_lost_uniqueness` `int_reseller_lines.reseller_line_id`, `int_reseller_customer_map.end_customer_name` |
| consequence of 4 | `row_count_changed` `stg_usage_daily` +12.0% |
| recurring | usage `workspace_id` → `int_stripe_workspace_map` (raw and staging), 15.28% → 15.69%; items.subscription_id → `int_dunning_carries` (a name-only join Dex inferred) |
| standing | the three of 011 |

Missing: none. Unexplained: none (`choam_nrr.drift.classify`). After BR-9, `choam-nrr drift`
reports the same four planted findings with no consequence left (`109`, 10 findings).

## Reconcile

`maintain reconcile` (`89`) stored plan `p2163081342`: 0 mechanical, 13 advisory. Each
advisory, reviewed:

| Advisory | Verdict |
|---|---|
| `column_added` Kunde: "no dex-scaffolded staging model; adjust by hand or with `transform plan`" | mechanical → BR-9 |
| `key_lost_uniqueness` ×2 on the reseller models: "dedup upstream, change the grain, or accept" | none of those: the cause is upstream (a NULL name); fixed by BR-9 |
| `row_count_changed` usage ×2: "check the load; if expected, re-snapshot" | the re-delivery doubles September in staging: grain repair → BR-9; whether to restate a closed month → #13 |
| `join_orphans_increased` catalogue: "investigate; a relationships test makes it visible" | the test exists and warns; whether an Agent seat is committed ARR → #13 |
| `join_orphans_increased` hierarchy: same | the test exists and warns; whether acquisitions restate history → #13 |
| `join_orphans_increased` recurring ×3 | by design; named in `choam_nrr.drift` |
| standing ×3: "review; no automatic fix" | by design (011) |

## BR-9: the mechanical fixes

One `dex transform plan` (`90`), compared on October before apply (`91`, `92`), applied (`93`)
and built on October (`94`); a follow-up (`95`–`97`) and the November build (`98`).

| Model | Change | October |
|---|---|---|
| `stg_reseller__fremen` | the customer from `Endkunde` or `Kunde` (`coalesce(*columns('^(Endkunde\|Kunde)$'))`, whichever the loaded statements carry); each amount parsed by its decimal mark | `transform compare`: equivalent, 937 rows, 0 changed |
| `stg_usage_daily` | one row per workspace × day × credit type: the latest `ingested_at` wins when a row is delivered again (`precedent`: Spacing's restatements) | `transform compare`: equivalent, 121,170 rows, 0 changed |
| `stg_stripe__prices` | YAML only: the population is every Stripe price, catalogued or not (`contract`) | no SQL change |

| `stg_hubspot__companies` | YAML only: the population is every HubSpot company, not the reviewed groups (`contract`) | no SQL change |

Building with the profile cache in place, `--verify` drafted the new seeds as parents:
`stg_plan_catalog` for `stg_stripe__prices` (on November: the three Agent-seat prices, high
`population_delta`) and `reviewed_parent_companies` for `stg_hubspot__companies` (510 of 524
companies, high). Neither is the population; each coverage gap belongs to its contract.

**Found by Dex's verify: a replaced assumption.** BR-9's declaration for `stg_reseller__fremen`
replaced its assumptions instead of adding one, so BR-1's `Population` assumption went missing and
the October build came back `built_unverified` with an introduced high `population_delta`
(`94`). The follow-up `p79e81bf2f2` restores it beside the new one; validated (`97`).

**On November** (`98`): validated; 85 tests pass, 3 warn: the Standing Violation (4) and the two
coverage contracts (12 uncatalogued items, 2 companies under unreviewed groups). The closed
October on November's data: NRR 120.0%, committed 106.6%, GRR 87.9%, 234 parent accounts. Fremen's November lines parse to the same gross and net as
October's (the overlay copies them); September holds one row per grain.

## Escalated: #13

| Decision | Oct 2026 effect, if accepted as the data now says |
|---|---|
| Is an Agent seat committed ARR? | none until November is in the calendar; $8,208 + €1,428 + £3,240 a year at list |
| Do acquisitions restate history? | NRR 117.0% → 119.9%, committed 104.0% → 106.6% (2 new logos folded into base parents) |
| Both, as the November build computes them | NRR 117.0% → 120.0% |
| May a closed month be restated? | NRR 117.0% → 117.1%, ARR +$3,517.28 |

## New baseline

After review: BR-9 built on November, then `explore map --full`, `explore relationships
--verify --use-project`, `maintain snapshot` and `maintain check` in a workspace pointed at the
November warehouse (`99`–`103`). The check reports only the three Standing Findings; the two
open decisions are part of the accepted state, as measured orphans (0.91%, 5.88%).

The repository's `.dex/snapshot.json` is the October baseline re-pinned on the reconciled
project (`104`–`108`): the committed sources and the published headline are October's.
