"""Phase 3 (#4): the governed dbt models reproduce truth.json, built from a fresh generator run."""

from __future__ import annotations

from decimal import Decimal

import duckdb
import pytest


@pytest.fixture(scope="module")
def con(built):
    c = duckdb.connect(str(built["warehouse"]), read_only=True)
    yield c
    c.close()


def r6(x):
    return None if x is None else round(float(x), 6)


def ratio(num, den):
    return None if not den else r6(Decimal(num) / Decimal(den))


def test_build_passes_with_the_standing_violation_counted(built):
    s = built["summary"]
    assert s["success"], s
    assert s["failed"] == []
    # 4 reseller end-customer names stay unmapped by design (Scope Report #3)
    assert s["standing_violations"] == {"assert_unmapped_reseller_names": 4}
    assert s["other_warnings"] == {}


def test_spine_places_every_stripe_customer_as_truth_does(con, truth):
    spine = dict(
        con.execute(
            "select stripe_customer_id, parent_account_id from main.int_stripe_customer_spine"
        ).fetchall()
    )
    expected = {c: k for k, p in truth["parents"].items() for c in p["stripe_customers"]}
    assert {c: spine.get(c) for c in expected} == expected
    counts = dict(
        con.execute(
            "select resolved_by, count(*) from main.int_stripe_customer_spine group by 1"
        ).fetchall()
    )
    assert counts == {"metadata": 277, "email_domain": 61, "override": 30}


def test_fct_arr_monthly_equals_truth_to_the_cent(con, truth):
    got: dict[str, dict] = {}
    for p, m, cr, ur, tr, cc, uc, tc in con.execute(
        """select parent_account_id, strftime(month_end, '%Y-%m'), arr_committed_reported,
                  arr_usage_reported, arr_reported, arr_committed, arr_usage, arr
           from main.fct_arr_monthly"""
    ).fetchall():
        if cr or ur or cc or uc:
            got.setdefault(p, {})[m] = {
                "committed": str(cr),
                "usage": str(ur),
                "total": str(tr),
                "committed_constant": None if cc is None else str(cc),
                "usage_constant": None if uc is None else str(uc),
                "total_constant": None if tc is None else str(tc),
            }
    assert got == {k: p["months"] for k, p in truth["parents"].items()}


def test_fct_revenue_monthly_equals_truth_to_the_cent(con, truth):
    """BR-11: monthly billed revenue per parent account, the export to ai-cost-to-serve."""
    got: dict[str, dict] = {}
    zero = Decimal("0.00")
    for p, m, c, u, t, tier in con.execute(
        """select parent_account_id, strftime(month_start, '%Y-%m'), revenue_committed_usd,
                  revenue_usage_usd, revenue_usd, tier
           from main.fct_revenue_monthly"""
    ).fetchall():
        assert c + u == t
        if c or u:
            got.setdefault(p, {})[m] = {
                "committed": str(c),
                "usage": str(u),
                "total": str(t),
                "tier": tier,
            }
        else:
            assert (c, u, t) == (zero, zero, zero)
    assert got == truth["revenue_monthly"]
    totals = dict(
        con.execute(
            """select strftime(month_start, '%Y-%m'), sum(revenue_usd)
               from main.fct_revenue_monthly group by 1"""
        ).fetchall()
    )
    assert {m: str(v) for m, v in sorted(totals.items())} == truth["revenue_monthly_total"]
    grid = con.execute(
        "select count(*), count(distinct parent_account_id), count(distinct month_start) "
        "from main.fct_revenue_monthly"
    ).fetchone()
    assert grid == (len(truth["revenue_monthly"]) * 29, len(truth["revenue_monthly"]), 29)


def test_parent_attributes_equal_truth(con, truth):
    rows = {
        r[0]: r[1:]
        for r in con.execute(
            """select parent_account_id, parent_account_name, motion, channel, reseller, segment,
                      strftime(first_paid_month, '%Y-%m')
               from main.dim_parent_account where first_paid_month is not null"""
        ).fetchall()
    }
    expected = {
        k: (
            p["name"],
            p["motion"],
            p["channel"],
            p["reseller"],
            p["segment"],
            p["first_paid_month"],
        )
        for k, p in truth["parents"].items()
    }
    assert rows == expected


def test_naive_arr_equals_truth_per_customer(con, truth):
    got: dict[str, dict] = {}
    for c, m, a in con.execute(
        """select stripe_customer_id, strftime(month_end, '%Y-%m'), arr_naive
           from main.fct_arr_naive_monthly where arr_naive > 0"""
    ).fetchall():
        got.setdefault(c, {})[m] = str(a)
    assert got == truth["naive_customers"]


