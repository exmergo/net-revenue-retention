"""``choam-nrr export cost-to-serve``: the governed revenue that ai-cost-to-serve reads.

Three CSV files, each row stamped with the commit they were exported from (``source_sha``):

* ``nrr_revenue_monthly.csv``: one row per parent account x month, monthly billed revenue
  (``fct_revenue_monthly``) with the parent's attributes and its trailing-12-month NRR class.
* ``nrr_workspace_map.csv``: one row per usage workspace and validity window, the workspace's
  Stripe customer (empty for a reseller's workspace) and parent account (after a reviewed
  acquisition, the acquirer's).
* ``nrr_stripe_invoiced_monthly.csv``: one row per month, the Stripe invoice totals the naive
  gross margin over there divides by. Deliberately not governed: it is the naive basis.

Every read runs through ``dex explore query`` against the built models, never ``raw``, and is
listed below with why it is ad hoc. The export is deterministic: the same commit and build give
the same bytes.
"""

from __future__ import annotations

import csv
import io
import subprocess
from decimal import Decimal
from pathlib import Path

from choam_nrr import dex
from choam_nrr.load import warehouse_path

FILES = (
    "nrr_revenue_monthly.csv",
    "nrr_workspace_map.csv",
    "nrr_stripe_invoiced_monthly.csv",
)

REVENUE_COLUMNS = [
    "parent_account_id",
    "parent_account_name",
    "month_start",
    "revenue_usd",
    "revenue_committed_usd",
    "revenue_usage_usd",
    "tier",
    "motion",
    "segment",
    "first_paid_month",
    "is_design_partner",
    "nrr_t12m",
    "nrr_account_class",
    "source_sha",
]
WORKSPACE_COLUMNS = [
    "workspace_id",
    "stripe_customer_id",
    "parent_account_id",
    "valid_from",
    "valid_to",
    "source_sha",
]
INVOICED_COLUMNS = ["month_start", "stripe_invoiced_usd", "source_sha"]

# Months per revenue read: 3 x ~280 parents stays under the project's query.max_rows (1,000).
MONTHS_PER_READ = 3

# Why ad hoc: an export is one row per parent x month, not an aggregate. It joins the governed
# mart to the parent dimension and to the account's NRR class of the same month-end, which no
# single semantic model carries. A parent outside the NRR base that month is `not_in_base`.
REVENUE = """
select
    r.parent_account_id,
    d.parent_account_name,
    strftime(r.month_start, '%Y-%m-%d') as month_start,
    r.revenue_usd,
    r.revenue_committed_usd,
    r.revenue_usage_usd,
    r.tier,
    d.motion,
    d.segment,
    strftime(date_trunc('month', d.first_paid_month), '%Y-%m-%d') as first_paid_month,
    d.is_design_partner,
    n.account_nrr as nrr_t12m,
    coalesce(n.account_class, 'not_in_base') as nrr_account_class
from main.fct_revenue_monthly as r
join main.dim_parent_account as d using (parent_account_id)
left join main.fct_nrr_account_month as n
    on n.parent_account_id = r.parent_account_id
    and n.month_end = (r.month_start + interval 1 month - interval 1 day)::date
where r.month_index between {first} and {last}
order by r.month_start, r.parent_account_id
"""

# Why ad hoc: the workspace map is a lookup, not a metric. It holds the workspaces of spine Stripe
# customers and the resellers' registered workspaces no Stripe customer lists (BR-12, with an
# empty stripe_customer_id). A reviewed acquisition moves the acquired parent's workspaces to the
# acquirer from the month it rolls up (int_parent_acquisitions), so each workspace has one row
# per validity window: valid_from inclusive, valid_to exclusive.
WORKSPACES = """
with mapped as (
    select workspace_id, stripe_customer_id, parent_account_id
    from main.int_stripe_workspace_map
    union all
    select workspace_id, null, parent_account_id
    from main.int_reseller_workspace_map
),
ws as (
    select w.workspace_id, w.stripe_customer_id, w.parent_account_id,
           a.acquirer_parent_account_id, a.rollup_month_start
    from mapped as w
    left join main.int_parent_acquisitions as a using (parent_account_id)
)
select workspace_id, stripe_customer_id, parent_account_id,
       '{calendar_start}' as valid_from,
       strftime(rollup_month_start, '%Y-%m-%d') as valid_to
from ws
union all
select workspace_id, stripe_customer_id, acquirer_parent_account_id,
       strftime(rollup_month_start, '%Y-%m-%d'), null
from ws
where acquirer_parent_account_id is not null
order by workspace_id, valid_from
"""

