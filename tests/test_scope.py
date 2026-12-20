"""Phase 2 acceptance (#3): the Dex session replays, its evidence is committed, nothing leaks.

Dogfood on DuckDB: a fresh generator run is loaded into a real warehouse file, the whole Dex
session runs against it through the ``dex`` CLI, and every probe is also run directly on DuckDB.
"""

from __future__ import annotations

import json
import shutil

import duckdb
import pytest

from choam_nrr.load import load
from choam_nrr.scope.probes import GROUPS, SPINE, all_probes
from choam_nrr.scope.session import (
    MARK_BEGIN,
    MARK_END,
    POLICY_PII,
    VALUE_FIELDS,
    manifest,
    normalized,
    query_results,
    render_measurements,
    run_session,
)

from .conftest import REPO

REVIEW = REPO / ".dex" / "review"
# Raw sources added after the Phase 2 session, which the replay leaves out: the session's
# evidence records what it scoped then (BR-12's reseller workspace register, docs/requests/016).
LATER_SOURCES = ("reseller_workspaces",)
DOCS = [
    REPO / "docs" / "data-quality.md",
    REPO / "docs" / "requests" / "000-scope-nrr.md",
    REVIEW / "README.md",
]


@pytest.fixture(scope="module")
def scoped(generated):
    for name in ("dbt_project.yml", "profiles.yml"):
        shutil.copy(REPO / name, generated / name)
    db = generated / "warehouse" / "analytics.duckdb"
    load(generated, str(db))
    with duckdb.connect(str(db)) as c:
        for table in LATER_SOURCES:
            c.execute(f"DROP TABLE raw.{table}")
    plan = run_session(generated, str(db))
    con = duckdb.connect(str(db), read_only=True)
    con.execute("SET TimeZone = 'UTC'")
    yield plan, con
    con.close()


@pytest.fixture(scope="module")
def plan(scoped):
    return scoped[0]


@pytest.fixture(scope="module")
def con(scoped):
    return scoped[1]


@pytest.fixture(scope="module")
def measured(plan) -> dict[str, dict]:
    """probe name -> {"columns": [...], "rows": [...]} from the fresh Dex session."""
    out = {}
    for step in plan:
        if step.group is None:
            continue
        for probe, result in zip(step.group.probes, query_results(step.envelope), strict=True):
            out[probe.name] = {"columns": result["columns"], "rows": result["cells"]}
    return out


def one(measured, probe: str) -> dict:
    m = measured[probe]
    assert len(m["rows"]) == 1, probe
    return dict(zip(m["columns"], m["rows"][0], strict=True))


def test_every_envelope_is_ok_and_no_statement_is_refused(plan):
    for step in plan:
        assert step.envelope["status"] == "ok", (step.stem, step.envelope.get("errors"))
        if step.group is not None:
            results = query_results(step.envelope)
            assert len(results) == len(step.group.probes)
            assert all(r["status"] == "ok" for r in results), step.stem


def test_inventory_and_profiles_cover_every_raw_and_seed_table(plan, truth):
    inventory = next(s for s in plan if s.stem.endswith("-inventory")).envelope["data"]
    names = {o["identifier"].split(".", 1)[1] for o in inventory["objects"]}
    expected = {
        f"raw.{t}"
        for t in truth["meta"]["row_counts"]
        if not t.startswith("seed_") and t not in LATER_SOURCES
    }
    expected |= {"seeds.account_overrides", "seeds.plan_catalog"}
    assert names == expected
    profiled = {
        ds["identifier"].split(".", 1)[1]
        for s in plan
        if "-profile-" in s.stem
        for ds in s.envelope["data"]["datasets"]
    }
    assert profiled == expected


def test_committed_evidence_equals_a_fresh_session(plan):
    for step in plan:
        committed = json.loads((REVIEW / f"{step.stem}.json").read_text())
        assert normalized(committed) == normalized(step.envelope), step.stem
    committed = json.loads((REVIEW / "scope-manifest.json").read_text())
    assert committed == manifest(plan)


def test_data_quality_doc_carries_the_fresh_measurements(plan):
    doc = (REPO / "docs" / "data-quality.md").read_text()
    block = doc[doc.index(MARK_BEGIN) : doc.index(MARK_END) + len(MARK_END)]
    assert block == render_measurements(plan)


def test_probes_through_dex_equal_probes_on_duckdb(con, measured):
    for _, probe in all_probes():
        direct = [list(r) for r in con.execute(probe.sql).fetchall()]
        assert json.loads(json.dumps(direct, default=str)) == measured[probe.name]["rows"], (
            probe.name
        )


def test_dex_infers_no_join_so_every_join_is_probed(plan):
    rel = next(s for s in plan if s.stem.endswith("-relationships")).envelope["data"]
    assert rel["relationships"] == []
    assert any("overlap sweep proposed 0 join" in n for n in rel["notes"])


