"""Phase 3 (#4): real MetricFlow queries through Dex (`dex explore semantic query`) equal truth.

The `expect` values of the semantic_metric Build Request (docs/requests/008-semantic-arr-nrr.md):
NRR, GRR and ARR for Sep and Oct 2026, and the naive NRR, from tests/fixtures/truth.json.
"""

from __future__ import annotations

import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

DEX = str(Path(sys.executable).with_name("dex"))
EXPECT_MONTHS = ("2026-09", "2026-10")
ISSUE_METRICS = {
    "arr", "arr_committed", "arr_usage", "arr_reported_currency", "arr_naive",
    "nrr", "nrr_committed", "nrr_reported_currency", "nrr_naive", "grr",
    "new_arr", "expansion_arr", "contraction_arr", "churned_arr",
    "logo_retention", "parent_accounts", "eligible_parents",
    "top5_concentration", "unmapped_reseller_share",
    "billed_revenue", "billed_revenue_committed", "billed_revenue_usage",
}  # fmt: skip


@pytest.fixture(scope="module")
def dex(built):
    assert built["summary"]["success"], built["summary"]

    def run(*args: str) -> dict:
        proc = subprocess.run(
            [DEX, *args],
            check=False,
            cwd=built["workspace"],
            capture_output=True,
            text=True,
            timeout=300,
        )
        envelope = json.loads(proc.stdout)
        assert envelope["status"] == "ok", envelope
        return envelope["data"]

    return run


def query(dex, metrics: str, *group_by: str, month: str | None = None) -> list[dict]:
    args = [
        "explore",
        "semantic",
        "query",
        metrics,
        "--group-by",
        ",".join(("metric_time__month", *group_by)),
    ]
    if month:
        args += ["--where", f"{{{{ TimeDimension('metric_time', 'month') }}}} = '{month}-01'"]
    data = dex(*args)
    return [dict(zip(data["columns"], row)) for row in data["cells"]]


def r6(x):
    return None if x is None else round(float(x), 6)


def test_the_catalog_lists_every_metric_of_the_request(dex):
    names = {m["name"] for m in dex("explore", "semantic", "list")["metrics"]}
    assert ISSUE_METRICS <= names


@pytest.mark.parametrize("month", EXPECT_MONTHS)
def test_expect_nrr_grr_arr(dex, truth, month):
    (row,) = query(dex, "nrr,grr,arr,nrr_naive", month=month)
    s = truth["series"][month]
    assert r6(row["nrr"]) == s["nrr"]
    assert r6(row["grr"]) == s["grr"]
    assert Decimal(str(row["arr"])) == Decimal(s["arr"])
    assert r6(row["nrr_naive"]) == s["nrr_naive"]


def test_headline_month_matches_the_planted_story(dex, truth):
    (row,) = query(dex, "nrr,nrr_naive,nrr_committed,grr", month="2026-10")
    assert r6(row["nrr"]) == 1.17
    assert r6(row["nrr_naive"]) == truth["series"]["2026-10"]["nrr_naive"]
    assert r6(row["nrr_committed"]) == truth["series"]["2026-10"]["nrr_committed"]


def test_every_series_metric_for_the_headline_month(dex, truth):
    s = truth["series"]["2026-10"]
    (row,) = query(
        dex,
        "nrr_reported_currency,logo_retention,eligible_parents,parent_accounts,"
        "top5_concentration,unmapped_reseller_share,arr_reported_currency,arr_naive",
        month="2026-10",
    )
    assert r6(row["nrr_reported_currency"]) == s["nrr_reported_currency"]
    assert r6(row["logo_retention"]) == s["logo_retention"]
    assert row["eligible_parents"] == s["eligible_parents"]
    assert row["parent_accounts"] == s["parent_accounts"]
    assert r6(row["top5_concentration"]) == s["top5_concentration"]
    assert r6(row["unmapped_reseller_share"]) == s["unmapped_reseller_share"]
    assert Decimal(str(row["arr_reported_currency"])) == Decimal(s["arr_reported_currency"])
    assert Decimal(str(row["arr_naive"])) == Decimal(s["arr_naive"])