# Why ad hoc: this is the naive revenue basis of the other repository's provider-invoice-only
# gross margin, so it is deliberately not governed: every Stripe invoice that is not void, by the
# month it was created, test customers included, converted at that month-end's rate.
INVOICED = """
select
    strftime(date_trunc('month', i.created_at), '%Y-%m-%d') as month_start,
    round(sum(i.total * fx.usd_per_unit) * 0.01, 2) as stripe_invoiced_usd
from main.stg_stripe__invoices as i
join main.stg_fx_daily as fx
    on fx.currency = i.currency
    and fx.date_day = (date_trunc('month', i.created_at) + interval 1 month - interval 1 day)::date
where i.status <> 'void'
group by 1
order by 1
"""


class ExportError(RuntimeError):
    """The export cannot be stamped or read."""


def source_sha(root: Path, allow_dirty: bool = False) -> str:
    """The commit the export comes from. A dirty tree is refused: its rows could not be traced."""
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
    )
    if head.returncode != 0:
        raise ExportError("not a git checkout: the export must name the commit it came from")
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=no"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if dirty and not allow_dirty:
        raise ExportError("uncommitted changes: commit first, or pass --allow-dirty to try it")
    return head.stdout.strip()


def _calendar(root: Path) -> tuple[str, int]:
    import yaml

    project = yaml.safe_load((root / "dbt_project.yml").read_text())
    start, end = project["vars"]["calendar_start"], project["vars"]["calendar_end"]
    sy, sm = int(start[:4]), int(start[5:7])
    ey, em = int(end[:4]), int(end[5:7])
    return start, (ey * 12 + em) - (sy * 12 + sm) + 1


def _fmt(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return format(Decimal(str(round(value, 6))).normalize(), "f")
    return str(value)


def _money(value) -> str:
    return str(Decimal(str(value)).quantize(Decimal("0.01")))


def _csv(columns: list[str], rows: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_fmt(row.get(c)) for c in columns])
    return buf.getvalue()


def export_cost_to_serve(
    root: Path,
    out: Path,
    warehouse: str | None = None,
    allow_dirty: bool = False,
    sha: str | None = None,
) -> dict:
    """Write the three files under ``out``; return a summary with every Dex read.

    ``sha`` stamps the rows instead of the checkout's HEAD (tests build outside a checkout)."""
    root = Path(root).resolve()
    db = warehouse_path(root, warehouse)
    sha = sha or source_sha(root, allow_dirty)
    calendar_start, n_months = _calendar(root)
    reads = []

    def read(name: str, statement: str) -> list[dict]:
        rows = dex.rows(dex.run(root, "explore", "query", statement.strip(), warehouse=db))
        reads.append({"via": "dex explore query", "name": name, "rows": len(rows)})
        return rows

    revenue = []
    for first in range(0, n_months, MONTHS_PER_READ):
        last = min(first + MONTHS_PER_READ, n_months) - 1
        revenue += read(f"revenue[{first}..{last}]", REVENUE.format(first=first, last=last))
    for row in revenue:
        for key in ("revenue_usd", "revenue_committed_usd", "revenue_usage_usd"):
            row[key] = _money(row[key])
        row["source_sha"] = sha
    workspaces = read("workspaces", WORKSPACES.format(calendar_start=calendar_start))
    for row in workspaces:
        row["source_sha"] = sha
    invoiced = read("stripe_invoiced", INVOICED)
    for row in invoiced:
        row["stripe_invoiced_usd"] = _money(row["stripe_invoiced_usd"])
        row["source_sha"] = sha

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for name, columns, rows in zip(
        FILES,
        (REVENUE_COLUMNS, WORKSPACE_COLUMNS, INVOICED_COLUMNS),
        (revenue, workspaces, invoiced),
        strict=True,
    ):
        (out / name).write_text(_csv(columns, rows), encoding="utf-8")
    return {
        "out": str(out),
        "source_sha": sha,
        "files": {name: n for name, n in zip(FILES, map(len, (revenue, workspaces, invoiced)))},
        "reads": reads,
    }
