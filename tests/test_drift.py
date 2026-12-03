"""Phase 5 (#6): the drift baseline and the November drift story, replayed in isolation.

Dogfood on DuckDB: a fresh generator run, the repository's dbt project copied into a workspace,
built through ``dex transform build --verify``, measured and pinned with ``dex maintain
snapshot``; then November lands (``generate --drift 2026-11``) over a copy of that warehouse and
``dex maintain check`` / ``reconcile`` are held to the four planted drifts. The project is the
reconciled one (docs/requests/012-november-reconcile.md), so the November build succeeds.

Then the decisions escalated as #13 are closed (#19, docs/requests/014-november-decisions.md):
the month builds as landed, finance's review lands in the seeds, and it builds again. Every month
that had closed before November landed must read exactly as the October baseline does.
"""

from __future__ import annotations

import json
import shutil

import duckdb
import pytest

from choam_nrr import drift
from choam_nrr.build import build, workspace
from choam_nrr.generator.drift import apply_drift, apply_reviews
from choam_nrr.lifecycle import check as lifecycle_check

from .conftest import REPO

DRIFTS = {"schema", "semantic", "spine", "volume"}


@pytest.fixture(scope="module")
def story(generated, tmp_path_factory) -> dict:
    ws = tmp_path_factory.mktemp("drift-ws")
    db = ws / "warehouse" / "analytics.duckdb"
    workspace(REPO, ws, db)
    october = build(ws, str(db), raw_root=generated)
    assert october["success"], october
    baseline = drift.baseline(ws, db)
    checked = lifecycle_check(ws, str(db))
    manifest, nov_db = drift.land(generated, ws / "nov", db)
    envelope, classified = drift.check(ws, nov_db)
    proposals = drift.reconcile(ws, nov_db)
    # The November builds run where the warehouse is: workspaces whose Dex config and dbt
    # profile both point at it (dex refuses a build where they disagree). First as landed, then
    # after finance's review of the decided findings (#13).
    resolved = drift.resolve(REPO, ws / "nov", nov_db, tmp_path_factory.mktemp("drift-nov-ws"))
    november, reviewed = resolved["landed"], resolved["reviewed"]
    accepted = drift.baseline(resolved["workspace"], nov_db) if reviewed["success"] else None
    return {
        "workspace": ws,
        "october": october,
        "baseline": baseline,
        "lifecycle_check": checked,
        "manifest": manifest,
        "nov_db": nov_db,
        "check": envelope,
        "classified": classified,
        "reconcile": proposals,
        "november": november,
        "reviews": resolved["reviews"],
        "reviewed": reviewed,
        "closed_months": drift.closed_months(db, nov_db),
        "accepted": accepted,
    }


# --- baseline ------------------------------------------------------------------------------


def test_baseline_check_reports_only_the_standing_findings(story):
    found = drift.classify(story["baseline"]["check"]["data"]["findings"])
    assert found["unexplained"] == []
    assert not found["planted"] and not found["consequences"] and not found["recurring"]
    assert len(found["standing"]) == len(drift.STANDING)


def test_baseline_verify_and_the_choam_nrr_check_hold(story):
    verify = story["baseline"]["verify"]["data"]["findings"]
    assert not [f for f in verify if f["severity"] in ("high", "critical", "error")]
    checked = story["lifecycle_check"]
    assert checked["success"], checked["problems"]
    assert checked["drift"]["ran"] and checked["drift"]["blocking"] == []
    assert len(checked["drift"]["standing"]) == len(drift.STANDING)


def test_baseline_measures_the_two_coverage_contracts(story):
    rels = story["baseline"]["relationships"]["data"]["relationships"]
    measured = {
        (
            r["from_dataset"].split(".", 1)[1],
            r["from_columns"][0],
            r["to_dataset"].split(".", 1)[1],
        ): r["orphan_fraction"]
        for r in rels
        if r.get("kind") == "declared" and r.get("verified")
    }
    assert (
        measured[("main.stg_stripe__subscription_items", "price_id", "main.stg_plan_catalog")] == 0
    )
    hierarchy = (
        "main.stg_hubspot__companies",
        "parent_company_id",
        "main.reviewed_parent_companies",
    )
    assert measured[hierarchy] == 0


def test_snapshot_withholds_policy_personal_data(story):
    snap = json.loads((story["workspace"] / ".dex" / "snapshot.json").read_text())
    seen = set()
    for ds in snap["warehouse"]["datasets"]:
        for col in ds["columns"]:
            if col["name"] in drift.SNAPSHOT_POLICY_PII.get(ds["identifier"], ()):
                seen.add((ds["identifier"], col["name"]))
                assert col["pii_policy"] == "withheld"
                assert col["value_domain"] is None and col["min_value"] is None
    assert ("analytics.main.account_overrides", "reviewed_by") in seen


# --- November ------------------------------------------------------------------------------


