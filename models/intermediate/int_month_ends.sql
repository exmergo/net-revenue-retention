-- One row per calendar month from var('calendar_start') to var('calendar_end'). Balances are
-- measured at `month_end_at`, the last second of the month (UTC).
with months as (
    select cast(m as date) as month_start
    from generate_series(
        cast('{{ var("calendar_start") }}' as date),
        cast('{{ var("calendar_end") }}' as date),
        interval 1 month
    ) as t(m)
)

select
    cast(row_number() over (order by month_start) - 1 as integer) as month_index,
    month_start,
    cast(month_start + interval 1 month - interval 1 day as date) as month_end,
    cast(month_start as timestamp) as month_start_at,
    cast(month_start + interval 1 month as timestamp) - interval 1 second as month_end_at
from months
