# The November drift story

**Dex Enterprise's Drift Check, run by hand with open-source Dex.** October 2026 is closed and
published: governed NRR 117.0%. Then November's exports land, with four changes nobody announced.
This is what `dex maintain` saw, what it proposed, what we fixed, what we escalated, how the
escalated decisions were made and applied, and what we accepted as the new normal. Phase 5 of the [master plan](https://github.com/exmergo/net-revenue-retention/issues/1),
issue [#6](https://github.com/exmergo/net-revenue-retention/issues/6).

Every number below comes from an envelope saved in [`.dex/review/`](../.dex/review/README.md)
(files `72`–`109`), and [`tests/test_drift.py`](../tests/test_drift.py) replays the whole story
on a fresh generator run in an isolated workspace.

## 1. The baseline: what "known good" means

A drift check compares the warehouse with a state someone vouched for. On the October build
(87 tests pass, 1 Standing Violation warns), we:

1. **Made value drift checkable.** `maintain check` re-measures structure (schema), row counts
   (volume), keys and joins (grain) and semantic definitions. A new price or a new corporate
   parent changes none of those by itself: it is a *value* in an existing column. So the
   baseline first declares two coverage contracts against reviewed seeds, as dbt
   `relationships` tests at `severity: warn` (BR-8, [011](requests/011-drift-baseline.md)):
   - every price sold is in the reviewed catalogue (`stg_stripe__subscription_items.price_id` →
     `stg_plan_catalog`);
   - every corporate group is one finance reviewed (`stg_hubspot__companies.parent_company_id` →
     the new seed `reviewed_parent_companies`, emitted by the generator).

   Dex verifies declared joins and stores each one's orphan fraction in the snapshot, so a
   contract that held at 0% and no longer does is a `join_orphans_increased` finding.
2. **Measured everything.** `dex explore map --full` (58 objects, every one with column detail) and
   `dex explore relationships --verify --use-project` (27 declared joins, 3 semantic joins, 23
   Dex inferred, each with its measured orphan fraction).
3. **Pinned it.** `dex maintain snapshot` → [`.dex/snapshot.json`](../.dex/snapshot.json),
   committed like a lockfile. Dex leaves out the values of the columns it flags as personal
   data; the columns the Phase 2 policy adds (owner names, reviewer mailboxes) are withheld too.
4. **Held it to itself.** `dex maintain check` against the fresh baseline reports three findings,
   each by design and each named with its reason in `choam_nrr.drift.STANDING`:
   `stg_reseller__spacing.gross_minor` and `margin_minor` are 100% NULL (Spacing reports net
   only), `raw.hubspot_deals."Is design partner"` is 96.6% NULL (only design-partner deals set
   it). Dex measures null fractions on every run rather than diffing them, so they always show;
   `choam-nrr check` sets them aside and lists them. `dex maintain verify`: the same five low
   and medium findings as Phase 4, nothing blocking.
5. **Measured the tests.** `dex transform test --mutate` on every dbt model with logic to
   mutate: of 264 planted defects, 54 are caught (20.5%), 35.5% of those that change a row. See
   [011](requests/011-drift-baseline.md#mutation-baseline).

## 2. November lands

`choam-nrr generate --drift 2026-11` appends November to a generated tree: each reseller's
statement and November's metering, projected from October, plus four planted changes
([`generator/drift.py`](../src/choam_nrr/generator/drift.py)). `choam-nrr drift` loads it over a
copy of the October warehouse, as a November load lands in production: raw tables replaced,
models as last built. The committed sources stay October's.

| # | Planted | What changed in the files |
|---|---|---|
| 1 | Schema | Fremen's statement renames `Endkunde` → `Kunde`, and writes `89.00` where it wrote `89,00` |
| 2 | Semantic and coverage | Stripe adds an "Agent seat" price in USD, EUR and GBP, sold to 12 live subscriptions (61 seats), absent from `plan_catalog.csv` |
| 3 | Spine | HubSpot re-parents two companies first paid in Nov and Dec 2025 (October ARR $52,374.52 and $14,950.37) under two parents that were already in the NRR base |
| 4 | Volume, closed month | The metering vendor re-delivers September in full (5,921 rows), plus 2,614 workspace-days its pipeline had dropped (582,596 credits), all ingested on 18 November |

## 3. `dex maintain check`

13 findings ([`.dex/review/88`](../.dex/review/88-november-maintain-check.json)), each held to a
cause by `choam_nrr.drift.classify`:

| Cause | Finding | Severity | What Dex measured |
|---|---|---|---|
| **1 schema** | `column_added` `raw.reseller_fremen.Kunde` | low | a new VARCHAR column |
| ↳ consequence | `key_lost_uniqueness` `int_reseller_lines.reseller_line_id` | high | 2,171 distinct over 2,240 rows: November's lines have no customer name, so their ids collide |
| ↳ consequence | `key_lost_uniqueness` `int_reseller_customer_map.end_customer_name` | high | 282 distinct over 283: a NULL name joined the map |
| **2 semantic** | `join_orphans_increased` `stg_stripe__subscription_items.price_id` → `stg_plan_catalog` | medium | 0% → 0.91% of items sell a price nobody catalogued |
| **3 spine** | `join_orphans_increased` `stg_hubspot__companies.parent_company_id` → `reviewed_parent_companies` | medium | 0% → 5.88% of child companies sit under an unreviewed group |
| **4 volume** | `row_count_changed` `raw.usage_daily` | low | 121,170 → 135,678 rows (+12.0%) |
| ↳ consequence | `row_count_changed` `stg_usage_daily` | low | the same +12.0%: the view counts September twice |
| recurring | `join_orphans_increased` `raw.usage_daily.workspace_id` and `stg_usage_daily.workspace_id` → `int_stripe_workspace_map` | medium | 15.28% → 15.69%: reseller-managed workspaces have no Stripe workspace by design, and their share of each month grows with the channel (October's rows: 19%) |
| recurring | `join_orphans_increased` `stg_stripe__subscription_items.subscription_id` → `int_dunning_carries` | high | 96.77% → 96.80%: a join Dex inferred from a shared column name and itself called "not evidence of a shared key" at the baseline; any new item moves it |
| standing | the three baseline findings | | unchanged |

Every planted drift is reported; nothing is reported without a cause. The `recurring` rows move
with any month that lands, so `choam-nrr check` and `choam-nrr drift` set them aside by rule
and list them, and the classification is reviewed with each drift check.

Volume crossed Dex's 10% reporting threshold only because the re-delivery doubled a month:
November alone adds 4.9% and would have passed as load chatter.

## 4. `dex maintain reconcile`

Plan `p2163081342` ([`.dex/review/89`](../.dex/review/89-november-maintain-reconcile.json)): **0 mechanical,
13 advisory**. Dex authors a mechanical edit only into a staging model it scaffolded itself;
ours were written through `transform plan` in Phase 3, so even the `Kunde` column comes back
advisory ("adjust the referencing models by hand or with `transform plan`"). Each advisory was
reviewed and sorted into one of two piles:

**Mechanical: fixed through `dex transform`** (BR-9, [012](requests/012-november-reconcile.md)).
No policy changes; October's numbers are unchanged, and `transform compare` says so.

- `stg_reseller__fremen` reads the customer from `Endkunde` or `Kunde`, and parses each amount
  by its decimal mark. Without it, every November line would parse 100× too large (`89.00` read
  as German is 8,900).
- `stg_usage_daily` keeps one row per workspace × day × credit type: when a row is delivered
  again, the latest delivery replaces it. That is the rule Spacing's restatements already
  follow (`precedent` tier), and the declared grain demands one.
- `stg_stripe__prices` and `stg_hubspot__companies` record that they hold every price and every
  company. Build verification drafted the new seeds as their parents and reported a high
  `population_delta` (the three Agent-seat prices; the 510 companies that are not groups); a
  coverage gap is the contract's to report, not a row to drop.
- Dex's verify also caught a mistake of ours: BR-9's declaration for `stg_reseller__fremen`
  replaced its assumptions instead of adding one, dropping BR-1's `Population` assumption. A
  follow-up plan restored it.

**Business decisions: escalated** as issue [#13](https://github.com/exmergo/net-revenue-retention/issues/13),
because a locked definition does not settle them:

| Decision | Why it is not mechanical | What it moves (Oct 2026, closed) |
|---|---|---|
| Agent seat: committed ARR, usage, or something else? | no locked row prices a seat that is not a platform seat; the catalogue has no component for it | nothing yet (from November on: $8,208 + €1,428 + £3,240 a year at list, 61 seats) |
| Acquisitions: restate history, or count from the acquisition? | the locked spine follows HubSpot's current parent, which restates every month; standard investor practice excludes M&A from NRR expansion | NRR 117.0% → **119.9%** (+2.9 pts), committed 104.0% → 106.6% |
| A closed month re-delivered: restate or freeze? | the precedent replaces a restated period; whether a published month may move at all is a reporting policy | NRR 117.0% → 117.1% (+0.1 pt), ARR +$3,517 |

Until #13 was decided ([section 6](#6-decided)), both coverage contracts warned in every
build: 12 uncatalogued items and 2 companies under unreviewed groups.

## 5. The new baseline

Accepted only after that review: BR-9 applied and built on the November warehouse (validated;
only the Standing Violation and the two coverage warnings warn; the closed October now reads
NRR 120.0%, both restatements together), then re-measured and re-pinned
in a workspace pointed at it (`.dex/review/98`–`103`). Its `maintain check` reports only the
three Standing Findings: the open decisions were part of the accepted state, as measured
orphans (0.91% and 5.88%), and a December check would have reported them only if they grew.
Section 6 replaces this baseline with one that has no orphans (`.dex/review/139`–`143`).

The repository's own `.dex/snapshot.json` stays the **October** baseline. It was re-pinned
after BR-9 so it fingerprints the reconciled project (`104`–`108`), and again after BR-10
(`131`–`135`), because the committed sources and the published headline are October's. The November baseline lives in the evidence. Against the
committed one, `choam-nrr drift` now reports the four planted findings and no consequence (`109`).

## 6. Decided

An escalation is only useful if someone decides. The three decisions were made on the
[master plan](https://github.com/exmergo/net-revenue-retention/issues/1) and written as one
Build Request, [#19](https://github.com/exmergo/net-revenue-retention/issues/19), in Dex
Enterprise's format. BR-10 applied them through `dex transform`
([014](requests/014-november-decisions.md)):

| Finding | Decided | What changed |
|---|---|---|
| Agent seat | Committed ARR, counted as a seat | No model: committed ARR already counts every recurring price. Finance catalogues the three prices |
| Acquisitions | Effective-dated: in the NRR of month M a company counts under the parent it had at M−12 | A reviewed seed, `reviewed_acquisitions`; the spine stops at an acquired company, which rolls into its acquirer 12 months after the acquisition |
| Re-delivered September | Frozen: a month closes at the end of day 7 of the next one | `stg_usage_daily` books each late delivery's change in the month it arrives |

Every rewrite was held to October before it landed: identical row for row, the headline still
117.0%. Then the decided project replays November in two steps:
`uv run --frozen choam-nrr drift --resolve`.

| | As November lands | After finance's review |
|---|---|---|
| What finance reviewed | nothing yet | the three Agent-seat prices (catalogued as seats), the two re-parents (acquisitions dated 1 November 2026) |
| Coverage contracts | warn: 12 items, 2 companies | pass |
| October 2026 NRR | 119.9% | **117.0%** |
| Committed NRR | 106.6% | 104.0% |
| Parent accounts | 234 | 236 |
| June 2024 to September 2026 | unchanged | unchanged, to the cent |

As landed, the rules already hold where nothing needs a review. September's re-delivery is
booked in November: 2,614 workspace-days the pipeline had dropped, 582,596 credits, counted when
they arrived. As a restatement they would have added $3,008.76 to October's ARR. The two
re-parents still restate history, because nobody has reviewed them: an unreviewed hierarchy keeps
the locked spine rule, and the contract keeps warning. Once finance records them as acquisitions
dated 1 November, each acquired company is its own parent account until November 2027. October
reads 117.0% again, and M&A never shows as expansion.

One month did move, by design. October was still open when November landed: it closed at the
end of 7 November. It took its own 12 late rows, delivered by 5 November, which added $508.52 of
usage ARR (117.00% → 117.01%). That is what a close window is for. Its base, committed ARR, GRR
and parent counts did not move.

The rollup itself (an acquisition older than a year) is reached by no month of the calendar, so
the test suite dates the same acquisitions 1 June 2025. October then reads exactly like the
restatement (119.9%, 234 parents), and the bridge and movement tie-outs still hold.

The accepted November baseline now carries no orphan at all: `maintain check` reports only the
Standing Findings. The committed October baseline was re-pinned on the decided project.

## What this shows

- **A drift check is only as good as its baseline's declarations.** Schema and volume drift
  are free; a new price and a re-parented company are invisible until a contract names the
  reviewed set they must belong to. Two `relationships` tests at `warn` turned both into
  measured findings.
- **Detection is cheap, triage is the work.** Of 13 findings, 4 were the drifts, 3 their
  downstream symptoms, 3 recurring by design and 3 standing. Holding each to a named cause in
  code (`choam_nrr.drift`) is what lets the next month's check be read in minutes.
- **The dangerous drift was the quiet one.** The two changes that move the published October
  number, the re-parenting (+2.9 pts) and the backfill (+0.1 pt), pass every dbt test. Only the
  baseline's contracts and volume caught them, and neither is a fix: both are decisions.
- **A decision is a rule plus a review.** The rules (freeze at close, effective-dated
  acquisitions) went into the models once, through Dex, and were held to October row for row.
  What finance reviewed each month (a price, an acquisition date) lives in seeds. The same
  November moved the headline 2.9 points before the review and not at all after it.