def test_check_reports_every_planted_drift_and_nothing_unexplained(story):
    found = story["classified"]
    assert found["missing"] == []
    assert found["unexplained"] == []
    assert {v["drift"] for v in found["planted"].values()} == DRIFTS
    # The project is reconciled: no downstream break is left to report.
    assert found["consequences"] == {}
    assert len(found["standing"]) == len(drift.STANDING)


def test_each_planted_finding_measures_its_drift(story):
    by_key = {drift.finding_key(f): f for f in story["check"]["data"]["findings"]}
    fremen = by_key[("schema", "column_added", "raw.reseller_fremen", "Kunde")]
    assert fremen["severity"] == "low"
    for key in (
        ("grain", "join_orphans_increased", "main.stg_stripe__subscription_items", "price_id"),
        ("grain", "join_orphans_increased", "main.stg_hubspot__companies", "parent_company_id"),
    ):
        data = by_key[key]["data"]
        assert data["orphan_fraction_before"] == 0 < data["orphan_fraction_after"]
    usage = by_key[("volume", "row_count_changed", "raw.usage_daily", None)]["data"]
    volume = story["manifest"]["volume"]
    assert usage["row_count_after"] - usage["row_count_before"] == (
        volume["november_rows"]
        + volume["september_redelivered_rows"]
        + volume["september_dropped_days_backfilled"]
    )
    assert usage["change_fraction"] >= 0.10


def test_reconcile_proposes_no_mechanical_edit(story):
    data = story["reconcile"]["data"]
    assert data["mechanical_count"] == 0
    codes = {p["finding_code"] for p in data["proposals"]}
    assert {"column_added", "join_orphans_increased", "row_count_changed"} <= codes


def test_reconciled_project_builds_november_and_warns_on_both_contracts(story):
    nov = story["november"]
    assert nov["success"], nov
    # The two coverage contracts warn, one failing row per uncatalogued item and per company
    # under an unreviewed parent; nothing else warns but the Standing Violation.
    assert sorted(nov["other_warnings"].values()) == sorted(
        [
            len(story["manifest"]["semantic"]["agent_seat_items"]),
            len(story["manifest"]["spine"]["reparented"]),
        ]
    )
    assert nov["standing_violations"] == {"assert_unmapped_reseller_names": 4}


def test_review_closes_both_coverage_contracts(story):
    reviewed = story["reviewed"]
    assert reviewed["success"], reviewed
    assert reviewed["other_warnings"] == {}
    assert reviewed["standing_violations"] == {"assert_unmapped_reseller_names": 4}
    manifest = story["manifest"]
    assert sorted(story["reviews"]["catalogued_prices"]) == sorted(
        manifest["semantic"]["agent_seat_prices"].values()
    )
    assert {a["hubspot_company_id"] for a in story["reviews"]["acquisitions"]} == {
        m["hubspot_company_id"] for m in manifest["spine"]["reparented"]
    }


def test_review_keeps_every_closed_month_to_the_cent(story):
    closed = story["closed_months"]
    assert closed["unchanged"], closed["moved"]
    assert closed["closed"] == ["2024-06", "2026-09"]
    # October was still open when November landed (it closes at the end of 7 November): it
    # takes its own late rows, delivered on time, and nothing else. Its base is unchanged.
    october = closed["open_at_landing"]["2026-10"]
    assert october["reviewed"]["base"] == october["baseline"]["base"]
    oct_head, rev_head = story["october"]["headline"], story["reviewed"]["headline"]
    for key in ("nrr_committed", "grr", "eligible_parents", "parent_accounts", "nrr_naive"):
        assert rev_head[key] == oct_head[key], key
    assert round(rev_head["nrr"], 3) == round(oct_head["nrr"], 3)


def test_new_baseline_accepted_after_review_checks_clean(story):
    accepted = story["accepted"]
    assert accepted is not None
    found = drift.classify(accepted["check"]["data"]["findings"])
    assert found["unexplained"] == [] and not found["planted"] and not found["recurring"]
    # Two acquisitions are reviewed now, so their seed and model are no longer empty.
    assert len(found["standing"]) == len(drift.STANDING) - len(drift.STANDING_UNTIL_ACQUISITION)
    rels = accepted["relationships"]["data"]["relationships"]
    orphaned = {
        r["from_dataset"].split(".", 1)[1]: r["orphan_fraction"]
        for r in rels
        if r.get("kind") == "declared" and (r.get("orphan_fraction") or 0) > 0
    }
    # The decisions are made and the review is in: no coverage contract carries an orphan.
    assert orphaned == {}


@pytest.fixture(scope="module")
def nov(story):
    with duckdb.connect(str(story["nov_db"]), read_only=True) as con:
        yield con


def test_fremen_november_statement_parses_like_october(nov):
    rows = nov.execute(
        """
        select strftime(period_month, '%Y-%m'), count(*), count(end_customer_name),
               sum(gross_minor), sum(net_minor)
        from main.stg_reseller__fremen
        where period_month >= date '2026-10-01'
        group by 1 order by 1
        """
    ).fetchall()
    (oct_, n_oct, named_oct, gross_oct, net_oct), (nov_, n_nov, named_nov, gross_nov, net_nov) = (
        rows
    )
    assert (oct_, nov_) == ("2026-10", "2026-11")
    assert n_oct == named_oct == n_nov == named_nov
    assert (gross_nov, net_nov) == (gross_oct, net_oct)


