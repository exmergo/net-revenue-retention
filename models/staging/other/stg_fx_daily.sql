-- One row per calendar day x currency, USD per unit, forward-filled: each day carries the last
-- rate published on or before it (weekends and missing holidays included). USD is 1.
with rates as (
    select
        cast(date as date) as rate_date,
        lower(substr(trim(currency_pair), 1, 3)) as currency,
        cast(rate as decimal(18, 6)) as usd_per_unit
    from {{ source('raw', 'fx_rates') }}
),

days as (
    select cast(d as date) as date_day
    from generate_series(
        (select min(rate_date) from rates),
        cast('{{ var("calendar_end") }}' as date),
        interval 1 day
    ) as t(d)
),

grid as (
    select days.date_day, c.currency
    from days
    cross join (select distinct currency from rates) as c
),

filled as (
    select
        grid.date_day,
        grid.currency,
        rates.usd_per_unit,
        rates.rate_date as published_on
    from grid
    asof join rates
        on grid.currency = rates.currency
        and grid.date_day >= rates.rate_date
)

select date_day, currency, usd_per_unit, published_on, published_on < date_day as is_filled
from filled
union all
select date_day, 'usd', cast(1 as decimal(18, 6)), date_day, false
from days
