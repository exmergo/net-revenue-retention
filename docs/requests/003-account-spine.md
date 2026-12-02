# 003 · Account spine: one parent account

| | |
|---|---|
| Request Kind | `model` |
| Issue | #4, Build Request 2 |
| PR | #11 |
| Depends on | 002 |
| Plan | `p443e8b622b` |
| Evidence | `.dex/review/` 30–32 |
| Built with | open-source Dex (`exmergo-dex-core` 1.19.2) in an agent session; no Dex Enterprise run is implied |

## Request

Resolve every Stripe customer, HubSpot company and reseller end customer to one parent account,
in the spine order locked in #1, recording which rule resolved each one; `dim_parent_account` at
grain `parent_account_id`.

## What was built

| Model | Grain | Rule |
|---|---|---|
| `int_hubspot_canonical_company` | `hubspot_company_id` | `hubspot_company` overrides fold duplicates (chains followed); parent = top of the canonical `Parent Company ID` chain (recursive CTE) |
| `int_stripe_customer_spine` | `stripe_customer_id` (non-test only) | 1 `metadata`: first of `hubspot_id`, `hs_company`, `crm_id` whose digits are a Record ID; 2 `email_domain`: equals exactly one normalized HubSpot domain; 3 `override` |
| `int_stripe_workspace_map` | `workspace_id` | workspaces of spine customers |
| `int_reseller_customer_map` | reseller × end-customer name | `name` (companies other than partners of exactly one parent), `override`, else `placeholder` `UNMAPPED-<RESELLER>` |
| `dim_parent_account` | `parent_account_id` | every parent either spine reaches (388), with name, segment, country, design-partner and first-subscription-trial flags |

Revenue attributes (first paid month, motion, channel, reseller) need ARR, so BR-4 adds them to
`dim_parent_account` without changing its rows.

## Result

Measured on the build: 277 customers by metadata, 61 by domain, 30 by override, 0 unresolved
(the Scope Report's numbers); 259 reseller names by name, 19 by override, 4 placeholders. The spine
places every Stripe customer exactly where `truth.json` does. Build `--verify`: validated, no
findings, 39 tests pass.
