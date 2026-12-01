-- One row per calendar day of the governed calendar: MetricFlow's time spine.
select cast(d as date) as date_day
from generate_series(
    cast('{{ var("calendar_start") }}' as date),
    cast('{{ var("calendar_end") }}' as date),
    interval 1 day
) as t(d)
