"""``choam-nrr load``: load raw/ into the DuckDB warehouse, schema ``raw``, as found.

Nothing is cleaned here. CSVs load as text (``all_varchar``) so staging owns every parse; the
Stripe JSONL dump keeps its native types and nested ``metadata``. Multi-file sources (reseller
statements, usage metering) are unioned with the file they came from in ``_source_file``.

The reviewed seeds (``seeds/*.csv``) load the same way into schema ``seeds``, so exploration can
measure the account spine after overrides. ``dbt seed`` writes its own copies elsewhere.
"""

from __future__ import annotations

import os
from pathlib import Path

import duckdb

DEFAULT_WAREHOUSE = "warehouse/analytics.duckdb"

STRIPE = (
    "customers",
    "prices",
    "coupons",
    "subscriptions",
    "subscription_items",
    "invoices",
    "invoice_lines",
    "credit_notes",
)

# table -> (glob under raw/, delimiter, multi-file)
CSV_TABLES = {
    "hubspot_companies": ("hubspot/companies.csv", ",", False),
    "hubspot_deals": ("hubspot/deals.csv", ",", False),
    "hubspot_owners": ("hubspot/owners.csv", ",", False),
    "reseller_fremen": ("resellers/fremen/*.csv", ";", True),
    "reseller_guild": ("resellers/guild/*.csv", ",", True),
    "reseller_spacing": ("resellers/spacing/*.csv", ",", True),
    "reseller_workspaces": ("resellers/workspaces.csv", ",", False),
    "design_partner_agreements": ("design_partners/agreements.csv", ",", False),
    "usage_daily": ("usage/*.csv", ",", True),
    "fx_rates": ("fx/rates.csv", ",", False),
}

SEEDS = ("account_overrides", "plan_catalog")


def warehouse_path(root: Path, warehouse: str | None = None) -> Path:
    path = Path(warehouse or os.environ.get("CHOAM_NRR_WAREHOUSE", DEFAULT_WAREHOUSE))
    return path if path.is_absolute() else root / path


def _lit(path: Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def load(root: Path, warehouse: str | None = None) -> dict[str, int]:
    """Load raw/ into schema ``raw`` and the seeds into ``seeds``; return raw row counts."""
    root = Path(root).resolve()
    raw = root / "raw"
    if not (raw / "stripe" / "customers.jsonl").exists():
        raise FileNotFoundError(f"no raw sources under {raw}; run `choam-nrr generate` first")
    db = warehouse_path(root, warehouse)
    db.parent.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    with duckdb.connect(str(db)) as con:
        con.execute("CREATE SCHEMA IF NOT EXISTS raw")
        for name in STRIPE:
            src = raw / "stripe" / f"{name}.jsonl"
            con.execute(
                f"CREATE OR REPLACE TABLE raw.stripe_{name} AS "
                f"SELECT * FROM read_json({_lit(src)}, format = 'newline_delimited', "
                f"sample_size = -1, maximum_object_size = 16777216)"
            )
        for table, (pattern, delim, multi) in CSV_TABLES.items():
            src = raw / pattern
            options = (
                f"header = true, delim = '{delim}', quote = '\"', escape = '\"', "
                f"all_varchar = true, union_by_name = true, filename = true, "
                f"null_padding = true"
            )
            source_col = "regexp_extract(filename, 'raw/.*') AS _source_file" if multi else None
            select = "* EXCLUDE (filename)" + (f", {source_col}" if source_col else "")
            con.execute(
                f"CREATE OR REPLACE TABLE raw.{table} AS "
                f"SELECT {select} FROM read_csv({_lit(src)}, {options})"
            )
        con.execute("CREATE SCHEMA IF NOT EXISTS seeds")
        for name in SEEDS:
            con.execute(
                f"CREATE OR REPLACE TABLE seeds.{name} AS SELECT * FROM "
                f"read_csv({_lit(root / 'seeds' / f'{name}.csv')}, header = true, all_varchar = true)"
            )
        for (table,) in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'raw' "
            "ORDER BY table_name"
        ).fetchall():
            counts[table] = con.execute(f"SELECT count(*) FROM raw.{table}").fetchone()[0]
    return counts
