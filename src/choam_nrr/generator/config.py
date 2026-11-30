"""Every constant of the CHOAM AI world: catalogue, resellers, population and calibration knobs.

The calibration knobs at the bottom are solved by ``python -m choam_nrr.generator.calibrate``
and frozen here, so ``generate`` itself never searches.
"""

from __future__ import annotations

SEED = 20240601
GENERATOR_VERSION = "1"

TIERS = ("sietch", "landsraad", "imperium")
TIER_LABEL = {"sietch": "Sietch", "landsraad": "Landsraad", "imperium": "Imperium"}
CURRENCIES = ("usd", "eur", "gbp")

# Monthly list prices in minor units. Yearly prices are 10x monthly (two months free).
PLATFORM_PRICE = {
    "usd": {"sietch": 9900, "landsraad": 49900, "imperium": 199900},
    "eur": {"sietch": 8900, "landsraad": 45900, "imperium": 184900},
    "gbp": {"sietch": 7900, "landsraad": 39900, "imperium": 159900},
}
SEAT_PRICE = {
    "usd": {"sietch": 2900, "landsraad": 3900, "imperium": 4900},
    "eur": {"sietch": 2700, "landsraad": 3600, "imperium": 4500},
    "gbp": {"sietch": 2300, "landsraad": 3100, "imperium": 3900},
}
# Agent compute credits included per month, and the overage price per 1,000 credits (minor units).
INCLUDED_CREDITS = {"sietch": 20_000, "landsraad": 100_000, "imperium": 400_000}
OVERAGE_PER_1K = {
    "usd": {"sietch": 200, "landsraad": 180, "imperium": 150},
    "eur": {"sietch": 185, "landsraad": 165, "imperium": 140},
    "gbp": {"sietch": 160, "landsraad": 145, "imperium": 120},
}
YEARLY_MULTIPLE = 10

COUNTRY_CURRENCY = {
    "US": "usd",
    "CA": "usd",
    "DE": "eur",
    "FR": "eur",
    "NL": "eur",
    "AT": "eur",
    "GB": "gbp",
}
COUNTRY_TLD = {
    "US": "com",
    "CA": "ca",
    "DE": "de",
    "FR": "fr",
    "NL": "nl",
    "AT": "at",
    "GB": "co.uk",
}

RESELLERS = {
    "fremen": {
        "name": "Fremen Distribution GmbH",
        "currency": "eur",
        "margin_pct": 20,
        "countries": ("DE", "AT", "DE", "DE"),
        "placeholder": "UNMAPPED-FREMEN",
    },
    "guild": {
        "name": "Guild Navigators Ltd",
        "currency": "gbp",
        "margin_pct": 25,
        "countries": ("GB",),
        "placeholder": "UNMAPPED-GUILD",
    },
    "spacing": {
        "name": "Spacing Partners Inc",
        "currency": "usd",
        "margin_pct": 15,
        "countries": ("US", "CA", "US"),
        "placeholder": "UNMAPPED-SPACING",
    },
}

# Population. Counts of parent accounts by acquisition motion.
N_DESIGN_PARTNERS = 18
N_TRIAL_CONVERTED = 92
N_TRIAL_ABANDONED = 110
N_DIRECT = 108
N_RESELLER = {"fremen": 21, "guild": 18, "spacing": 15}
N_GHOSTS = {"fremen": 2, "guild": 1, "spacing": 1}
N_PROSPECTS = 90  # HubSpot companies that never bought
N_TEST_CUSTOMERS = 6

# Planted structures inside the headline window (Nov 2025 .. Oct 2026).
N_CONSOLIDATORS = 2  # besides Ixian Robotics
N_RESIGNUPS = 4  # a company churns one Stripe customer and re-signs as another
N_BENIGN_DUPLICATES = 12  # duplicate Stripe customers that never subscribe
N_DUNNING_AT_ANCHOR = 4  # dunning gaps spanning the Oct 2025 month-end
N_DUNNING_OTHER = 12
N_MOVERS_TO_FREMEN = 4  # direct EU accounts that move to the reseller in 2026
N_CONTRACTORS = 14

SIZE_SCALE = 0.9  # multiplies seats, usage and contract sizes (sets the ~$3M ARR)

# Calibration knobs (solved by calibrate.py; see docs/requests/001-raw-sources.md).
SEAT_GROWTH_SCALE = 1.230681
MANUAL_GROWTH_SCALE = 0.990123
USAGE_GROWTH = {
    "design_partner": 3.06281,
    "free_trial": 1.953499,
    "direct": 2.056388,
    "reseller": 1.908272,
}
N_CHURN = 32
