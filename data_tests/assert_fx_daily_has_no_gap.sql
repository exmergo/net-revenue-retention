-- stg_fx_daily holds a rate for every calendar day and currency from the first published rate
-- through var('calendar_end'): the month-end rule (last rate on or before the last day) never
-- finds a hole.
select
    currency,
    count(*) as days,
    min(date_day) as first_day,
    max(date_day) as last_day
from {{ ref('stg_fx_daily') }}
group by currency
having count(*) <> date_diff('day', min(date_day), max(date_day)) + 1
    or max(date_day) <> cast('{{ var("calendar_end") }}' as date)
    or count(usd_per_unit) <> count(*)
