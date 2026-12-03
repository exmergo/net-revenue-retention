-- Closed usage months are frozen (#19): a row is booked in its event month when its delivery
-- arrived before that month's close (the end of day 7 of the next month), and in the month it
-- arrived otherwise. Returns every row booked anywhere else.
select workspace_id, event_date, credit_type, booked_month, ingested_at
from {{ ref('stg_usage_daily') }}
where booked_month <> case
    when ingested_at < date_trunc('month', event_date) + interval 1 month + interval 7 day
        then cast(date_trunc('month', event_date) as date)
    else cast(date_trunc('month', ingested_at) as date)
end
