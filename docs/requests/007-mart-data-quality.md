# 007 · Data quality on the marts

| | |
|---|---|
| Request Kind | `data_quality` |
| Issue | #4, Build Request 6 |
| PR | #11 |
| Depends on | 006 |
| Plan | `p15ca517722` |
| Evidence | `.dex/review/` 44–46 |
| Built with | open-source Dex (`exmergo-dex-core` 1.19.2) in an agent session; no Dex Enterprise run is implied |

## Request

ARR ≥ 0; capped ≤ base; GRR ≤ NRR; the bridge steps sum from naive to governed; and, from the
Scope Report, `fct_arr_monthly` equals `truth.json` to the cent.

## What was built

| Check | Singular test |
|---|---|
| ARR ≥ 0 | `assert_arr_non_negative`: every balance, base, current, capped and movement amount of the four facts |
| capped ≤ base | `assert_capped_le_base` (and ≤ current) |
| GRR ≤ NRR | `assert_grr_le_nrr`, every month |
| bridge sums | `assert_bridge_sums_naive_to_governed`: naive NRR + Σ points ÷ 100 = governed NRR, the governed step equals the headline of `fct_nrr_account_month`, the naive step equals `fct_arr_naive_monthly` |
| movements tie | `assert_movements_tie_to_nrr`: base + expansion − contraction − churn = retained ARR |
| no test accounts | `assert_no_test_accounts_in_governed_models` now covers `int_revenue_lines` too |

The same plan corrects three ratio columns (`account_nrr`, `since_first_paid_ratio`, the bridge's
`nrr`) that BR-4/BR-5 had declared as `fraction` (0 to 1): `--verify` caught values up to 9.13, and
they are now declared as a plain `ratio`.

## Decisions

- **The truth check lives in pytest, not in dbt** (decided while planning #4):
  `tests/test_models.py` compares every parent and month of `fct_arr_monthly` (and the rest of
  truth) to the cent. The dbt project stays truth-free, so the November data of Phase 5 fails
  `dbt build` only for real defects.

## Result

Build `--verify`: validated; 81 tests pass, 1 standing warning (the 4 unmapped names).