SERIES = """
select strftime(month_end, '%Y-%m'), sum(eligible_base_arr), sum(retained_arr), sum(capped_arr),
       sum(eligible_base_arr_committed), sum(retained_arr_committed), sum(retained_arr_reported),
       sum(capped_arr_reported), count(*) filter (where is_eligible),
       count(*) filter (where is_retained)
from main.fct_nrr_account_month n {where}
group by 1 order by 1
"""


def _series(con, where=""):
    out = {}
    for m, b, cur, cap, bc, cc, rep, caprep, el, ret in con.execute(
        SERIES.format(where=where)
    ).fetchall():
        out[m] = {
            "base_arr": str(b),
            "current_arr": str(cur),
            "capped_arr": str(cap),
            "base_arr_committed": str(bc),
            "current_arr_committed": str(cc),
            "nrr": ratio(cur, b),
            "nrr_committed": ratio(cc, bc),
            "grr": ratio(cap, b),
            "nrr_reported_currency": ratio(rep, b),
            "grr_reported_currency": ratio(caprep, b),
            "eligible_parents": el,
            "retained_parents": ret,
            "logo_retention": ratio(ret, el),
        }
    return out


def test_nrr_series_equals_truth(con, truth):
    got = _series(con)
    assert set(got) == set(truth["series"])
    for m, s in truth["series"].items():
        assert got[m] == {k: s[k] for k in got[m]}, m
    assert got["2026-10"]["nrr"] == 1.17  # the headline: ~117% (#1)


def test_arr_balances_and_shares_equal_truth(con, truth):
    rows = con.execute(
        """select strftime(month_end, '%Y-%m'), sum(arr), sum(arr_reported),
                  sum(arr_committed_reported), sum(arr_usage_reported),
                  count(*) filter (where is_active),
                  sum(arr_reported) filter (where is_top5),
                  sum(arr_reported) filter (where is_unmapped_placeholder),
                  sum(arr_reseller_reported)
           from main.fct_arr_monthly where month_index >= 12 group by 1"""
    ).fetchall()
    naive = dict(
        con.execute(
            """select strftime(month_end, '%Y-%m'), sum(arr_naive)
               from main.fct_arr_naive_monthly group by 1"""
        ).fetchall()
    )
    assert len(rows) == len(truth["series"])
    for m, arr, rep, crep, urep, active, top5, unmapped, reseller in rows:
        s = truth["series"][m]
        assert (str(arr), str(rep), str(crep), str(urep), active) == (
            s["arr"],
            s["arr_reported_currency"],
            s["arr_committed_reported_currency"],
            s["arr_usage_reported_currency"],
            s["parent_accounts"],
        ), m
        assert ratio(top5, rep) == s["top5_concentration"], m
        assert (str(unmapped), str(reseller)) == (s["unmapped_reseller_arr"], s["reseller_arr"]), m
        assert ratio(unmapped, reseller) == s["unmapped_reseller_share"], m
        assert str(naive[m]) == s["arr_naive"], m


def test_naive_nrr_equals_truth(con, truth):
    for m, b, cur in con.execute(
        """select strftime(month_end, '%Y-%m'), sum(naive_base_arr), sum(naive_retained_arr)
           from main.fct_arr_naive_monthly where month_index >= 12 group by 1"""
    ).fetchall():
        s = truth["series"][m]
        assert (str(b), str(cur), ratio(cur, b)) == (
            s["naive_base_arr"],
            s["naive_current_arr"],
            s["nrr_naive"],
        ), m


@pytest.mark.parametrize("attr,group", [("motion", "by_motion"), ("reseller", "by_reseller")])
def test_nrr_by_attribute_equals_truth(con, truth, attr, group):
    for value, months in truth[group].items():
        got = _series(
            con,
            f"join main.dim_parent_account d using (parent_account_id) where d.{attr} = '{value}'",
        )
        for m, s in months.items():
            g = got.get(m)
            if g is None:  # no parent of this group has a month row yet
                assert s["eligible_parents"] == 0, (value, m)
                continue
            for k in ("nrr", "grr", "nrr_committed", "base_arr", "current_arr", "eligible_parents"):
                assert g[k] == s[k], (value, m, k)


def test_bridge_equals_truth(con, truth):
    for m, steps in truth["bridge"].items():
        got = con.execute(
            f"""select bridge_view, nrr, base_arr, current_arr, eligible_keys, delta_pts
                from main.fct_nrr_bridge where strftime(month_end, '%Y-%m') = '{m}'
                order by bridge_step"""
        ).fetchall()
        assert [g[0] for g in got] == [s["view"] for s in steps], m
        for g, s in zip(got, steps):
            assert (r6(g[1]), str(g[2]), str(g[3]), g[4]) == (
                s["nrr"],
                s["base_arr"],
                s["current_arr"],
                s["eligible"],
            ), (m, s["view"])
            if "delta_pts" in s:
                # truth takes the difference of NRRs already rounded to 6 places
                assert abs(g[5] - s["delta_pts"]) < 2e-4, (m, s["view"])


