"""The human view of `choam-nrr drift`: a summary in, the story a reader can follow out."""

from __future__ import annotations

from choam_nrr.drift import render_summary

HEADLINE = {
    "month": "2026-10",
    "nrr": 1.17,
    "nrr_committed": 1.039999,
    "grr": 0.878775,
    "nrr_naive": 0.939979,
    "logo_retention": 0.865385,
    "eligible_parents": 208,
    "parent_accounts": 236,
    "arr": "3124803.69",
    "arr_reported_currency": "3091690.56",
}


def summary(resolution: bool) -> dict:
    out = {
        "month": "2026-11",
        "warehouse": ".data/drift-2026-11/warehouse/analytics.duckdb",
        "findings": 12,
        "planted_reported": ["schema", "semantic", "spine", "volume"],
        "missing": [],
        "unexplained": [],
        "consequences": [],
        "recurring": ["a", "b", "c"],
        "standing": ["d", "e", "f", "g", "h"],
        "reconcile": {"plan_id": None, "mechanical_count": 0, "advisory_count": 12},
        "held": True,
    }
    if resolution:
        landed = {**HEADLINE, "nrr": 1.198996, "parent_accounts": 234, "arr": "3125312.21"}
        reviewed = {**HEADLINE, "nrr": 1.170141, "arr": "3125312.21"}
        out["resolution"] = {
            "reviews": {},
            "landed": {"success": True, "coverage_warnings": {"x": 2, "y": 12}, "headline": landed},
            "reviewed": {"success": True, "coverage_warnings": {}, "headline": reviewed},
            "baseline_headline": HEADLINE,
            "closed_months": {
                "closed": ["2024-06", "2026-09"],
                "moved": [],
                "unchanged": True,
                "open_at_landing": {
                    "2026-10": {
                        "baseline": {"arr": "3124803.69"},
                        "reviewed": {"arr": "3125312.21"},
                    }
                },
            },
        }
    return out


def test_resolve_prints_october_published_landed_and_reviewed():
    text = render_summary(summary(resolution=True))
    nrr = next(line for line in text.splitlines() if line.startswith("NRR "))
    assert nrr.split()[1:] == ["117.0%", "119.9%", "117.0%"]
    warnings = next(line for line in text.splitlines() if line.startswith("Build warnings"))
    assert warnings.split()[-3:] == ["-", "2", "0"]
    assert "Closed months 2024-06..2026-09: unchanged, to the cent." in text
    assert "(+$508.52)" in text
    assert "schema, semantic, spine, volume" in text
    assert "Held: yes." in text


def test_without_resolve_points_to_it():
    text = render_summary(summary(resolution=False))
    assert "before and after" not in text
    assert "Add --resolve" in text
