"""Phase 4 (#5): every `choam-nrr question` recipe's numbers equal truth.json.

Dogfooded on DuckDB: a fresh generator run is loaded and built through Dex in an isolated
workspace (`built`), held to `choam-nrr check` (`checked`), and each recipe is answered there,
reading governed metrics with `dex explore semantic query` and the documented ad-hoc reads with
`dex explore query`. The reference numbers come from the generator's independent implementation
of every policy (src/choam_nrr/generator/metrics.py), never from the warehouse.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from choam_nrr import lifecycle
from choam_nrr.cli import main
from choam_nrr.recipes import RECIPES, RecipeError, answer, render

MONTHS = ("2026-09", "2026-10")
HEADLINE = "2026-10"
RETENTION = (
    "nrr",
    "grr",
    "nrr_committed",
    "logo_retention",
    "eligible_parents",
    "retained_parents",
    "base_arr",
    "current_arr",
)
SCENARIO = (
    "nrr",
    "grr",
    "logo_retention",
    "eligible_parents",
    "retained_parents",
    "base_arr",
    "current_arr",
    "capped_arr",
)


@pytest.fixture(scope="module")
def ask(built, checked):
    assert checked["success"], checked
    cache: dict = {}

    def run(recipe: str, **kwargs) -> dict:
        key = (recipe, tuple(sorted(kwargs.items())))
        if key not in cache:
            cache[key] = answer(
                built["workspace"], recipe, warehouse=str(built["warehouse"]), **kwargs
            )
        return cache[key]

    return run


def pick(d: dict, keys) -> dict:
    return {k: d[k] for k in keys}


# ---------------------------------------------------------------- the envelope ------------


@pytest.mark.parametrize("recipe", list(RECIPES))
def test_every_recipe_returns_a_complete_envelope(ask, built, generated, recipe):
    env = ask(recipe, name="Ixian Robotics") if recipe == "account" else ask(recipe)
    assert set(env) >= {
        "recipe",
        "question",
        "period",
        "metrics",
        "coverage",
        "provenance",
        "sources",
        "result",
        "tables",
    }
    prov = env["provenance"]
    assert prov["ready"] is True
    assert prov["code_digest"] == lifecycle.code_digest(built["workspace"])
    assert prov["source_revision"] == lifecycle.source_revision(generated)
    assert prov["built_at"] and prov["checked_at"] and prov["dex_version"]
    assert env["sources"], "every answer cites its Dex calls"
    for source in env["sources"]:
        assert source["via"] in ("dex explore semantic query", "dex explore query")
        if source["via"] == "dex explore query":
            assert source["why"] and source["sql"].lower().startswith(("select", "with"))
        else:
            assert set(source["metrics"]) <= set(env["metrics"])
    if recipe != "status":
        assert env["period"]["month"] == HEADLINE
        assert env["period"]["base_month"] == "2025-10"
        assert env["metrics"], "every recipe but status reads governed metrics"
    text = render(env)
    assert all(t["title"] in text for t in env["tables"])
    json.dumps(env)  # the envelope is plain JSON


def test_recipes_refuse_to_answer_from_an_unchecked_build(built, monkeypatch):
    monkeypatch.setattr(lifecycle, "code_digest", lambda root: "sha256:changed")
    with pytest.raises(RecipeError, match="code changed since the last build"):
        answer(built["workspace"], "headline", warehouse=str(built["warehouse"]))
    # status still answers, and says why the others will not
    env = answer(built["workspace"], "status", warehouse=str(built["warehouse"]))
    assert env["result"]["ready"] is False and env["result"]["reasons"]


def test_unknown_recipe_and_out_of_range_month_are_refused(ask):
    with pytest.raises(RecipeError, match="unknown recipe"):
        ask("churn")
    with pytest.raises(RecipeError, match="needs twelve months"):
        ask("headline", month="2025-05")


# ---------------------------------------------------------------- headline ----------------


@pytest.mark.parametrize("month", MONTHS)
def test_headline_equals_truth(ask, truth, month):
    env = ask("headline", month=month)
    got, s = env["result"], truth["series"][month]
    for key in (
        "nrr",
        "grr",
        "nrr_committed",
        "nrr_naive",
        "nrr_reported_currency",
        "logo_retention",
        "arr",
        "arr_reported_currency",
        "eligible_parents",
        "retained_parents",
        "parent_accounts",
    ):
        assert got[key] == s[key], key
    assert (got["nrr_base_arr"], got["nrr_retained_arr"]) == (s["base_arr"], s["current_arr"])
    assert env["coverage"]["complete"] and len(got["trend"]) == 12
    for point in got["trend"]:
        t = truth["series"][point["month"]]
        assert pick(point, ("nrr", "grr", "nrr_committed", "nrr_naive", "logo_retention")) == (
            pick(t, ("nrr", "grr", "nrr_committed", "nrr_naive", "logo_retention"))
        )
        assert point["eligible_parents"] == t["eligible_parents"]


def test_headline_tells_the_story(ask):
    got = ask("headline")["result"]
    assert (round(got["nrr_naive"], 2), round(got["nrr"], 2)) == (0.94, 1.17)


# ---------------------------------------------------------------- bridge ------------------


@pytest.mark.parametrize("month", MONTHS)
def test_bridge_equals_truth(ask, truth, month):
    env = ask("bridge", month=month)
    steps, expected = env["result"]["steps"], truth["bridge"][month]
    assert [s["view"] for s in steps] == [e["view"] for e in expected]
    prev = None
    for got, exp in zip(steps, expected):
        assert (got["nrr"], got["base_arr"], got["current_arr"], got["eligible"]) == (
            exp["nrr"],
            exp["base_arr"],
            exp["current_arr"],
            exp["eligible"],
        )
        assert got["delta_pts"] == exp.get("delta_pts")
        if prev is not None:  # each step's $ effect: the change in current - base
            net = (Decimal(exp["current_arr"]) - Decimal(exp["base_arr"])) - (
                Decimal(prev["current_arr"]) - Decimal(prev["base_arr"])
            )
            assert Decimal(got["delta_net_arr"]) == net
        prev = exp
    assert env["coverage"]["ties_to_governed_metrics"] is True
    assert env["result"]["naive_nrr"] == truth["series"][month]["nrr_naive"]
    assert env["result"]["governed_nrr"] == truth["series"][month]["nrr"]


# ---------------------------------------------------------------- accounts ----------------


@pytest.mark.parametrize("month", MONTHS)
def test_accounts_equal_truth(ask, truth, month):
    got, exp = ask("accounts", month=month)["result"], truth["accounts"][month]
    assert got["eligible"] == exp["eligible"]
    assert {k: v["parents"] for k, v in got["classes"].items()} == exp["classes"]
    assert got["under_12_months"] == exp["under_12_months"]
    positive = [a for a in exp["eligible"] if Decimal(a["delta_arr"]) > 0]
    assert got["top_expanders"] == positive[:10]
    negative = sorted(
        (a for a in exp["eligible"] if Decimal(a["delta_arr"]) < 0),
        key=lambda a: (Decimal(a["delta_arr"]), a["parent_account_id"]),
    )
    assert got["top_detractors"] == negative[:10]
    # class contributions add up to NRR - 1
    total = sum(v["contribution_pts"] for v in got["classes"].values())
    assert total == pytest.approx((truth["series"][month]["nrr"] - 1) * 100, abs=1e-3)


def test_accounts_leaderboard_names_the_heroes(ask):
    got = ask("accounts", limit=3)["result"]
    assert got["top_expanders"][0]["name"] == "Ixian Robotics Inc."
    assert got["top_detractors"][0]["name"] == "Tleilax Biolabs Inc."
    assert len(got["top_expanders"]) == len(got["top_detractors"]) == 3


# ---------------------------------------------------------------- account <name> ----------


def test_account_ixian_equals_truth(ask, truth):
    env = ask("account", name="Ixian Robotics")
    got = env["result"]
    pid = got["parent_account_id"]
    parent = truth["parents"][pid]
    assert parent["hero"] == "ixian"
    assert pick(got, ("name", "motion", "channel", "reseller", "segment", "first_paid_month")) == (
        pick(parent, ("name", "motion", "channel", "reseller", "segment", "first_paid_month"))
    )
    assert [c["stripe_customer_id"] for c in got["stripe_customers"]] == parent["stripe_customers"]
    assert got["history"] == parent["months"]
    row = next(a for a in truth["accounts"][HEADLINE]["eligible"] if a["parent_account_id"] == pid)
    assert (got["class"], got["nrr"], got["base_arr"], got["current_arr"]) == (
        row["class"],
        row["ratio"],
        row["base_arr"],
        row["current_arr"],
    )
    assert got["nrr_scope"] == "headline"
    assert {s["revenue_source"] for s in got["sources"]} >= {"subscription", "usage_metering"}


def test_account_resolves_ids_and_refuses_ambiguity(ask, truth):
    reseller_parent = next(
        k for k, p in truth["parents"].items() if p["reseller"] and not k.startswith("UNMAPPED")
    )
    got = ask("account", name=reseller_parent)["result"]
    assert got["parent_account_id"] == reseller_parent
    assert got["history"] == truth["parents"][reseller_parent]["months"]
    assert sum(r["names"] for r in got["reseller_end_customer_names"]) >= 1
    with pytest.raises(RecipeError, match="no paying parent account"):
        ask("account", name="Bene Gesserit Holdings")
    with pytest.raises(RecipeError, match="matches"):
        ask("account", name="Inc")
    with pytest.raises(RecipeError, match="needs a parent account"):
        ask("account")


# ---------------------------------------------------------------- motions -----------------


@pytest.mark.parametrize("month", MONTHS)
def test_motions_equal_truth(ask, truth, month):
    got = ask("motions", month=month)["result"]
    assert list(got["by_motion"]) == ["design_partner", "free_trial", "direct", "reseller"]
    for motion, values in got["by_motion"].items():
        assert pick(values, RETENTION) == pick(truth["by_motion"][motion][month], RETENTION)


def test_motions_dp_free_months_at_list_price_equals_truth(ask, truth):
    env = ask("motions")
    assert env["coverage"]["scenario_engine_reproduces_governed"] is True
    series = env["result"]["dp_free_months_at_list_price"]
    assert [d["month"] for d in series] == env["period"]["trend"]
    for d in series:
        exp = truth["dp_free_months_at_list_price"][d["month"]]
        for scope in ("design_partner", "all"):
            assert pick(d[scope]["list_price"], SCENARIO) == pick(exp[scope], SCENARIO)
        governed = truth["by_motion"]["design_partner"][d["month"]]
        assert d["design_partner"]["governed"]["nrr"] == governed["nrr"]
        assert d["all"]["governed"]["nrr"] == truth["series"][d["month"]]["nrr"]
    # free months priced at list bring design partners into the base earlier
    first = series[0]["design_partner"]
    assert first["list_price"]["eligible_parents"] > first["governed"]["eligible_parents"]


# ---------------------------------------------------------------- resellers ---------------


@pytest.mark.parametrize("month", MONTHS)
def test_resellers_equal_truth(ask, truth, month):
    got = ask("resellers", month=month)["result"]
    expected = truth["resellers"]
    assert list(got["by_reseller"]) == ["fremen", "guild", "spacing"]
    for name, values in got["by_reseller"].items():
        assert pick(values, RETENTION) == pick(truth["by_reseller"][name][month], RETENTION)
        exp = expected["by_reseller"][name]["months"][month]
        assert values["currency"] == expected["by_reseller"][name]["currency"]
        for key in (
            "reseller_arr",
            "unmapped_arr",
            "unmapped_share",
            "statement_lines_t12m",
            "net_t12m",
            "gross_t12m",
            "margin_t12m",
            "margin_rate",
        ):
            assert values[key] == exp[key], (name, key)
    assert got["channel_moves"] == expected["channel_moves"]
    moved = expected["channel_moves_retention"][month]
    assert pick(got["channel_moves_retention"], RETENTION) == pick(moved, RETENTION)


def test_reseller_unmapped_arr_ties_to_the_series(ask, truth):
    env = ask("resellers")
    assert env["coverage"]["unmapped_arr"] == truth["series"][HEADLINE]["unmapped_reseller_arr"]
    assert env["coverage"]["net_only_statements"] == ["spacing"]


# ---------------------------------------------------------------- cohorts -----------------


@pytest.mark.parametrize("month", MONTHS)
def test_cohorts_equal_truth(ask, truth, month):
    got = ask("cohorts", month=month)["result"]["by_cohort"]
    assert list(got) == sorted(truth["by_cohort"])
    for cohort, values in got.items():
        assert pick(values, RETENTION) == pick(truth["by_cohort"][cohort][month], RETENTION)


# ---------------------------------------------------------------- sensitivity -------------


@pytest.mark.parametrize("month", MONTHS)
def test_sensitivity_equals_truth(ask, truth, month):
    env = ask("sensitivity", month=month)
    assert env["coverage"]["scenario_engine_reproduces_governed"] is True
    rows = {(r["policy"], r["variant"]): r for r in env["result"]["scenarios"]}
    series, sens = truth["series"][month], truth["sensitivity"][month]
    for policy in ("usage", "currency", "dunning"):
        governed = rows[(policy, "governed")]
        assert (governed["nrr"], governed["grr"]) == (series["nrr"], series["grr"])
        assert governed["delta_pts"] == 0
    for variant in ("usage_current_x12", "dunning_0d", "dunning_60d", "reported_currency"):
        (row,) = [r for r in env["result"]["scenarios"] if r["variant"] == variant]
        assert pick(row, SCENARIO) == pick(sens[variant], SCENARIO), variant
    reported = rows[("currency", "reported_currency")]
    assert reported["nrr"] == series["nrr_reported_currency"]
    assert reported["grr"] == series["grr_reported_currency"]


# ---------------------------------------------------------------- status ------------------


def test_status_reports_build_check_freshness_and_the_standing_violation(ask, truth):
    got = ask("status")["result"]
    assert got["ready"] is True
    assert got["calendar"]["last_month"] == truth["meta"]["last_complete_month"]
    assert got["build"]["success"] and got["build"]["failed"] == []
    assert got["build"]["verification"]["ran"] and not got["build"]["verification"]["blocking"]
    assert got["check"]["success"] and got["check"]["metrics_tested"] > 30
    violation = got["standing_violations"]["assert_unmapped_reseller_names"]
    assert violation["count"] == truth["meta"]["planted"]["unmapped_reseller_names"]
    assert sum(violation["by_reseller"].values()) == violation["count"]
    export = truth["meta"]["export_date"]
    fresh = got["freshness"]
    assert max(fresh.values()) <= export
    assert fresh["usage_metering"] < export and fresh["stripe_invoices"] < export
    assert {f"reseller_{r}" for r in ("fremen", "guild", "spacing")} <= set(fresh)


# ---------------------------------------------------------------- the CLI -----------------


def test_cli_prints_the_json_envelope_and_the_table(built, checked, truth, capsys):
    args = ["--root", str(built["workspace"]), "--warehouse", str(built["warehouse"])]
    assert main(["question", "headline", "--format", "json", *args]) == 0
    env = json.loads(capsys.readouterr().out)
    assert env["result"]["nrr"] == truth["series"][HEADLINE]["nrr"]
    assert main(["question", "account", "Ixian", "Robotics", *args]) == 0
    assert "Ixian Robotics Inc." in capsys.readouterr().out
    assert main(["question", "headline", "--month", "2024-12", *args]) == 2
    assert "needs twelve months" in capsys.readouterr().err
    assert main(["questions"]) == 0
    assert set(RECIPES) <= set(capsys.readouterr().out.split())


def test_withheld_names_keep_every_number(ask):
    named, withheld = ask("accounts"), ask("accounts", withhold_names=True)
    assert withheld["provenance"]["names_withheld"] is True
    for a, b in zip(named["result"]["eligible"], withheld["result"]["eligible"]):
        assert b["name"] == f"[withheld] {a['parent_account_id']}"
        assert {k: v for k, v in a.items() if k != "name"} == {
            k: v for k, v in b.items() if k != "name"
        }
    text = render(withheld)
    assert "Ixian" not in text and "Tleilax" not in text
    moves = ask("resellers", withhold_names=True)["result"]["channel_moves"]
    assert all(m["name"].startswith("[withheld] ") for m in moves)
