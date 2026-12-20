"""Reseller statements in three layouts."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from . import clock
from . import config as C
from .io import write_csv
from .model import World

FREMEN_PRODUCT = {
    "platform": "Plattform {tier}",
    "seats": "Arbeitsplätze",
    "credits": "Agenten-Credits",
}
GUILD_PRODUCT = {
    "platform": "Platform fee - {tier}",
    "seats": "Seats",
    "credits": "Agent compute credits",
}
SPACING_SKU = {"platform": "PLT-{TIER}", "seats": "SEAT-{TIER}", "credits": "CRD"}


def _de_amount(minor: int) -> str:
    whole, cents = divmod(minor, 100)
    return f"{whole:,}".replace(",", ".") + f",{cents:02d}"


def render(world: World, root: Path, seed: int) -> dict[str, int]:
    out = root / "raw" / "resellers"
    files = defaultdict(list)
    for ln in world.reseller_lines:
        files[(ln.reseller, ln.file_month)].append(ln)
    counts = defaultdict(int)
    for (reseller, fm), lns in sorted(files.items()):
        lns.sort(
            key=lambda ln: (
                ln.period,
                ln.raw_name,
                ["platform", "seats", "credits"].index(ln.product),
            )
        )
        name = clock.label(fm)
        if reseller == "fremen":
            rows = [
                [
                    f"{clock.ym(ln.period)[1]:02d}/{clock.ym(ln.period)[0]}",
                    ln.raw_name,
                    FREMEN_PRODUCT[ln.product].format(tier=C.TIER_LABEL[ln.tier]),
                    ln.quantity,
                    _de_amount(ln.gross),
                    str(C.RESELLERS["fremen"]["margin_pct"]),
                ]
                for ln in lns
            ]
            n = write_csv(
                out / "fremen" / f"{name}.csv",
                [
                    "Abrechnungsmonat",
                    "Endkunde",
                    "Produkt",
                    "Menge",
                    "Betrag brutto (EUR)",
                    "Provision %",
                ],
                rows,
                delimiter=";",
            )
        elif reseller == "guild":
            rows = [
                [
                    clock.first_day(ln.period).strftime("%b %Y"),
                    ln.raw_name,
                    GUILD_PRODUCT[ln.product].format(tier=C.TIER_LABEL[ln.tier]),
                    ln.quantity,
                    f"{ln.gross / 100:,.2f}",
                    f"{ln.margin / 100:,.2f}",
                ]
                for ln in lns
            ]
            n = write_csv(
                out / "guild" / f"{name}.csv",
                ["Statement Period", "Customer", "Product", "Units", "Gross (GBP)", "Margin (GBP)"],
                rows,
            )
        else:
            rows = [
                [
                    clock.label(ln.period),
                    ln.raw_name,
                    SPACING_SKU[ln.product].format(TIER=ln.tier.upper()),
                    ln.quantity,
                    f"{ln.net / 100:.2f}",
                    ln.version,
                ]
                for ln in lns
            ]
            n = write_csv(
                out / "spacing" / f"{name}.csv",
                ["period", "end_customer", "sku", "qty", "net_usd", "statement_version"],
                rows,
            )
        counts[f"reseller_{reseller}"] += n
    # The partners' workspace register: which workspace serves which end customer, named as on
    # the partner's statements. Workspaces are written as each partner wrote them (case, dashes).
    counts["reseller_workspaces"] = write_csv(
        out / "workspaces.csv",
        ["reseller", "end_customer", "workspace_id"],
        [list(r) for r in world.reseller_workspaces],
    )
    return dict(counts)