def test_probes_measure_the_planted_mess(measured, truth):
    planted = truth["meta"]["planted"]
    spine = one(measured, "spine_rule_coverage")
    assert spine["unresolved"] == 0
    assert spine["by_override"] == planted["overrides_by_source"]["stripe_customer"]
    tests = one(measured, "test_account_share")
    assert tests["test_customers"] == planted["test_customers"]
    assert spine["customers"] == tests["customers"] - tests["test_customers"]
    assert one(measured, "metadata_key_orphans")["orphan_metadata_key"] == 0
    dup = one(measured, "duplicate_customers")
    assert (
        dup["companies_with_multiple_customers"]
        == planted["companies_with_multiple_stripe_customers"]
    )
    paying = one(measured, "paying_customers")
    assert paying["paying_parents"] == sum(
        1 for p in truth["parents"].values() if p["stripe_customers"]
    )
    hs = one(measured, "hubspot_duplicate_records")
    assert hs["folded_by_override"] == planted["hubspot_duplicate_companies"]
    assert hs["records_sharing_name"] == 2 * planted["hubspot_duplicate_companies"]
    assert one(measured, "hubspot_chain_depth")["chain_deeper_than_walk"] == 0
    assert one(measured, "workspace_list_width")["max_workspaces_per_customer"] <= 4
    assert one(measured, "workspace_fanout")["workspaces_on_several_customers"] == 0
    late = one(measured, "usage_late_rows")
    assert late["late_rows"] > 0 and late["early_rows"] == 0
    assert one(measured, "usage_grain")["duplicate_rows"] == 0
    names = [
        dict(zip(measured["reseller_name_mapping"]["columns"], r, strict=True))
        for r in measured["reseller_name_mapping"]["rows"]
    ]
    assert sum(n["unmapped"] for n in names) == planted["unmapped_reseller_names"]
    assert (
        sum(n["by_override"] for n in names) == planted["overrides_by_source"]["reseller_customer"]
    )
    restated = sorted({r[0] for r in measured["reseller_restatements"]["rows"]})
    assert restated == planted["restated_reseller_periods"]
    grain = measured["reseller_grain"]["rows"]
    assert all(lines == keys for _, lines, keys in grain)
    manual = one(measured, "manual_invoices")
    assert manual["void_lines"] == planted["void_manual_invoices"]
    assert manual["manual_lines"] - manual["void_lines"] == planted["manual_invoices"]
    assert one(measured, "dunning_gaps")["dunning_gaps"] == planted["dunning_gaps"]
    assert set(one(measured, "stripe_internal_keys").values()) == {0}
    assert set(one(measured, "currency_consistency").values()) == {0}
    overrides = {r[0]: r[1] for r in measured["override_targets"]["rows"]}
    assert overrides == planted["overrides_by_source"]
    assert all(r[2:] == [0, 0, 0] for r in measured["override_targets"]["rows"])
    fx = measured["fx_coverage"]
    for row in fx["rows"]:
        r = dict(zip(fx["columns"], row, strict=True))
        assert r["calendar_days"] == r["calendar_span_days"]  # the calendar has no hole
        assert r["weekend_rates"] == 0


def test_probe_spine_agrees_with_truth_for_every_customer(con, truth):
    got = dict(con.execute(SPINE + " SELECT id, CAST(parent AS VARCHAR) FROM spine").fetchall())
    expected = {c: pid for pid, p in truth["parents"].items() for c in p["stripe_customers"]}
    assert {c: got.get(c) for c in expected} == expected


def _pii_columns(plan) -> dict[str, set[str]]:
    cols: dict[str, set[str]] = {k: set(v) for k, v in POLICY_PII.items()}
    for step in plan:
        if "-profile-" not in step.stem:
            continue
        for ds in step.envelope["data"]["datasets"]:
            for c in ds["columns"]:
                if c.get("pii"):
                    cols.setdefault(ds["identifier"], set()).add(c["name"])
    return cols


def test_policy_pii_columns_are_withheld_and_not_flagged_by_dex(plan):
    seen = set()
    for step in plan:
        if "-profile-" not in step.stem:
            continue
        for ds in step.envelope["data"]["datasets"]:
            for c in ds["columns"]:
                if c["name"] in POLICY_PII.get(ds["identifier"], ()):
                    seen.add((ds["identifier"], c["name"]))
                    assert not c.get("pii"), "Dex flags it now: drop it from POLICY_PII"
                    assert c["pii_policy"] == "withheld"
                    assert all(c.get(k) is None for k in VALUE_FIELDS)
    assert seen == {(t, c) for t, cs in POLICY_PII.items() for c in cs}


def test_no_pii_value_reaches_the_evidence_or_the_docs(plan, con):
    texts = {p.name: p.read_text() for p in sorted(REVIEW.glob("*.json"))}
    texts.update({p.name: p.read_text() for p in DOCS})
    texts["fresh session"] = "".join(json.dumps(s.envelope, ensure_ascii=False) for s in plan)
    checked = 0
    for ident, columns in _pii_columns(plan).items():
        table = ident.split(".", 1)[1]
        for col in sorted(columns):
            values = {
                str(v)
                for (v,) in con.execute(
                    f'SELECT DISTINCT "{col}" FROM {table} WHERE "{col}" IS NOT NULL'
                ).fetchall()
                if len(str(v).strip()) >= 4
            }
            checked += len(values)
            for name, text in texts.items():
                leaked = sorted(v for v in values if v in text or json.dumps(v)[1:-1] in text)
                assert not leaked, f"{ident}.{col} value in {name}"
    assert checked > 700


def test_probes_are_aggregates_named_once():
    names = [p.name for _, p in all_probes()]
    assert len(names) == len(set(names))
    assert len({g.slug for g in GROUPS}) == len(GROUPS)
