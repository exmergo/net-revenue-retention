-- stg_usage_daily is unique on its grain: workspace x event date x credit type x booked month
-- (a closed month's late credits are a second row, booked in the month they arrived; #19).
select workspace_id, event_date, credit_type, booked_month, count(*) as row_count
from {{ ref('stg_usage_daily') }}
group by all
having count(*) > 1