def test_closed_september_is_frozen_and_its_backfill_booked_in_november(nov, story):
    dupes = nov.execute(
        """
        select count(*) from (
            select workspace_id, event_date, credit_type, booked_month from main.stg_usage_daily
            group by all having count(*) > 1)
        """
    ).fetchone()[0]
    assert dupes == 0
    volume = story["manifest"]["volume"]
    rows = {
        str(booked): (n, credits)
        for booked, n, credits in nov.execute(
            """
            select booked_month, count(*), sum(credits) from main.stg_usage_daily
            where event_date between date '2026-09-01' and date '2026-09-30'
            group by 1
            """
        ).fetchall()
    }
    # The identical re-delivery leaves no row; the days the pipeline dropped land after
    # September closed (7 October), so they count in November, the month they arrived.
    raw_sep = nov.execute(
        "select count(*) from raw.usage_daily where event_date like '2026-09-%'"
    ).fetchone()[0]
    assert (
        rows["2026-09-01"][0]
        == raw_sep
        - volume["september_redelivered_rows"]
        - (volume["september_dropped_days_backfilled"])
    )
    assert rows["2026-11-01"] == (
        volume["september_dropped_days_backfilled"],
        volume["september_backfilled_credits"],
    )


def test_unreviewed_reparents_restate_october_until_reviewed(story, truth):
    oct_head, nov_head = story["october"]["headline"], story["november"]["headline"]
    assert oct_head["month"] == nov_head["month"] == "2026-10"
    assert oct_head["nrr"] == truth["series"]["2026-10"]["nrr"]
    # As landed, the two re-parents are not reviewed, so the locked spine rule folds two new
    # logos into base parents: expansion. September's backfill no longer moves anything.
    assert nov_head["nrr"] > oct_head["nrr"]
    assert nov_head["nrr_committed"] > oct_head["nrr_committed"]
    assert nov_head["eligible_parents"] == oct_head["eligible_parents"]
    assert nov_head["parent_accounts"] == oct_head["parent_accounts"] - len(
        story["manifest"]["spine"]["reparented"]
    )


# --- the generator -------------------------------------------------------------------------


def test_drift_overlay_is_deterministic(generated, tmp_path):
    trees = []
    for name in ("a", "b"):
        tree = tmp_path / name
        for rel in ("raw", "seeds", "tests/fixtures"):
            shutil.copytree(generated / rel, tree / rel)
        apply_drift(tree)
        trees.append(tree)
    files = sorted(p.relative_to(trees[0]) for p in trees[0].rglob("*") if p.is_file())
    assert files == sorted(p.relative_to(trees[1]) for p in trees[1].rglob("*") if p.is_file())
    for rel in files:
        assert (trees[0] / rel).read_bytes() == (trees[1] / rel).read_bytes(), rel


def test_acquisitions_older_than_a_year_count_like_a_restatement(story, generated, tmp_path):
    """The rollup itself, which no month of the calendar reaches: dated 1 June 2025, the same two
    acquisitions are over 12 months old in October 2026, so each company counts under its
    acquirer on both sides of that month's NRR, exactly as the unreviewed restatement does."""
    tree = tmp_path / "tree"
    _, db = drift.land(generated, tree, story["workspace"] / "warehouse" / "analytics.duckdb")
    apply_reviews(tree, acquired_at="2025-06-01")
    ws = workspace(REPO, tmp_path / "ws", db)
    for name in drift.REVIEWED_SEEDS:
        shutil.copy2(tree / "seeds" / f"{name}.csv", ws / "seeds" / f"{name}.csv")
    what_if = build(ws, str(db), load_raw=False)
    assert what_if["success"], what_if
    assert what_if["other_warnings"] == {}
    assert what_if["headline"] == story["november"]["headline"]


def test_drift_overlay_refuses_twice_and_unknown_months(generated, tmp_path):
    tree = tmp_path / "t"
    for rel in ("raw", "seeds", "tests/fixtures"):
        shutil.copytree(generated / rel, tree / rel)
    with pytest.raises(ValueError):
        apply_drift(tree, "2026-12")
    apply_drift(tree)
    with pytest.raises(FileExistsError):
        apply_drift(tree)
    apply_reviews(tree)
    with pytest.raises(FileExistsError):
        apply_reviews(tree)


# --- the committed baseline ----------------------------------------------------------------


def test_committed_snapshot_is_sanitized_and_portable():
    text = (REPO / ".dex" / "snapshot.json").read_text()
    assert "/Users/" not in text and "/private/" not in text and "/home/" not in text
    snap = json.loads(text)
    for ds in snap["warehouse"]["datasets"]:
        for col in ds["columns"]:
            if col["name"] in drift.SNAPSHOT_POLICY_PII.get(ds["identifier"], ()):
                assert col.get("pii_policy") == "withheld"
