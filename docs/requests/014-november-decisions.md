# 014 · November 2026: the escalated decisions, decided and applied

| | |
|---|---|
| Request Kind | `model` (BR-10, `fct_nrr_account_month`: three locked policies through staging, spine and marts) |
| Issue | #19 (the Build Request); closes #13 (escalated by #6); decisions locked on #1 |
| PR | #20 |
| Depends on | 012 |
| Plans | freeze `p8eb386fab7`; acquisitions seed `p423e10ac4b`, models `p5e441c872f`; data tests `p3b24d68ce2`. Superseded drafts, not applied: `p49851f8b5b`, `p3426ce934b`, `pff2dcc16b9` (freeze), `p8f60cb3b82`, `pf5ad9a32e5`, `p2b7cc89eac` (acquisitions) |
| Evidence | `.dex/review/` 113–143 |
| Built with | open-source Dex (`exmergo-dex-core` 1.19.2) in an agent session; no Dex Enterprise run is implied |

The narrative is section 6 of [docs/drift-story.md](../drift-story.md). This doc is the record.

## The decisions (#1, comment of 3 December 2026)

| Finding (#13) | Decided | Where it lives |
|---|---|---|
| Agent seat: a price nobody catalogued | **Committed ARR**, counted as a seat (monthly × 12, net of discounts) | Committed ARR already counts every recurring price on a live subscription, so no model changes. Finance's review catalogues the three prices as `seat` rows of `seeds/plan_catalog.csv` |
| Two companies re-parented under base parents | **Effective-dated**: in the NRR of month M each company counts under the parent it had at M−12, so an acquisition reaches the acquirer's NRR only once it is 12 months old. M&A is never expansion | a new reviewed seed, `seeds/reviewed_acquisitions.csv`; the spine stops climbing at an acquired company; `int_parent_acquisitions` rolls it into the acquirer 12 months after the month of the acquisition |
| September re-delivered in November | **Freeze at close**: usage month M closes at the end of day 7 of M+1. Credits that arrive later are booked in the month they arrive; an identical re-delivery changes nothing | `stg_usage_daily` books each delivery's change by the close; `int_usage_rated_monthly` rates by booked month |

An unreviewed re-parent keeps the locked spine rule (HubSpot's current parent) and stays a
coverage-contract warning until finance reviews it. Reseller restatements keep their precedent
rule (a restated period replaces the earlier statement).

## BR-10: what changed

| Plan | Models | October |
|---|---|---|
| `p8eb386fab7` | `stg_usage_daily` (grain + `booked_month`), `int_usage_rated_monthly` (rated by booked month), `assert_usage_daily_grain_unique` | `transform compare`: `int_usage_rated_monthly` equivalent, 2,836 rows (`114`, compared on the draft `pff2dcc16b9`, whose SQL for that model is identical); `stg_usage_daily` 0 rows added or removed, the new column reported as `schema_changed` (`115`), which no expectation clause can allow. Profiled first: no October row arrives after its close, none is delivered twice |
| `p423e10ac4b` | `seeds/_seeds.yml`: `reviewed_acquisitions` (empty) | a prerequisite of its own, so that the next plan could be compared |
| `p5e441c872f` | `int_hubspot_canonical_company`, new `int_parent_acquisitions`, `fct_arr_monthly`, `fct_nrr_account_month`, `int_bridge_arr_monthly`, `fct_nrr_bridge` | see below |
| `p3b24d68ce2` | `assert_usage_daily_booked_by_close`, `assert_usage_daily_keeps_every_delivered_day` | the survivors of `transform test --mutate stg_usage_daily` |

**Compare refused, row diff instead.** `transform compare` refused all five models of
`p5e441c872f` (`firewall_refused`, `122`): the spine's recursive CTE `fold_walk` reads as an
unprofiled relation. The check that stood in for it (`125`, not a Dex envelope) read eight
models from a copy of the October warehouse taken before the apply and from the build after it.
The models were `int_hubspot_canonical_company`, `int_stripe_customer_spine`, `fct_arr_monthly`,
`fct_nrr_account_month`, `fct_arr_movements`, `int_bridge_arr_monthly`, `fct_nrr_bridge` and
`dim_parent_account`. Every one is identical row for row.

**Reviewed in the plan.** Dex flagged `SUM(arr_reported)` in the new base of
`fct_nrr_account_month` as summing a semi-additive balance. It adds different parent accounts at
one month-end, never one parent across months. That is recorded as an assumption, and the
contradiction stays visible on the plan (`121`). The plan ran with `--no-parse`: declaring
`fct_nrr_bridge` would otherwise have added a semantic model for it to `models/semantic.yml`,
which this request does not ask for. Every build parsed the project.

**Builds** (`117`, `120`, `124`, `129`): validated on October. The five verification findings
are those of Phase 4, and none was introduced. 91 tests pass, and the Standing Violation warns
(4).

**Mutation** (`126`, `130`): before the two tests, no test caught any of the seven mutants of
`stg_usage_daily`. After them, the two distinguishable survivors are caught (a removed close
branch, an inverted filter). The four left are equivalent on October's data, which has no
re-delivery and no row on the boundary. Only a fixture reaches them, and the November replay in
`tests/test_drift.py` is that fixture.

## October, re-pinned

The committed `.dex/snapshot.json` is re-pinned on the changed project (`131`–`135`). Its
`maintain check` reports five Standing Findings: the three of 011, and the two empty
acquisition relations (`no_rows` on `reviewed_acquisitions` and `int_parent_acquisitions`),
named in `choam_nrr.drift.STANDING` until the first acquisition is reviewed. `choam-nrr check`
passes. The headline is unchanged: NRR 117.0%, ARR $3,124,803.69.

## November, decided

`uv run --frozen choam-nrr drift --resolve` (`136`) lands November, holds `maintain check` to
the baseline, then builds the month twice:

| | As landed (`137`) | After the review (`138`) |
|---|---|---|
| Coverage contracts | warn: 12 uncatalogued items, 2 companies under unreviewed groups | pass |
| Oct 2026 NRR | 119.9% (the two re-parents restate history) | **117.0%** |
| Oct 2026 committed NRR | 106.6% | 104.0% |
| Parent accounts | 234 | 236 |

The review, written by `choam_nrr.generator.drift.apply_reviews`, adds:
- three `seat` rows to `plan_catalog.csv`;
- the two acquirers to `reviewed_parent_companies.csv`;
- two rows to `reviewed_acquisitions.csv`, acquired 1 November 2026 and reviewed by finance on
  3 December 2026.

**Every closed month holds, to the cent.** June 2024 to September 2026 read exactly as the
October baseline: ARR, reported ARR, NRR base and retained ARR. September's re-delivery is booked
in November: 2,614 workspace-days and 582,596 credits, which would have added $3,008.76 to
October's ARR as a restatement. October itself was still open when November landed, because it
closes at the end of 7 November. It takes its own 12 late rows, delivered by 5 November: +$508.52
of usage ARR, 117.00% → 117.01%. Its base, committed ARR, GRR and parent counts are unchanged.

**The accepted November baseline** (`139`–`143`): `maintain check` reports only the three
Standing Findings of 011. The acquisition relations have rows now, and no declared join carries
an orphan.

## The rollup, tested where the calendar cannot reach

No month up to October 2026 is 12 months after a reviewed acquisition, so the rollup never runs
on the committed data. `tests/test_drift.py::test_acquisitions_older_than_a_year_count_like_a_restatement`
dates the same two acquisitions 1 June 2025 instead. October 2026's headline then equals the
landed, restated one exactly (119.9%, 234 parents), and every data test passes. That includes
the naive-to-governed bridge sum and the movements tie-out, both of which read the rolled-up
base.
