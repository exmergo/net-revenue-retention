"""``choam-nrr generate``: CHOAM AI's ground truth and the messy raw sources projected from it."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import clock
from . import config as C
from .metrics import build_truth
from .render_design_partners import render as render_design_partners
from .render_fx import render as render_fx
from .render_hubspot import render as render_hubspot
from .render_resellers import render as render_resellers
from .render_seeds import render as render_seeds
from .render_stripe import render as render_stripe
from .render_usage import render as render_usage
from .simulate import Builder, Knobs, make_plan

RENDERERS = (
    render_stripe,
    render_hubspot,
    render_resellers,
    render_design_partners,
    render_usage,
    render_fx,
    render_seeds,
)
OWNED = ("raw/stripe", "raw/hubspot", "raw/resellers", "raw/design_partners", "raw/usage", "raw/fx")


def planted(world) -> dict:
    """Counts of the planted mess, for Phase 2 to measure against."""
    from .policy import Spine, dunning_carries, is_test_email

    spine = Spine(world)
    subs = {}
    for s in world.subscriptions:
        subs.setdefault(s.customer_id, []).append(s)
    by_company = {}
    for c in world.customers:
        cid = spine.company_of_customer(c)
        if cid is not None:
            by_company.setdefault(cid, []).append(c.id)
    unmapped = sorted(
        {
            (ln.reseller, ln.raw_name)
            for ln in world.reseller_lines
            if spine.parent_of_reseller_name(ln.reseller, ln.raw_name).startswith("UNMAPPED-")
        }
    )
    return {
        "test_customers": sum(1 for c in world.customers if is_test_email(c.email)),
        "companies_with_multiple_stripe_customers": sum(
            1 for v in by_company.values() if len(v) > 1
        ),
        "dunning_gaps": sum(len(dunning_carries(v)) for v in subs.values()),
        "manual_invoices": sum(1 for m in world.manual_lines if m.status != "void"),
        "void_manual_invoices": sum(1 for m in world.manual_lines if m.status == "void"),
        "overrides_by_source": {
            s: sum(1 for o in world.overrides if o["source"] == s)
            for s in sorted({o["source"] for o in world.overrides})
        },
        "unmapped_reseller_names": len(unmapped),
        "restated_reseller_periods": sorted(
            {clock.label(ln.period) for ln in world.reseller_lines if ln.version > 1}
        ),
        "hubspot_duplicate_companies": sum(1 for c in world.companies if c.dup_of is not None),
    }


def generate(root: Path, seed: int = C.SEED) -> dict:
    """Write raw/, seeds/ and tests/fixtures/truth.json under ``root``; return the truth."""
    root = Path(root)
    for rel in OWNED:
        shutil.rmtree(root / rel, ignore_errors=True)
    plan = make_plan(seed)
    world = Builder(plan, Knobs()).build()
    counts: dict[str, int] = {}
    for render in RENDERERS:
        counts.update(render(world, root, seed))
    truth = build_truth(world)
    truth = {
        "meta": {
            "generator_version": C.GENERATOR_VERSION,
            "seed": seed,
            "first_month": clock.label(0),
            "last_complete_month": clock.label(clock.N_MONTHS - 1),
            "headline_month": clock.label(clock.HEADLINE),
            "export_date": clock.EXPORT_DATE.isoformat(),
            "currency": "usd",
            "row_counts": dict(sorted(counts.items())),
            "planted": planted(world),
        },
        **truth,
    }
    path = root / "tests" / "fixtures" / "truth.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(truth, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return truth
