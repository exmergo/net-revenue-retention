# 004 · Data quality on the spine

| | |
|---|---|
| Request Kind | `data_quality` |
| Issue | #4, Build Request 3 |
| PR | #11 |
| Depends on | 003 |
| Plan | `pe8093ed11b` |
| Evidence | `.dex/review/` 33–35 |
| Built with | open-source Dex (`exmergo-dex-core` 1.19.2) in an agent session; no Dex Enterprise run is implied |

## Request

Every non-test Stripe customer maps to exactly one parent; no test or internal account in a
governed model; every parent with revenue has a source; Stripe-internal keys and the workspace map
are unique and resolve; unmapped reseller names surface as a **Standing Violation with a count**.

## What was built

| Check | How |
|---|---|
| one parent per customer | `int_stripe_customer_spine` grain (`unique`, `not_null`) and `assert_every_non_test_customer_maps_to_one_parent` |
| no test accounts | `assert_no_test_accounts_in_governed_models` (spine and workspace map; BR-6 adds `int_revenue_lines`) |
| every parent has a source | `assert_every_parent_has_a_source` (a Stripe customer or a reseller name); BR-4 and BR-5 add `relationships` from every fact to `dim_parent_account` |
| keys resolve | declared `references` on 16 foreign keys, rendered by Dex as `relationships` tests: subscriptions, items, invoices, invoice lines and credit notes to their Stripe parents; spine, workspace map and reseller map to their companies, customers and parents |
| Standing Violation | `assert_unmapped_reseller_names`: `warn_if: >0`, `error_if: >4` |

## Decisions

- **Standing Violation threshold** (decided while planning #4, recorded on #1): the measured
  baseline of 4 unmapped names warns with its count on every build, and a fifth fails it. Mapping a
  name in `seeds/account_overrides.csv` clears it.
- Dex drafted credit notes as the "parent" of invoices and subscription items as the parent of
  subscriptions; the plan records each staging model's real population at contract tier instead.

## Result

Build `--verify`: validated; 58 tests pass and 1 warns: `assert_unmapped_reseller_names`, "Got 4
results, configured to warn if >0".
