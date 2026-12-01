"""The ad-hoc SQL behind the recipes, for what MetricFlow cannot express.

Every statement here runs through ``dex explore query`` (Dex's read-only, firewalled query path)
against the governed models, never against ``raw``. Each one says why it is not a governed metric;
docs/requests/009-cli-recipes.md and 010-recipe-metrics.md carry the same list.
"""

from __future__ import annotations


def literal(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def month_end(label: str) -> str:
    """'2026-10' -> a DuckDB expression for its month-end date."""
    return f"(date {literal(label + '-01')} + interval 1 month - interval 1 day)::date"


# ---- bridge --------------------------------------------------------------------------------
# Why ad hoc: the nine bridge views are nine counterfactual definitions of ARR; the semantic layer
# publishes the governed one and the naive one (`nrr`, `nrr_naive`), and fct_nrr_bridge
# materializes all nine for exactly this read.
BRIDGE = """
select bridge_step, bridge_view, step_label, eligible_keys, base_arr, current_arr, nrr, delta_pts
from main.fct_nrr_bridge
where month_end = {month_end}
order by bridge_step
"""

# ---- accounts ------------------------------------------------------------------------------
# Why ad hoc: a leaderboard is one row per parent account, not an aggregate.
ACCOUNT_ROWS = """
select n.parent_account_id, d.parent_account_name, n.base_arr, n.current_arr, n.capped_arr,
       n.account_nrr, n.account_class, n.delta_arr, n.contribution_pts
from main.fct_nrr_account_month as n
join main.dim_parent_account as d using (parent_account_id)
where n.month_end = {month_end} and n.is_eligible
"""

UNDER_12_MONTHS = """
select n.parent_account_id, strftime(d.first_paid_month, '%Y-%m') as first_paid_month,
       n.first_paid_arr, n.current_arr_at_first_paid_rates, n.since_first_paid_ratio
from main.fct_nrr_account_month as n
join main.dim_parent_account as d using (parent_account_id)
where n.month_end = {month_end} and n.is_under_12_months
"""

# ---- account <name> ------------------------------------------------------------------------
FIND_PARENT = """
select parent_account_id, parent_account_name, motion, channel, reseller, segment, country,
       strftime(first_paid_month, '%Y-%m') as first_paid_month,
       strftime(last_paid_month, '%Y-%m') as last_paid_month, is_unmapped_placeholder
from main.dim_parent_account
where first_paid_month is not null
  and (parent_account_id = {needle} or lower(parent_account_name) like {pattern})
order by parent_account_name
"""

ACCOUNT_STRIPE_CUSTOMERS = """
select stripe_customer_id, currency, resolved_by, hubspot_company_id
from main.int_stripe_customer_spine
where parent_account_id = {parent}
order by stripe_customer_id
"""

# Counted, not listed: Dex's firewall flags end_customer_name as possible PII (some names look
# like a person's), and the recipes do not override that.
ACCOUNT_RESELLER_NAMES = """
select reseller, resolved_by, count(*) as names
from main.int_reseller_customer_map
where parent_account_id = {parent}
group by all
order by all
"""

# Revenue lines of the month by source: how many, and committed / monthly usage in USD at the
# month's own rates (a composition, rounded per source; the governed balance is `arr_reported`).
ACCOUNT_SOURCES = """
select lines.revenue_source, lines.component, count(*) as lines,
       round(sum(lines.committed_arr_micro * fx.usd_per_unit * 0.0001), 2) as committed_arr_usd,
       round(sum(lines.usage_amount_minor * fx.usd_per_unit * 0.01), 2) as usage_month_usd
from main.int_revenue_lines as lines
join main.stg_fx_daily as fx
    on fx.date_day = lines.month_end and fx.currency = lines.currency
where lines.parent_account_id = {parent} and lines.month_end = {month_end}
group by all
order by all
"""

# ---- resellers -----------------------------------------------------------------------------
# Why ad hoc: statement gross and margin are not ARR; no semantic model reads reseller lines.
RESELLER_MARGIN = """
select reseller, any_value(currency) as currency, count(*) as statement_lines,
       sum(net_minor) as net_minor, sum(gross_minor) as gross_minor,
       sum(gross_minor - net_minor) as margin_minor
from main.int_reseller_lines
where period_month > {month_end} - interval 12 month and period_month <= {month_end}
group by reseller
order by reseller
"""

# Why ad hoc: a parent's channel at its first paid month is not an attribute of the semantic
# layer (dim_parent_account carries the channel now and the reseller of the earliest line).
CHANNEL_MOVES = """
with reseller_committed as (
    select parent_account_id, month_end
    from main.int_revenue_lines
    where revenue_source = 'reseller' and committed_arr_micro <> 0
    group by all
),

started as (
    select
        parents.parent_account_id,
        parents.parent_account_name,
        parents.reseller,
        parents.channel as to_channel,
        case when reseller_committed.parent_account_id is null then 'direct' else 'reseller' end
            as from_channel
    from main.dim_parent_account as parents
    left join reseller_committed
        on reseller_committed.parent_account_id = parents.parent_account_id
        and reseller_committed.month_end = parents.first_paid_month
    where parents.first_paid_month is not null
)

select * from started where from_channel <> to_channel order by parent_account_id
"""

# ---- status --------------------------------------------------------------------------------
# Latest observation per source on or before the calendar's last day, and how many rows are
# dated after it (a future-dated row is reported, never read as freshness).
FRESHNESS = """
with calendar as (
    select max(month_end) as last_day from main.int_month_ends
),

observed as (
    select 'stripe_invoices' as source, created_at::date as observed_on
    from main.stg_stripe__invoices
    union all
    select 'usage_metering', event_date from main.stg_usage_daily
    union all
    select 'reseller_' || reseller, period_month from main.int_reseller_lines
    union all
    select 'fx_rates', published_on from main.stg_fx_daily
    union all
    select 'hubspot_companies', created_at::date from main.stg_hubspot__companies
)

select
    observed.source,
    strftime(max(observed.observed_on) filter (where observed.observed_on <= calendar.last_day),
        '%Y-%m-%d') as latest,
    count(*) filter (where observed.observed_on > calendar.last_day) as rows_after_calendar
from observed
cross join calendar
group by observed.source
order by observed.source
"""

UNMAPPED_NAMES = """
select reseller, count(*) as names
from main.int_reseller_customer_map
where parent_account_id like 'UNMAPPED-%'
group by reseller
order by reseller
"""

# ---- scenarios (sensitivity, motions) ------------------------------------------------------
# Why ad hoc: each scenario re-runs the ARR policy with one rule changed. The governed models
# implement the locked policy only; a scenario is a what-if, not a metric (docs/requests/010).
# The `governed` variant re-derives the governed NRR from the same lines and must equal `nrr`:
# every recipe that uses this engine checks that before reporting a scenario.
#
# Variants: governed, usage_current_x12, reported_currency, dunning_0d, dunning_60d (the gaps of
# int_dunning_carries with a 60-day window), dp_list_price. Returned per variant x evaluation
# month x motion; the recipe sums motions.
VARIANTS = (
    "governed",
    "usage_current_x12",
    "reported_currency",
    "dunning_0d",
    "dunning_60d",
    "dp_list_price",
)
SCENARIOS = """
with months as (
    select month_index, month_end, month_end_at from main.int_month_ends
),

lines as (
    select parent_account_id, currency, month_index, revenue_source,
           committed_arr_micro, usage_amount_minor
    from main.int_revenue_lines
),

subscriptions as (
    select subs.*, spine.parent_account_id
    from main.stg_stripe__subscriptions as subs
    join main.int_stripe_customer_spine as spine using (stripe_customer_id)
),

items as (
    select items.*, prices.unit_amount, prices.billing_interval
    from main.stg_stripe__subscription_items as items
    join main.stg_stripe__prices as prices using (price_id)
),

-- dunning_60d: the gaps of int_dunning_carries with a 60-day window, the only change
gaps as (
    select
        ended.subscription_id,
        ended.ended_at as gap_start_at,
        min(next_sub.created_at) as gap_end_at,
        any_value(ended.ended_at - interval 1 second) as valued_at
    from subscriptions as ended
    join subscriptions as next_sub
        on next_sub.stripe_customer_id = ended.stripe_customer_id
        and next_sub.subscription_id <> ended.subscription_id
        and next_sub.created_at > ended.ended_at
        and next_sub.created_at <= ended.ended_at + interval 60 day
    where ended.ended_at is not null
    group by all
),

carries as (
    select
        subs.parent_account_id,
        subs.currency,
        gaps.gap_start_at,
        gaps.gap_end_at,
        coalesce(sum(
            case
                when subs.trial_end_at > gaps.valued_at then 0
                else items.unit_amount * items.quantity
                    * case when items.billing_interval = 'month' then 12 else 1 end
                    * (100 - case
                        when subs.coupon_id is not null
                            and subs.discount_start_at <= gaps.valued_at
                            and (subs.discount_end_at is null
                                or subs.discount_end_at > gaps.valued_at)
                            then coupons.percent_off
                        else 0
                    end)
            end
        ), 0) as carried_arr_micro
    from gaps
    join subscriptions as subs on subs.subscription_id = gaps.subscription_id
    left join items
        on items.subscription_id = gaps.subscription_id
        and items.created_at <= gaps.valued_at
        and (items.ended_at is null or items.ended_at > gaps.valued_at)
    left join main.stg_stripe__coupons as coupons on coupons.coupon_id = subs.coupon_id
    where subs.created_at <= gaps.valued_at
    group by all
),

carry_lines as (
    select carries.parent_account_id, carries.currency, months.month_index,
           carries.carried_arr_micro as committed_arr_micro
    from carries
    join months
        on months.month_end_at >= carries.gap_start_at
        and months.month_end_at < carries.gap_end_at
    where carries.carried_arr_micro <> 0
),

-- design partners' free months (the 100% DP100-* coupons) at list price: the committed ARR the
-- coupon removes, added back at each month-end inside the discount window
dp_list_lines as (
    select subs.parent_account_id, subs.currency, months.month_index,
           sum(items.unit_amount * items.quantity
               * case when items.billing_interval = 'month' then 12 else 1 end * 100)
               as committed_arr_micro
    from subscriptions as subs
    join items on items.subscription_id = subs.subscription_id
    join months
        on subs.created_at <= months.month_end_at
        and (subs.ended_at is null or subs.ended_at > months.month_end_at)
        and items.created_at <= months.month_end_at
        and (items.ended_at is null or items.ended_at > months.month_end_at)
        and subs.discount_start_at <= months.month_end_at
        and (subs.discount_end_at is null or subs.discount_end_at > months.month_end_at)
    where subs.coupon_id like 'DP100-%'
        and not coalesce(subs.trial_end_at > months.month_end_at, false)
    group by all
),

atoms as (
    select v.variant, lines.parent_account_id, lines.currency, lines.month_index,
           lines.committed_arr_micro, lines.usage_amount_minor
    from lines
    cross join (values {variant_rows}) as v (variant)
    where not (v.variant in ('dunning_0d', 'dunning_60d') and lines.revenue_source = 'dunning_carry')
    union all
    select 'dunning_60d', parent_account_id, currency, month_index, committed_arr_micro, 0
    from carry_lines
    union all
    select 'dp_list_price', parent_account_id, currency, month_index, committed_arr_micro, 0
    from dp_list_lines
),

monthly as (
    select variant, parent_account_id, currency, month_index,
           sum(committed_arr_micro) as committed_arr_micro,
           sum(usage_amount_minor) as usage_amount_minor
    from atoms
    where variant in ({variants})
    group by all
),

targets as (
    select month_index as target_index from months where month_index in ({targets})
),

arr_local as (
    select
        monthly.variant,
        monthly.parent_account_id,
        monthly.currency,
        targets.target_index as month_index,
        sum(case when monthly.month_index = targets.target_index
            then monthly.committed_arr_micro else 0 end) as committed_arr_micro,
        case when monthly.variant = 'usage_current_x12'
            then 12 * sum(case when monthly.month_index = targets.target_index
                then monthly.usage_amount_minor else 0 end)
            else 4 * sum(monthly.usage_amount_minor)
        end as usage_arr_minor
    from monthly
    join targets
        on monthly.month_index between targets.target_index - 2 and targets.target_index
    group by 1, 2, 3, 4
),

evaluations as (
    select month_index as eval_index from months where month_index in ({evaluations})
),

base as (
    select arr_local.variant, arr_local.parent_account_id, evaluations.eval_index,
           round(sum(arr_local.committed_arr_micro * fx.usd_per_unit * 0.0001), 2)
               + round(sum(arr_local.usage_arr_minor * fx.usd_per_unit * 0.01), 2) as arr
    from arr_local
    join evaluations on arr_local.month_index = evaluations.eval_index - 12
    join months as base_month on base_month.month_index = evaluations.eval_index - 12
    join main.stg_fx_daily as fx
        on fx.date_day = base_month.month_end and fx.currency = arr_local.currency
    group by all
),

current_arr as (
    select arr_local.variant, arr_local.parent_account_id, evaluations.eval_index,
           round(sum(arr_local.committed_arr_micro * fx.usd_per_unit * 0.0001), 2)
               + round(sum(arr_local.usage_arr_minor * fx.usd_per_unit * 0.01), 2) as arr
    from arr_local
    join evaluations on arr_local.month_index = evaluations.eval_index
    join months as rate_month
        on rate_month.month_index = case when arr_local.variant = 'reported_currency'
            then evaluations.eval_index else evaluations.eval_index - 12 end
    join main.stg_fx_daily as fx
        on fx.date_day = rate_month.month_end and fx.currency = arr_local.currency
    group by all
)

select
    base.variant,
    strftime(months.month_end, '%Y-%m') as month,
    parents.motion,
    count(*) as eligible_parents,
    count(*) filter (where coalesce(current_arr.arr, 0) > 0) as retained_parents,
    sum(base.arr) as base_arr,
    sum(coalesce(current_arr.arr, 0)) as current_arr,
    sum(least(coalesce(current_arr.arr, 0), base.arr)) as capped_arr
from base
join months on months.month_index = base.eval_index
join main.dim_parent_account as parents on parents.parent_account_id = base.parent_account_id
left join current_arr
    on current_arr.variant = base.variant
    and current_arr.parent_account_id = base.parent_account_id
    and current_arr.eval_index = base.eval_index
where base.arr > 0
group by all
order by all
"""


def scenarios(variants: list[str], evaluation_indexes: list[int]) -> str:
    unknown = set(variants) - set(VARIANTS)
    if unknown:
        raise ValueError(f"unknown scenario variants: {sorted(unknown)}")
    targets = sorted({i for e in evaluation_indexes for i in (e, e - 12)})
    return SCENARIOS.format(
        variants=", ".join(literal(v) for v in variants),
        variant_rows=", ".join(f"({literal(v)})" for v in variants),
        targets=", ".join(str(i) for i in targets),
        evaluations=", ".join(str(i) for i in evaluation_indexes),
    )