def test_arr_split_adds_up(dex):
    (row,) = query(dex, "arr,arr_committed,arr_usage", month="2026-10")
    assert Decimal(str(row["arr_committed"])) + Decimal(str(row["arr_usage"])) == Decimal(
        str(row["arr"])
    )


@pytest.mark.parametrize("month", EXPECT_MONTHS)
def test_nrr_by_motion(dex, truth, month):
    rows = query(dex, "nrr,grr,logo_retention", "parent_account__motion", month=month)
    got = {r["parent_account__motion"]: r for r in rows}
    for motion, months in truth["by_motion"].items():
        s = months[month]
        assert r6(got[motion]["nrr"]) == s["nrr"], motion
        assert r6(got[motion]["grr"]) == s["grr"], motion
        assert r6(got[motion]["logo_retention"]) == s["logo_retention"], motion


def test_nrr_by_reseller(dex, truth):
    rows = query(dex, "nrr", "parent_account__reseller", month="2026-10")
    got = {r["parent_account__reseller"]: r6(r["nrr"]) for r in rows}
    for reseller, months in truth["by_reseller"].items():
        assert got[reseller] == months["2026-10"]["nrr"], reseller


def test_flows_tie_to_nrr(dex, truth):
    (row,) = query(
        dex, "nrr,nrr_base_arr,expansion_arr,contraction_arr,churned_arr", month="2026-10"
    )
    base = Decimal(str(row["nrr_base_arr"]))
    net = (
        Decimal(str(row["expansion_arr"]))
        - Decimal(str(row["contraction_arr"]))
        - Decimal(str(row["churned_arr"]))
    )
    assert base == Decimal(truth["series"]["2026-10"]["base_arr"])
    assert r6((base + net) / base) == truth["series"]["2026-10"]["nrr"]


def test_account_class_counts(dex, truth):
    rows = query(dex, "eligible_parents", "nrr_account_month__account_class", month="2026-10")
    got = {r["nrr_account_month__account_class"]: r["eligible_parents"] for r in rows}
    got.pop(None, None)
    assert got == truth["accounts"]["2026-10"]["classes"]


def test_arr_is_a_balance_never_summed_across_months(dex, truth):
    data = dex("explore", "semantic", "query", "arr")
    assert data["cells"] == [[pytest.approx(float(truth["series"]["2026-10"]["arr"]))]]


@pytest.mark.parametrize("month", EXPECT_MONTHS)
def test_expect_billed_revenue(dex, truth, month):
    """BR-11: the `expect` of the billed_revenue request, to the cent."""
    (row,) = query(dex, "billed_revenue,billed_revenue_committed,billed_revenue_usage", month=month)
    assert Decimal(str(row["billed_revenue"])).quantize(Decimal("0.01")) == Decimal(
        truth["revenue_monthly_total"][month]
    )
    parts = Decimal(str(row["billed_revenue_committed"])) + Decimal(
        str(row["billed_revenue_usage"])
    )
    assert parts.quantize(Decimal("0.01")) == Decimal(truth["revenue_monthly_total"][month])


def test_billed_revenue_is_a_flow_summed_across_months(dex, truth):
    data = dex(
        "explore", "semantic", "query", "billed_revenue", "--group-by", "metric_time__quarter"
    )
    got = {
        str(quarter)[:7]: Decimal(str(value)).quantize(Decimal("0.01"))
        for quarter, value in data["cells"]
    }
    expected: dict[str, Decimal] = {}
    for month, total in truth["revenue_monthly_total"].items():
        y, m = int(month[:4]), int(month[5:])
        key = f"{y}-{(m - 1) // 3 * 3 + 1:02d}"
        expected[key] = expected.get(key, Decimal(0)) + Decimal(total)
    assert got == expected
