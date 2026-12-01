-- One row per workspace x event date x credit type: the business grain of usage metering. Rows
-- are kept whichever monthly file they were ingested into (late rows land in the next file).
with source as (
    select * from {{ source('raw', 'usage_daily') }}
)

select
    replace(lower(trim(workspace_id)), '-', '_') as workspace_id,
    cast(event_date as date) as event_date,
    lower(trim(credit_type)) as credit_type,
    cast(credits as bigint) as credits,
    strptime(trim(ingested_at), '%Y-%m-%dT%H:%M:%SZ') as ingested_at,
    _source_file as source_file
from source
