-- Nothing the metering vendor delivered is lost (#19): every workspace x day x credit type in
-- the raw deliveries has at least one row in stg_usage_daily, in its event month or, when it
-- first arrived after that month closed, in the month it arrived. Returns each one missing.
with delivered as (
    select distinct
        replace(lower(trim(workspace_id)), '-', '_') as workspace_id,
        cast(event_date as date) as event_date,
        lower(trim(credit_type)) as credit_type
    from {{ source('raw', 'usage_daily') }}
),

kept as (
    select distinct workspace_id, event_date, credit_type
    from {{ ref('stg_usage_daily') }}
)

select delivered.*
from delivered
left join kept using (workspace_id, event_date, credit_type)
where kept.workspace_id is null
