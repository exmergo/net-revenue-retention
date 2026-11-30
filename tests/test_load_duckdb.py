"""Dogfood on DuckDB: load raw/ into a real warehouse file and recompute truth with SQL only."""

from __future__ import annotations

from decimal import Decimal

import duckdb
import pytest

from choam_nrr.load import load

MONTHS = """
months AS (
    SELECT range AS i, strftime(DATE '2024-06-01' + to_months(range), '%Y-%m') AS label,
           CAST(epoch(DATE '2024-06-01' + to_months(range)) AS BIGINT) AS t0,
           CAST(epoch(DATE '2024-06-01' + to_months(range + 1)) AS BIGINT) - 1 AS t,
           CAST(DATE '2024-06-01' + to_months(range + 1) - INTERVAL 1 DAY AS DATE) AS last_day
    FROM range(29)
)"""

NAIVE_SQL = f"""
WITH {MONTHS},
fx AS (
    SELECT CAST(date AS DATE) AS d, lower(substr(currency_pair, 1, 3)) AS cur,
           CAST(rate AS DECIMAL(18, 6)) AS rate
    FROM raw.fx_rates
),
rates AS (
    SELECT m.i, f.cur, arg_max(f.rate, f.d) AS rate FROM months m JOIN fx f ON f.d <= m.last_day
    GROUP BY ALL
    UNION ALL SELECT i, 'usd', CAST(1 AS DECIMAL(18, 6)) FROM months
),
items AS (
    SELECT s.customer, s.currency, it.quantity, p.unit_amount, p.recurring.interval AS ivl,
           it.created, it.ended_at, s.created AS s_created, s.ended_at AS s_ended, s.trial_end,
           s.discount
    FROM raw.stripe_subscription_items it
    JOIN raw.stripe_subscriptions s ON it.subscription = s.id
    JOIN raw.stripe_prices p ON p.id = it.price
),
arr AS (
    SELECT customer, m.i, currency,
           sum(unit_amount * quantity * CASE ivl WHEN 'month' THEN 12 ELSE 1 END
               * (100 - CASE WHEN discount.start <= m.t
                                  AND (discount."end" IS NULL OR discount."end" > m.t)
                             THEN discount.coupon.percent_off ELSE 0 END)) AS micro
    FROM items, months m
    WHERE s_created <= m.t AND (s_ended IS NULL OR s_ended > m.t)
      AND created <= m.t AND (ended_at IS NULL OR ended_at > m.t)
      AND NOT coalesce(trial_end > m.t, false)
    GROUP BY ALL
),
usd AS (
    SELECT a.customer, a.i, round(CAST(a.micro AS DECIMAL(38, 0)) * r.rate * 0.0001, 2) AS usd
    FROM arr a JOIN rates r ON r.i = a.i AND r.cur = a.currency
)
"""

RATED_SQL = f"""
WITH {MONTHS},
catalog AS (SELECT * FROM read_csv(?, all_varchar = true)),
ws AS (
    SELECT c.id AS customer, c.currency, lower(replace(trim(w), '-', '_')) AS ws
    FROM raw.stripe_customers c,
         unnest(string_split(c.metadata.workspace_id, ',')) AS t(w)
    WHERE c.metadata.workspace_id IS NOT NULL
),
billable AS (
    SELECT ws.customer, ws.currency, strftime(CAST(u.event_date AS DATE), '%Y-%m') AS label,
           sum(CAST(u.credits AS BIGINT)) AS credits
    FROM raw.usage_daily u JOIN ws ON ws.ws = u.workspace_id
    WHERE u.credit_type = 'billable'
    GROUP BY ALL
),
platform AS (
    SELECT s.customer, it.id, it.created, it.ended_at, cat.tier,
           CAST(cat.included_credits_per_month AS BIGINT) AS included
    FROM raw.stripe_subscription_items it
    JOIN raw.stripe_subscriptions s ON it.subscription = s.id
    JOIN catalog cat ON cat.price_id = it.price AND cat.component = 'platform'
),
tier AS (
    SELECT b.customer, b.label, b.currency, b.credits,
           arg_max(p.tier, (p.created, p.id)) AS tier,
           arg_max(p.included, (p.created, p.id)) AS included
    FROM billable b JOIN months m ON m.label = b.label
    JOIN platform p ON p.customer = b.customer AND p.created <= m.t
                   AND (p.ended_at IS NULL OR p.ended_at > m.t0)
    GROUP BY ALL
)
SELECT t.customer, t.label,
       (greatest(0, t.credits - t.included) * CAST(o.overage_per_1k_credits AS BIGINT) + 500) // 1000
           AS amount
FROM tier t JOIN catalog o ON o.component = 'overage' AND o.tier = t.tier AND o.currency = t.currency
"""


