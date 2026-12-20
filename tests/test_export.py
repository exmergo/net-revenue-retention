"""BR-11: `choam-nrr export cost-to-serve` writes the governed revenue ai-cost-to-serve reads."""

from __future__ import annotations

import csv
from decimal import Decimal

import pytest

from choam_nrr.export import (
    FILES,
    INVOICED_COLUMNS,
    REVENUE_COLUMNS,
    WORKSPACE_COLUMNS,
    export_cost_to_serve,
)

SHA = "0" * 40


@pytest.fixture(scope="module")
def exported(built, tmp_path_factory):
    out = tmp_path_factory.mktemp("export")
    summary = export_cost_to_serve(
        built["workspace"], out / "a", warehouse=str(built["warehouse"]), sha=SHA
    )
    export_cost_to_serve(built["workspace"], out / "b", warehouse=str(built["warehouse"]), sha=SHA)
    return {"a": out / "a", "b": out / "b", "summary": summary}


def rows(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_the_export_is_deterministic(exported):
    for name in FILES:
        assert (exported["a"] / name).read_bytes() == (exported["b"] / name).read_bytes(), name


def test_every_read_goes_through_dex(exported):
    assert {r["via"] for r in exported["summary"]["reads"]} == {"dex explore query"}


@pytest.mark.parametrize(
    "name, columns",
    [
        ("nrr_revenue_monthly.csv", REVENUE_COLUMNS),
        ("nrr_workspace_map.csv", WORKSPACE_COLUMNS),
        ("nrr_stripe_invoiced_monthly.csv", INVOICED_COLUMNS),
    ],
)
def test_columns_and_the_source_sha(exported, name, columns):
    with (exported["a"] / name).open(encoding="utf-8") as f:
        assert f.readline().strip().split(",") == columns
    assert {r["source_sha"] for r in rows(exported["a"] / name)} == {SHA}


def test_revenue_equals_truth_per_parent_and_month(exported, truth):
    got: dict[str, dict] = {}
    totals: dict[str, Decimal] = {}
    keys = set()
    for r in rows(exported["a"] / "nrr_revenue_monthly.csv"):
        keys.add((r["parent_account_id"], r["month_start"]))
        month = r["month_start"][:7]
        totals[month] = totals.get(month, Decimal(0)) + Decimal(r["revenue_usd"])
        if Decimal(r["revenue_usd"]) or Decimal(r["revenue_committed_usd"]):
            got.setdefault(r["parent_account_id"], {})[month] = {
                "committed": r["revenue_committed_usd"],
                "usage": r["revenue_usage_usd"],
                "total": r["revenue_usd"],
                "tier": r["tier"] or None,
            }
        assert r["parent_account_name"]
        assert r["nrr_account_class"] in {
            "expanding",
            "stable",
            "contracting",
            "churned",
            "not_in_base",
        }
    assert got == truth["revenue_monthly"]
    assert {m: str(v) for m, v in sorted(totals.items())} == truth["revenue_monthly_total"]
    assert len(keys) == len(truth["revenue_monthly"]) * 29


def test_the_nrr_class_matches_the_account_truth(exported, truth):
    month = "2026-10"
    expected = {a["parent_account_id"]: a["class"] for a in truth["accounts"][month]["eligible"]}
    got = {
        r["parent_account_id"]: r["nrr_account_class"]
        for r in rows(exported["a"] / "nrr_revenue_monthly.csv")
        if r["month_start"] == f"{month}-01" and r["nrr_account_class"] != "not_in_base"
    }
    assert {k: got.get(k) for k in expected} == expected


def test_every_paying_customer_workspace_maps_to_its_truth_parent(exported, truth):
    ws = rows(exported["a"] / "nrr_workspace_map.csv")
    assert len({r["workspace_id"] for r in ws}) == len(ws)  # no acquisition before November
    parent_of_customer = {c: k for k, p in truth["parents"].items() for c in p["stripe_customers"]}
    resellers = truth["reseller_workspace_map"]
    for r in ws:
        if r["stripe_customer_id"] in parent_of_customer:
            assert r["parent_account_id"] == parent_of_customer[r["stripe_customer_id"]]
        assert r["valid_from"] == "2024-06-01" and r["valid_to"] == ""
    # BR-12: the resellers' registered workspaces, no Stripe customer, on the truth parent
    got = {r["workspace_id"]: r["parent_account_id"] for r in ws if r["stripe_customer_id"] == ""}
    assert got == {w: r["parent_account_id"] for w, r in resellers.items()}
    assert len(got) == 58


def test_stripe_invoiced_covers_every_month(exported, truth):
    inv = rows(exported["a"] / "nrr_stripe_invoiced_monthly.csv")
    assert [r["month_start"][:7] for r in inv] == sorted(truth["revenue_monthly_total"])
    assert all(Decimal(r["stripe_invoiced_usd"]) > 0 for r in inv)
