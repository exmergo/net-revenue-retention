"""Reviewed seeds: account overrides, the plan catalogue, the reviewed parent companies and the
reviewed acquisitions."""

from __future__ import annotations

from pathlib import Path

from . import clock
from . import config as C
from .io import write_csv
from .model import World
from .simulate import rng_for

ACQUISITION_COLUMNS = [
    "hubspot_company_id",
    "acquirer_company_id",
    "acquired_at",
    "reviewed_by",
    "reviewed_at",
]


def render(world: World, root: Path, seed: int) -> dict[str, int]:
    rng = rng_for(seed, "render-seeds")
    reviewers = ["revops@choam.ai", "finance@choam.ai"]
    rows = []
    for o in sorted(world.overrides, key=lambda o: (o["source"], o["source_key"])):
        reviewed = clock.first_day(rng.randint(6, clock.N_MONTHS - 1)).isoformat()
        rows.append(
            [
                o["source"],
                o["source_key"],
                o["hubspot_company_id"],
                o["reason"],
                rng.choice(reviewers),
                reviewed,
            ]
        )
    n = write_csv(
        root / "seeds" / "account_overrides.csv",
        ["source", "source_key", "hubspot_company_id", "reason", "reviewed_by", "reviewed_at"],
        rows,
    )
    cat = []
    for p in sorted(world.prices, key=lambda p: p.id):
        cat.append(
            [
                p.id,
                p.tier,
                p.component,
                p.interval or "",
                p.currency,
                p.unit_amount,
                C.INCLUDED_CREDITS[p.tier] if p.component == "platform" else "",
                p.unit_amount if p.component == "overage" else "",
            ]
        )
    m = write_csv(
        root / "seeds" / "plan_catalog.csv",
        [
            "price_id",
            "tier",
            "component",
            "billing_interval",
            "currency",
            "unit_amount",
            "included_credits_per_month",
            "overage_per_1k_credits",
        ],
        cat,
    )
    # The corporate groups finance reviewed for the published numbers: every HubSpot company
    # that is another company's parent at export. A parent not listed here is a hierarchy
    # nobody reviewed yet (Phase 5, #6: a re-parent restates history).
    children: dict[int, int] = {}
    for c in world.companies:
        if c.parent_id is not None:
            children[c.parent_id] = children.get(c.parent_id, 0) + 1
    rng = rng_for(seed, "render-seeds-parents")
    k = write_csv(
        root / "seeds" / "reviewed_parent_companies.csv",
        ["hubspot_company_id", "child_companies", "reviewed_by", "reviewed_at"],
        [
            [
                pid,
                n_children,
                rng.choice(["revops", "finance"]),
                clock.first_day(clock.N_MONTHS - 1).isoformat(),
            ]
            for pid, n_children in sorted(children.items())
        ],
    )
    # The acquisitions finance reviewed (#19, locked on #1): none by October 2026. The November
    # review that closes #13 adds the first two (``generator.drift.apply_reviews``).
    a = write_csv(root / "seeds" / "reviewed_acquisitions.csv", ACQUISITION_COLUMNS, [])
    return {
        "seed_account_overrides": n,
        "seed_plan_catalog": m,
        "seed_reviewed_acquisitions": a,
        "seed_reviewed_parent_companies": k,
    }
