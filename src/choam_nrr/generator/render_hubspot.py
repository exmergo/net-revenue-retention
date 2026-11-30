"""HubSpot export: companies, deals, owners."""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .io import write_csv
from .model import World
from .simulate import rng_for

COUNTRY = {
    "US": "United States",
    "CA": "Canada",
    "DE": "Germany",
    "FR": "France",
    "NL": "Netherlands",
    "AT": "Austria",
    "GB": "United Kingdom",
}


def _hs_time(ts: int, rng: random.Random) -> str:
    d = datetime.fromtimestamp(ts, tz=UTC) + timedelta(minutes=rng.randint(0, 600))
    return d.strftime("%Y-%m-%d %H:%M")


def render(world: World, root: Path, seed: int) -> dict[str, int]:
    rng = rng_for(seed, "render-hubspot")
    out = root / "raw" / "hubspot"
    owners = {o[0]: o for o in world.owners}

    def owner(oid):
        return f"{owners[oid][1]} {owners[oid][2]}"

    counts = {}
    rows = []
    for c in sorted(world.companies, key=lambda c: c.id):
        rows.append(
            [
                c.id,
                c.name,
                c.domain or "",
                c.parent_id or "",
                c.segment_raw,
                COUNTRY.get(c.country, c.country),
                _hs_time(c.created, rng),
                owner(c.owner_id),
                c.lifecycle.title()
                if c.lifecycle != "customer"
                else rng.choice(["Customer", "customer"]),
            ]
        )
    counts["hubspot_companies"] = write_csv(
        out / "companies.csv",
        [
            "Record ID",
            "Company name",
            "Company Domain Name",
            "Parent Company ID",
            "Segment",
            "Country/Region",
            "Create Date",
            "Company owner",
            "Lifecycle Stage",
        ],
        rows,
    )

    deals = []
    for d in sorted(world.deals, key=lambda d: d.id):
        deals.append(
            [
                d.id,
                d.name,
                d.company_id,
                d.amount,
                datetime.fromtimestamp(d.close_date, tz=UTC).strftime(
                    rng.choice(["%Y-%m-%d", "%m/%d/%Y"])
                ),
                {"closedwon": "Closed won"}.get(d.stage, d.stage),
                d.pipeline,
                d.is_design_partner,
                d.pilot,
                d.reseller,
                d.contract_start,
                d.contract_end,
                owner(d.owner_id),
            ]
        )
    # Lost deals with prospects: noise that must never become revenue.
    for c in sorted(
        (c for c in world.companies if c.lifecycle in ("opportunity", "lead")), key=lambda c: c.id
    ):
        if rng.random() < 0.4:
            deals.append(
                [
                    31_000_000 + c.id % 1_000_000,
                    f"{c.name} - New business",
                    c.id,
                    f"{rng.randint(3, 40) * 1000}.00",
                    _hs_time(c.created + 40 * 86_400, rng)[:10],
                    "Closed lost",
                    "default",
                    "",
                    rng.choice(["", "true"]),
                    "",
                    "",
                    "",
                    owner(c.owner_id),
                ]
            )
    counts["hubspot_deals"] = write_csv(
        out / "deals.csv",
        [
            "Record ID",
            "Deal Name",
            "Associated Company IDs",
            "Amount",
            "Close Date",
            "Deal Stage",
            "Pipeline",
            "Is design partner",
            "Pilot",
            "Reseller",
            "Contract start date",
            "Contract end date",
            "Deal owner",
        ],
        deals,
    )
    counts["hubspot_owners"] = write_csv(
        out / "owners.csv",
        ["Owner ID", "First Name", "Last Name", "Email"],
        [[o[0], o[1], o[2], o[3]] for o in world.owners],
    )
    return counts