def test_account_level_nrr_equals_truth(con, truth):
    for m, acc in truth["accounts"].items():
        got = {
            r[0]: r[1:]
            for r in con.execute(
                f"""select parent_account_id, base_arr, current_arr, capped_arr, account_nrr,
                           account_class, delta_arr, contribution_pts
                    from main.fct_nrr_account_month
                    where is_eligible and strftime(month_end, '%Y-%m') = '{m}'"""
            ).fetchall()
        }
        assert set(got) == {a["parent_account_id"] for a in acc["eligible"]}, m
        for a in acc["eligible"]:
            g = got[a["parent_account_id"]]
            assert (str(g[0]), str(g[1]), str(g[2]), r6(g[3]), g[4], str(g[5])) == (
                a["base_arr"],
                a["current_arr"],
                a["capped_arr"],
                a["ratio"],
                a["class"],
                a["delta_arr"],
            ), (m, a["parent_account_id"])
            assert round(float(g[6]), 4) == a["contribution_pts"]
        young = {
            r[0]: r[1:]
            for r in con.execute(
                f"""select parent_account_id, first_paid_arr, current_arr_at_first_paid_rates,
                           since_first_paid_ratio, nrr_scope
                    from main.fct_nrr_account_month
                    where is_under_12_months and strftime(month_end, '%Y-%m') = '{m}'"""
            ).fetchall()
        }
        assert set(young) == {a["parent_account_id"] for a in acc["under_12_months"]}, m
        for a in acc["under_12_months"]:
            g = young[a["parent_account_id"]]
            assert (str(g[0]), str(g[1]), r6(g[2]), g[3]) == (
                a["first_paid_arr"],
                a["current_arr_at_first_paid_rates"],
                a["since_first_paid"],
                "not_in_headline",
            )


def test_movements_tie_to_truth_accounts(con, truth):
    for m, acc in truth["accounts"].items():
        exp = sum(
            (max(Decimal(a["current_arr"]) - Decimal(a["base_arr"]), 0) for a in acc["eligible"]),
            Decimal(0),
        )
        churn = sum(
            (Decimal(a["base_arr"]) for a in acc["eligible"] if a["class"] == "churned"),
            Decimal(0),
        )
        got = con.execute(
            f"""select sum(expansion_arr), sum(contraction_arr), sum(churned_arr)
                from main.fct_arr_movements where strftime(month_end, '%Y-%m') = '{m}'"""
        ).fetchone()
        assert (got[0], got[2]) == (exp, churn), m
        s = truth["series"][m]
        assert Decimal(s["base_arr"]) + got[0] - got[1] - got[2] == Decimal(s["current_arr"]), m


def test_no_test_account_reaches_a_governed_model(con):
    tests = {
        r[0]
        for r in con.execute(
            "select stripe_customer_id from main.stg_stripe__customers where is_test"
        ).fetchall()
    }
    assert len(tests) == 6
    for model in ("int_stripe_customer_spine", "int_stripe_workspace_map", "int_revenue_lines"):
        ids = {
            r[0]
            for r in con.execute(f"select distinct stripe_customer_id from main.{model}").fetchall()
        }
        assert not ids & tests, model


def test_int_reseller_workspace_map_equals_truth(con, truth):
    """BR-12: every registered reseller workspace no Stripe customer lists, on its truth parent."""
    got = {
        ws: (reseller, parent)
        for ws, reseller, parent in con.execute(
            "select workspace_id, reseller, parent_account_id from main.int_reseller_workspace_map"
        ).fetchall()
    }
    expected = {
        ws: (r["reseller"], r["parent_account_id"])
        for ws, r in truth["reseller_workspace_map"].items()
    }
    assert got == expected


def test_every_non_test_usage_workspace_is_mapped(con):
    """BR-12: Stripe customers' and resellers' workspaces together cover all usage but tests'."""
    unmapped = con.execute(
        """select count(distinct u.workspace_id) filter (where t.workspace_id is null),
                  count(distinct u.workspace_id) filter (where t.workspace_id is not null)
           from main.stg_usage_daily as u
           left join (
               select unnest(workspace_ids) as workspace_id
               from main.stg_stripe__customers where is_test
           ) as t using (workspace_id)
           where u.workspace_id not in (select workspace_id from main.int_stripe_workspace_map)
             and u.workspace_id not in (select workspace_id from main.int_reseller_workspace_map)"""
    ).fetchone()
    assert unmapped == (0, 6)
