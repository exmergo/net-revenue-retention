-- One row per parent account the spine reaches: the top HubSpot company of every non-test Stripe
-- customer and every reseller end customer, plus one placeholder parent per reseller for its
-- unmapped names. Revenue attributes (first paid month, motion, channel, reseller) are NULL for
-- parents that never had ARR > 0.
with stripe_parents as (
    select parent_account_id, count(*) as stripe_customers
    from {{ ref('int_stripe_customer_spine') }}
    group by parent_account_id
),

reseller_parents as (
    select parent_account_id, count(*) as reseller_end_customer_names,
           any_value(reseller_name) as reseller_name
    from {{ ref('int_reseller_customer_map') }}
    group by parent_account_id
),

parents as (
    select parent_account_id from stripe_parents
    union
    select parent_account_id from reseller_parents
),

companies as (
    select * from {{ ref('int_hubspot_canonical_company') }}
),

design_partner_parents as (
    -- an agreement row matches a parent when its normalized name matches companies (lifecycle
    -- other than partner) of exactly one parent
    select distinct by_name.parent_account_id
    from {{ ref('stg_design_partners') }} as agreements
    join (
        select company_name_normalized, any_value(parent_account_id) as parent_account_id
        from companies
        where lifecycle_stage <> 'partner'
        group by company_name_normalized
        having count(distinct parent_account_id) = 1
    ) as by_name using (company_name_normalized)
),

first_subscription as (
    -- the parent's earliest Stripe subscription, by creation then id
    select
        spine.parent_account_id,
        arg_min(subs.had_trial, (subs.created_at, subs.subscription_id)) as had_trial
    from {{ ref('stg_stripe__subscriptions') }} as subs
    join {{ ref('int_stripe_customer_spine') }} as spine using (stripe_customer_id)
    group by spine.parent_account_id
),

paid_months as (
    select
        parent_account_id,
        min(month_end) filter (where arr_reported > 0) as first_paid_month,
        max(month_end) filter (where arr_reported > 0) as last_paid_month
    from {{ ref('fct_arr_monthly') }}
    group by parent_account_id
),

reseller_committed as (
    select distinct parent_account_id, month_end
    from {{ ref('int_revenue_lines') }}
    where revenue_source = 'reseller' and component = 'committed' and committed_arr_micro <> 0
),

first_reseller as (
    -- the reseller of the parent's earliest statement line (same period: alphabetical)
    select parent_account_id, arg_min(reseller, (month_end, reseller)) as reseller
    from {{ ref('int_revenue_lines') }}
    where revenue_source = 'reseller'
    group by parent_account_id
),

attributes as (
    select
        parents.parent_account_id,
        paid_months.first_paid_month,
        paid_months.last_paid_month,
        first_reseller.reseller,
        reseller_at_first.parent_account_id is not null as reseller_committed_at_first_paid,
        reseller_at_last.parent_account_id is not null as reseller_committed_at_last_paid
    from parents
    left join paid_months on paid_months.parent_account_id = parents.parent_account_id
    left join first_reseller on first_reseller.parent_account_id = parents.parent_account_id
    left join reseller_committed as reseller_at_first
        on reseller_at_first.parent_account_id = parents.parent_account_id
        and reseller_at_first.month_end = paid_months.first_paid_month
    left join reseller_committed as reseller_at_last
        on reseller_at_last.parent_account_id = parents.parent_account_id
        and reseller_at_last.month_end = paid_months.last_paid_month
)

select
    parents.parent_account_id,
    case
        when parents.parent_account_id like 'UNMAPPED-%'
            then 'Unmapped (' || reseller_parents.reseller_name || ')'
        else top.company_name
    end as parent_account_name,
    parents.parent_account_id like 'UNMAPPED-%' as is_unmapped_placeholder,
    coalesce(top.segment, 'Unknown') as segment,
    top.country,
    coalesce(stripe_parents.stripe_customers, 0) as stripe_customers,
    coalesce(reseller_parents.reseller_end_customer_names, 0) as reseller_end_customer_names,
    design_partner_parents.parent_account_id is not null as is_design_partner,
    coalesce(first_subscription.had_trial, false) as started_with_free_trial,
    attributes.first_paid_month,
    strftime(attributes.first_paid_month, '%Y-%m') as first_paid_cohort,
    strftime(attributes.first_paid_month, '%Y') || '-Q'
        || cast(quarter(attributes.first_paid_month) as varchar) as first_paid_quarter,
    attributes.last_paid_month,
    -- acquisition motion, first match wins (locked in #1, rules in 001-raw-sources.md)
    case
        when attributes.first_paid_month is null then null
        when design_partner_parents.parent_account_id is not null then 'design_partner'
        when attributes.reseller_committed_at_first_paid
            or parents.parent_account_id like 'UNMAPPED-%' then 'reseller'
        when coalesce(first_subscription.had_trial, false) then 'free_trial'
        else 'direct'
    end as motion,
    -- current channel: reseller when reseller committed revenue exists in the latest paid month
    case
        when attributes.first_paid_month is null then null
        when attributes.reseller_committed_at_last_paid then 'reseller'
        else 'direct'
    end as channel,
    attributes.reseller
from parents
left join companies as top on top.hubspot_company_id = parents.parent_account_id
left join stripe_parents on stripe_parents.parent_account_id = parents.parent_account_id
left join reseller_parents on reseller_parents.parent_account_id = parents.parent_account_id
left join design_partner_parents on design_partner_parents.parent_account_id = parents.parent_account_id
left join first_subscription on first_subscription.parent_account_id = parents.parent_account_id
left join attributes on attributes.parent_account_id = parents.parent_account_id
