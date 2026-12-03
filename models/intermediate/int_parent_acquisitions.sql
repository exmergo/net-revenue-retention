-- One row per parent account a reviewed acquisition took over (#19, locked on #1: acquisitions
-- are effective-dated). The spine stops climbing at the acquired company, so it is a parent
-- account of its own; its ARR rolls into the acquirer's parent account from the month 12 months
-- after the month of the acquisition. In the NRR of month M each company counts under the parent
-- it had at M-12, for ARR(M) and ARR(M-12) alike, so M&A never shows as expansion.
with acquisitions as (
    select * from {{ ref('reviewed_acquisitions') }}
),

companies as (
    select * from {{ ref('int_hubspot_canonical_company') }}
)

select
    acquired.parent_account_id,
    acquirer.parent_account_id as acquirer_parent_account_id,
    acquisitions.hubspot_company_id as acquired_company_id,
    acquisitions.acquirer_company_id,
    acquisitions.acquired_at,
    cast(date_trunc('month', acquisitions.acquired_at) + interval 12 month as date)
        as rollup_month_start
from acquisitions
join companies as acquired on acquired.hubspot_company_id = acquisitions.hubspot_company_id
join companies as acquirer on acquirer.hubspot_company_id = acquisitions.acquirer_company_id
