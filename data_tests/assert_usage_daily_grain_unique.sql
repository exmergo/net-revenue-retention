-- stg_usage_daily is unique on its business grain: workspace x event date x credit type.
select workspace_id, event_date, credit_type, count(*) as row_count
from {{ ref('stg_usage_daily') }}
group by all
having count(*) > 1