@pytest.fixture(scope="module")
def loaded(generated, tmp_path_factory):
    db = tmp_path_factory.mktemp("wh") / "analytics.duckdb"
    counts = load(generated, str(db))
    c = duckdb.connect(str(db), read_only=True)
    c.execute("SET TimeZone = 'UTC'")
    yield c, counts
    c.close()


def test_every_raw_table_loads_with_the_planted_row_count(loaded, truth):
    expected = {k: v for k, v in truth["meta"]["row_counts"].items() if not k.startswith("seed_")}
    assert loaded[1] == expected


@pytest.fixture(scope="module")
def con(loaded):
    return loaded[0]


def test_naive_series_recomputed_in_sql(con, truth):
    rows = con.execute(
        NAIVE_SQL
        + """
        SELECT m.label, sum(coalesce(c.usd, 0)) AS cur, sum(b.usd) AS base
        FROM usd b JOIN months m ON b.i = m.i - 12
        LEFT JOIN usd c ON c.customer = b.customer AND c.i = m.i
        WHERE b.usd > 0 GROUP BY m.label ORDER BY m.label
    """
    ).fetchall()
    assert len(rows) == len(truth["series"])
    for label, cur, base in rows:
        s = truth["series"][label]
        assert str(base) == s["naive_base_arr"], label
        assert str(cur) == s["naive_current_arr"], label
        assert round(float(Decimal(cur) / Decimal(base)), 6) == s["nrr_naive"], label


def test_naive_customer_arr_recomputed_in_sql(con, truth):
    rows = con.execute(
        NAIVE_SQL
        + """
        SELECT u.customer, m.label, u.usd FROM usd u JOIN months m USING (i) WHERE u.usd > 0
    """
    ).fetchall()
    got: dict[str, dict[str, str]] = {}
    for customer, label, usd in rows:
        got.setdefault(customer, {})[label] = str(usd)
    assert got == truth["naive_customers"]


def test_rated_metering_reconciles_to_stripe_overage_invoices(con, generated):
    rated = {
        (c, m): a
        for c, m, a in con.execute(
            RATED_SQL, [str(generated / "seeds" / "plan_catalog.csv")]
        ).fetchall()
        if a > 0
    }
    billed = {
        (c, m): a
        for c, m, a in con.execute("""
        SELECT i.customer, strftime(to_timestamp(l.period.start), '%Y-%m'), l.amount
        FROM raw.stripe_invoice_lines l JOIN raw.stripe_invoices i ON i.id = l.invoice
        JOIN raw.stripe_prices p ON p.id = l.price
        WHERE p.type = 'one_time'
    """).fetchall()
    }
    assert billed, "no overage invoices"
    # Billed in arrears: October's usage is rated from metering but not yet invoiced.
    assert {k: v for k, v in rated.items() if k[1] <= "2026-09"} == billed
    assert any(k[1] == "2026-10" for k in rated)


def test_planted_mess_is_measurable(con, truth):
    planted = truth["meta"]["planted"]
    tests = con.execute("""
        SELECT count(*) FROM raw.stripe_customers
        WHERE lower(trim(email)) LIKE '%@choam.ai' OR lower(trim(email)) LIKE 'test+%'
    """).fetchone()[0]
    assert tests == planted["test_customers"] > 0
    restated = [
        r[0]
        for r in con.execute("""
        SELECT DISTINCT period FROM raw.reseller_spacing WHERE statement_version = '2' ORDER BY 1
    """).fetchall()
    ]
    assert restated == planted["restated_reseller_periods"]
    late = con.execute("""
        SELECT count(*) FROM raw.usage_daily
        WHERE strftime(CAST(event_date AS DATE), '%Y-%m') < regexp_extract(_source_file, '(\\d{4}-\\d{2})', 1)
    """).fetchone()[0]
    assert late > 0
    keys = con.execute("""
        SELECT count(metadata.hubspot_id), count(metadata.hs_company), count(metadata.crm_id)
        FROM raw.stripe_customers
    """).fetchone()
    assert all(k > 0 for k in keys)
    currencies = {
        r[0] for r in con.execute("SELECT DISTINCT currency FROM raw.stripe_customers").fetchall()
    }
    assert currencies == {"usd", "eur", "gbp"}
