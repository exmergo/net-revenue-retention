"""Phase 1 acceptance (#2): the planted findings hold on the ground truth, Oct 2026, +/- 1pt."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from pathlib import Path

import pytest

from choam_nrr.generator import generate
from choam_nrr.generator.policy import Spine
from choam_nrr.generator.simulate import generate_world

from .conftest import REPO

M = "2026-10"
TOL = 0.01


def test_headline_targets(truth):
    s = truth["series"][M]
    assert s["nrr"] == pytest.approx(1.17, abs=TOL)
    assert s["nrr_naive"] == pytest.approx(0.94, abs=TOL)
    assert s["nrr_committed"] == pytest.approx(1.04, abs=TOL)
    assert s["grr"] == pytest.approx(0.88, abs=TOL)


@pytest.mark.parametrize(
    "motion,target",
    [
        ("design_partner", 1.40),
        ("free_trial", 0.95),
        ("direct", 1.15),
        ("reseller", 1.05),
    ],
)
def test_motion_targets(truth, motion, target):
    assert truth["by_motion"][motion][M]["nrr"] == pytest.approx(target, abs=TOL)


def test_trials_churn_more_logos(truth):
    trial = truth["by_motion"]["free_trial"][M]["logo_retention"]
    others = [
        truth["by_motion"][m][M]["logo_retention"] for m in ("design_partner", "direct", "reseller")
    ]
    assert trial < min(others)


def test_arr_about_three_million(truth):
    arr = Decimal(truth["series"][M]["arr_reported_currency"])
    assert Decimal(2850000) <= arr <= Decimal(3150000)
    assert 250 <= len(truth["parents"]) <= 330


def test_bridge_steps_move_in_planted_direction(truth):
    steps = {row["view"]: row for row in truth["bridge"][M]}
    assert steps["naive"]["nrr"] == truth["series"][M]["nrr_naive"]
    assert steps["governed"]["nrr"] == truth["series"][M]["nrr"]
    assert steps["excl_test"]["delta_pts"] < 0
    for view in ("parent", "dunning", "manual", "usage", "reseller", "governed"):
        assert steps[view]["delta_pts"] > 0, view
    total = sum(row.get("delta_pts", 0) for row in truth["bridge"][M])
    assert total == pytest.approx(
        (steps["governed"]["nrr"] - steps["naive"]["nrr"]) * 100, abs=1e-3
    )


def test_grr_never_exceeds_nrr(truth):
    for month, s in truth["series"].items():
        assert s["grr"] <= s["nrr"], month


def test_hero_accounts(truth):
    heroes = {p["hero"]: (k, p) for k, p in truth["parents"].items() if p["hero"]}
    accounts = {a["parent_account_id"]: a for a in truth["accounts"][M]["eligible"]}
    ixian_id, ixian = heroes["ixian"]
    assert ixian["name"].startswith("Ixian Robotics")
    assert len(ixian["stripe_customers"]) == 4  # three self-serve + one enterprise
    assert accounts[ixian_id]["class"] == "expanding"
    tleilax_id, tleilax = heroes["tleilax"]
    assert tleilax["name"].startswith("Tleilax Biolabs")
    assert accounts[tleilax_id]["class"] == "churned"
    richese_id, richese = heroes["richese"]
    assert (richese["motion"], richese["channel"], richese["reseller"]) == (
        "reseller",
        "direct",
        "spacing",
    )
    assert accounts[richese_id]["class"] == "expanding"


def test_unmapped_reseller_lines_are_counted(truth):
    s = truth["series"][M]
    assert Decimal(s["unmapped_reseller_arr"]) > 0
    assert 0 < s["unmapped_reseller_share"] < 0.1
    assert truth["meta"]["planted"]["unmapped_reseller_names"] > 0
    assert any(k.startswith("UNMAPPED-") for k in truth["parents"])


def test_spine_rules_resolve_the_planted_mess():
    """The documented spine rules map every Stripe customer and reseller line as intended."""
    world = generate_world()
    spine = Spine(world)
    for c in world.customers:
        assert spine.parent_of_customer(c) == c.parent_key, c.id
    for ln in world.reseller_lines:
        assert spine.parent_of_reseller_name(ln.reseller, ln.raw_name) == ln.parent_key, ln.raw_name


def _digest(root: Path) -> dict[str, str]:
    out = {}
    for base in ("raw", "seeds", "tests/fixtures"):
        for f in sorted((root / base).rglob("*")):
            # seeds/_seeds.yml is the dbt seed config (Phase 3), not generator output
            if f.is_file() and f.name != ".gitkeep" and f.suffix != ".yml":
                out[str(f.relative_to(root))] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def test_two_runs_are_byte_identical(generated, tmp_path):
    generate(tmp_path)
    assert _digest(tmp_path) == _digest(generated)


def test_committed_files_match_a_fresh_run(generated):
    assert _digest(REPO) == _digest(generated), "run `choam-nrr generate` and commit the output"
