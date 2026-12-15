"""Ground truth: simulate CHOAM AI's customers, contracts and usage as a clean world.

Two stages keep calibration cheap and deterministic:

* ``make_plan(seed)`` draws every random choice once (who exists, sizes, timings, planted events).
* ``build(plan, knobs)`` turns the plan into Stripe-shaped objects, reseller lines and usage,
  applying the calibration knobs (seat growth, manual-contract growth, usage growth, churn count).

Renderers only serialize the world (plus presentation mess); metrics only read it through the
documented policies, so the raw files and ``truth.json`` cannot disagree.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass, field

from . import clock
from . import config as C
from .model import (
    Company,
    Coupon,
    Customer,
    Deal,
    ManualLine,
    ParentInfo,
    Price,
    ResellerLine,
    Subscription,
    UsageMonth,
    World,
)
from .names import NameBook, legal_name, normalize_company_name, person, slug

A = clock.ANCHOR
LAST = clock.N_MONTHS - 1
DAY = 86_400
FREE_EMAIL = ("gmail.com", "outlook.com", "proton.me", "yahoo.com")
B62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def rng_for(seed: int, stream: str) -> random.Random:
    return random.Random(f"{seed}:{stream}")


def make_id(prefix: str, key: str, n: int = 14) -> str:
    value = int.from_bytes(hashlib.sha256(f"{prefix}:{key}".encode()).digest()[:12], "big")
    chars = []
    for _ in range(n):
        value, r = divmod(value, 62)
        chars.append(B62[r])
    return f"{prefix}_{''.join(chars)}"


# --------------------------------------------------------------------------------------------
# Plan
# --------------------------------------------------------------------------------------------


@dataclass
class ChildPlan:
    key: str
    company_id: int
    company_name: str
    domain: str | None
    tier0: str
    seats0: int
    interval: str
    period: int
    phase: int
    change_day: int
    start: int  # month index the subscription (or reseller billing) starts
    start_day: int
    u0: float
    u_disp: float
    n_workspaces: int
    meta_mode: str
    email: str
    coupon: str | None
    noise: list[float]
    promo: dict[int, int]
    usage_days: dict[int, list[int]] = field(default_factory=dict)
    ws_style: str = "lower"
    consolidated: bool = False  # the enterprise child created by a consolidation


@dataclass
class ParentPlan:
    key: str
    idx: int
    base: str
    legal: str
    country: str
    currency: str
    segment: str
    motion: str
    reseller: str | None
    company_id: int
    domain: str
    children: list[ChildPlan]
    gp: float
    pre: float
    pre_u: float
    churn_weight: float
    churn_key: float
    churn_month: int
    churn_day: int
    early_churn: int | None = None
    contractor: tuple[int, float] | None = None  # (month, ratio)
    free: int = 0
    trial: bool = False
    ghost: bool = False
    manual: dict | None = None
    hero: str | None = None
    consolidate: dict | None = None
    move_to_fremen: int | None = None
    to_direct: int | None = None
    dunning: list[tuple[int, int, int, int]] = field(default_factory=list)
    resignup: dict | None = None
    benign_dup: dict | None = None
    dup_company_id: int | None = None
    owner_id: int = 0
    name_variants: list[str] = field(default_factory=list)
    typo_names: list[str] = field(default_factory=list)
    protected: bool = False  # never selected as a churner or contractor


@dataclass
class Plan:
    seed: int
    parents: list[ParentPlan]
    prospects: list[Company]
    abandoned: list[ParentPlan]
    tests: list[ChildPlan]
    owners: list[tuple[int, str, str, str]]
    reseller_companies: dict[str, int]


class CompanyIds:
    def __init__(self):
        self.next = 7_410_000_000

    def take(self) -> int:
        self.next += 137
        return self.next


def _segment_for(tier: str, rng: random.Random) -> str:
    if tier == "imperium":
        return rng.choice(["Enterprise", "Enterprise", "Mid-Market"])
    if tier == "landsraad":
        return rng.choice(["Mid-Market", "Mid-Market", "SMB", "Enterprise"])
    return rng.choice(["SMB", "SMB", "SMB", "Mid-Market"])


SEATS = {"sietch": (2, 6), "landsraad": (4, 12), "imperium": (10, 26)}
CPS = {"sietch": (6_000, 14_000), "landsraad": (8_000, 16_000), "imperium": (10_000, 20_000)}


def _child(
    rng,
    key,
    company_id,
    company_name,
    domain,
    tier,
    start,
    interval=None,
    seats=None,
    meta_mode=None,
    email_domain=None,
):
    lo, hi = SEATS[tier]
    seats0 = seats if seats is not None else rng.randint(lo, hi)
    cps = rng.uniform(*CPS[tier])
    if meta_mode is None:
        meta_mode = rng.choices(
            ["hubspot_id", "hs_company", "crm_id", "domain", "override"],
            weights=[46, 16, 13, 19, 6],
        )[0]
    if meta_mode == "domain" and not domain:
        meta_mode = "hubspot_id"
    first, last = person(rng)
    if meta_mode == "override":
        email = f"{first.lower()}.{last.lower()}{rng.randint(1, 99)}@{rng.choice(FREE_EMAIL)}"
    else:
        local = rng.choice(
            ["billing", "finance", "ap", f"{first.lower()}", f"{first[0].lower()}{last.lower()}"]
        )
        email = f"{local}@{email_domain or domain or 'example.com'}"
    if rng.random() < 0.12:
        email = email.upper() if rng.random() < 0.3 else email[0].upper() + email[1:]
    return ChildPlan(
        key=key,
        company_id=company_id,
        company_name=company_name,
        domain=domain,
        tier0=tier,
        seats0=seats0,
        interval=interval or ("year" if rng.random() < 0.2 else "month"),
        period=rng.choice([2, 3, 3, 4]),
        phase=rng.randint(0, 3),
        change_day=rng.randint(3, 25),
        start=start,
        start_day=rng.randint(2, 26),
        u0=seats0 * cps,
        u_disp=rng.uniform(0.85, 1.15),
        n_workspaces=2 if rng.random() < 0.15 else 1,
        meta_mode=meta_mode,
        email=email,
        coupon=rng.choices([None, "LAUNCH20", "PARTNER10"], weights=[80, 12, 8])[0],
        noise=[rng.uniform(0.9, 1.1) for _ in range(clock.N_MONTHS)],
        promo={i: rng.randint(5, 20) * 1000 for i in range(clock.N_MONTHS) if rng.random() < 0.06},
        ws_style=rng.choices(["lower", "upper_dash"], weights=[80, 20])[0],
    )


def make_plan(seed: int = C.SEED) -> Plan:
    rng = rng_for(seed, "plan")
    names = NameBook(rng_for(seed, "names"))
    ids = CompanyIds()
    owners = []
    for n in range(8):
        f, l_ = person(rng)
        owners.append((90_000 + n * 7, f, l_, f"{f.lower()}.{l_.lower()}@choam.ai"))
    owner_ids = [o[0] for o in owners]

    parents: list[ParentPlan] = []
    counter = [0]

    def new_parent(
        motion,
        start,
        tier,
        country=None,
        reseller=None,
        base=None,
        n_children=None,
        hero=None,
        ghost=False,
    ):
        counter[0] += 1
        idx = counter[0]
        country = (
            country
            or rng.choices(["US", "CA", "DE", "FR", "NL", "GB"], weights=[48, 5, 14, 7, 6, 20])[0]
        )
        base = base or names.take()
        currency = C.COUNTRY_CURRENCY[country]
        company_id = ids.take()
        domain = f"{slug(base)}.{C.COUNTRY_TLD[country]}"
        legal = legal_name(base, country, rng)
        if n_children is None:
            n_children = 1
            if tier in ("landsraad", "imperium") and motion != "reseller":
                n_children = rng.choices([1, 2, 3], weights=[75, 20, 5])[0]
        children = []
        for c in range(n_children):
            if n_children == 1:
                cid, cname, cdomain = company_id, legal, domain
            else:
                division = [
                    "Platform Team",
                    "Research",
                    "Europe",
                    "Vision",
                    "Fleet",
                    "Payments Unit",
                ][c]
                cid = ids.take()
                cname = f"{base} {division}"
                cdomain = f"{slug(base)}-{slug(division)}.{C.COUNTRY_TLD[country]}"
            ctier = tier if c == 0 else rng.choice(["sietch", tier])
            cstart = (
                start if c == 0 or rng.random() < 0.95 else min(LAST, start + rng.randint(1, 4))
            )
            children.append(_child(rng, f"P{idx:03d}-c{c + 1}", cid, cname, cdomain, ctier, cstart))
        p = ParentPlan(
            key=f"P{idx:03d}",
            idx=idx,
            base=base,
            legal=legal,
            country=country,
            currency=currency,
            segment=_segment_for(tier, rng),
            motion=motion,
            reseller=reseller,
            company_id=company_id,
            domain=domain,
            children=children,
            gp=0.0,
            pre=rng.uniform(0.0, 0.3),
            pre_u=rng.uniform(1.0, 1.6),
            churn_weight=0.0,
            churn_key=rng.random(),
            churn_month=rng.randint(A + 1, LAST),
            churn_day=rng.randint(3, 26),
            hero=hero,
            ghost=ghost,
            owner_id=rng.choice(owner_ids),
        )
        parents.append(p)
        return p

    # Design partners: contact Jun..Dec 2024, 3 or 6 free months.
    for _ in range(C.N_DESIGN_PARTNERS):
        start = rng.randint(0, 6)
        p = new_parent(
            "design_partner", start, rng.choices(["landsraad", "imperium"], weights=[85, 15])[0]
        )
        p.free = rng.choice([3, 3, 6])
        p.gp = rng.uniform(0.3, 0.9)
        p.churn_weight = 0.25
        for ch in p.children:
            ch.coupon = None
            ch.interval = "month"
        if rng.random() < 0.5:
            p.manual = {}

    # Free trials that converted (one free month) and that never paid.
    for _ in range(C.N_TRIAL_CONVERTED):
        start = rng.choices(
            range(1, LAST), weights=[3 if i < 14 else 2 if i < 17 else 1.1 for i in range(1, LAST)]
        )[0]
        p = new_parent(
            "free_trial",
            start,
            rng.choices(["sietch", "landsraad"], weights=[70, 30])[0],
            n_children=1,
        )
        p.trial = True
        p.gp = rng.uniform(0.0, 0.5)
        p.churn_weight = 3.0
        p.children[0].interval = "month"
    abandoned = []
    for _ in range(C.N_TRIAL_ABANDONED):
        start = rng.randint(1, LAST - 1)
        p = new_parent("free_trial", start, "sietch", n_children=1)
        parents.pop()
        p.trial = True
        abandoned.append(p)

    # Direct (self-serve and sales-led).
    for _ in range(C.N_DIRECT):
        start = rng.choices(
            range(LAST + 1), weights=[4 if i < 17 else 0.55 for i in range(LAST + 1)]
        )[0]
        tier = rng.choices(C.TIERS, weights=[42, 46, 12])[0]
        p = new_parent("direct", start, tier)
        p.gp = rng.uniform(0.05, 0.6)
        p.churn_weight = 1.0
        if tier == "imperium" or (tier == "landsraad" and rng.random() < 0.15):
            p.manual = {}

    # Reseller end customers (plus ghosts the reseller never registers with CHOAM).
    for reseller, n in C.N_RESELLER.items():
        spec = C.RESELLERS[reseller]
        for g in range(n + C.N_GHOSTS[reseller]):
            ghost = g >= n
            start = rng.randint(2, LAST - 1)
            p = new_parent(
                "reseller",
                start,
                rng.choices(["sietch", "landsraad"], weights=[45, 55])[0],
                country=rng.choice(spec["countries"]),
                reseller=reseller,
                n_children=1,
                ghost=ghost,
            )
            p.gp = rng.uniform(0.0, 0.2)
            p.churn_weight = 0.6
            p.children[0].interval = "month"
            p.children[0].coupon = None
    _plant_heroes(parents, rng, ids, names, new_parent)
    _plant_structures(parents, rng, ids)
    _plan_manual(parents, rng)
    _plan_names(parents, rng)

    prospects = []
    for _ in range(C.N_PROSPECTS):
        base = names.take()
        country = rng.choice(["US", "DE", "GB", "FR", "US", "NL"])
        prospects.append(
            Company(
                id=ids.take(),
                name=legal_name(base, country, rng),
                domain=f"{slug(base)}.{C.COUNTRY_TLD[country]}" if rng.random() < 0.8 else None,
                parent_id=None,
                segment_raw=rng.choice(["", "SMB", "MM", "Ent", "smb"]),
                country=country,
                created=clock.day_instant(rng.randint(0, LAST), rng.randint(1, 28)),
                owner_id=rng.choice(owner_ids),
                lifecycle=rng.choice(["lead", "opportunity", "lead"]),
            )
        )

    tests = []
    test_emails = [
        "qa@choam.ai",
        "test+sietch@choam.ai",
        "Test+billing@gmail.com",
        "dogfood@CHOAM.ai",
        "test+eur@choam.ai",
        "ops-internal@choam.ai",
    ]
    for n, email in enumerate(test_emails[: C.N_TEST_CUSTOMERS]):
        tier = ["sietch", "landsraad", "sietch", "imperium", "sietch", "landsraad"][n]
        ch = _child(
            rng,
            f"T{n + 1}",
            0,
            "",
            None,
            tier,
            rng.randint(2, 12),
            interval="month",
            seats=rng.randint(2, 5),
            meta_mode="none",
        )
        ch.email = email
        ch.coupon = None
        tests.append(ch)

    reseller_companies = {r: ids.take() for r in C.RESELLERS}
    _scale_sizes(parents + abandoned, C.SIZE_SCALE)
    return Plan(seed, parents, prospects, abandoned, tests, owners, reseller_companies)


def _scale_sizes(parents, scale: float) -> None:
    """Scale account sizes after every draw, so ARR moves without reshuffling the plan."""
    for p in parents:
        for ch in p.children:
            ch.seats0 = max(1, round(ch.seats0 * scale))
            ch.u0 *= scale
        if p.manual and "m0" in p.manual:
            p.manual["m0"] = max(1, round(p.manual["m0"] * scale / 1_000_00)) * 1_000_00
        if p.consolidate and p.consolidate.get("seats"):
            p.consolidate["seats"] = max(1, round(p.consolidate["seats"] * scale))


def _plant_heroes(parents, rng, ids, names, new_parent):
    # Ixian Robotics: three self-serve customers consolidate into one enterprise contract.
    ix = new_parent(
        "direct", 2, "landsraad", country="US", base="Ixian Robotics", n_children=3, hero="ixian"
    )
    tiers = ["sietch", "landsraad", "landsraad"]
    seats = [8, 20, 15]
    for ch, t, s, start in zip(ix.children, tiers, seats, [2, 4, 7], strict=True):
        ch.tier0, ch.seats0, ch.start, ch.interval, ch.coupon = t, s, start, "month", None
        ch.meta_mode = "hubspot_id" if ch.meta_mode == "override" else ch.meta_mode
    ix.gp, ix.pre, ix.segment, ix.protected = 0.35, 0.15, "Enterprise", True
    ix.consolidate = {"month": clock.index_of("2026-03"), "day": 9, "tier": "imperium", "seats": 30}
    ix.manual = {
        "forced": True,
        "c0": clock.index_of("2026-03"),
        "m0": 36_000_00,
        "periods": [12],
        "consolidation": True,
    }

    # Tleilax Biolabs: a large account that churns in May 2026.
    tl = new_parent(
        "direct", 3, "imperium", country="US", base="Tleilax Biolabs", n_children=1, hero="tleilax"
    )
    tl.children[0].seats0, tl.children[0].interval, tl.children[0].coupon = 60, "month", None
    tl.children[0].meta_mode = "hubspot_id"
    tl.segment, tl.protected = "Enterprise", True
    tl.manual = {
        "forced": True,
        "c0": clock.index_of("2025-02"),
        "m0": 60_000_00,
        "periods": [12, 4],
    }
    tl.churn_month, tl.churn_day = clock.index_of("2026-05"), 20

    # Richese Systems: a Spacing Partners end customer that moves direct in Jan 2026.
    ri = new_parent(
        "reseller",
        5,
        "landsraad",
        country="US",
        reseller="spacing",
        base="Richese Systems",
        n_children=1,
        hero="richese",
    )
    ri.children[0].seats0, ri.children[0].meta_mode = 12, "hubspot_id"
    ri.gp, ri.protected = 0.6, True
    ri.to_direct = clock.index_of("2026-01")


def _eligible(p: ParentPlan, latest_start: int = 12) -> bool:
    return (
        not p.protected
        and not p.ghost
        and p.hero is None
        and p.manual is None
        and p.consolidate is None
        and p.move_to_fremen is None
        and p.resignup is None
        and not p.dunning
        and p.children[0].start + p.free + (1 if p.trial else 0) <= latest_start
    )


def _plant_structures(parents, rng, ids):
    order = parents[:]
    rng.shuffle(order)

    def pick(pred, n):
        out = []
        for p in order:
            if len(out) == n:
                break
            if pred(p):
                out.append(p)
        return out

    # Consolidators: two or three child customers fold into one parent-level contract.
    for p in pick(
        lambda p: _eligible(p) and len(p.children) >= 2 and p.motion == "direct", C.N_CONSOLIDATORS
    ):
        p.consolidate = {
            "month": rng.randint(A + 2, A + 9),
            "day": rng.randint(4, 24),
            "tier": max((c.tier0 for c in p.children), key=C.TIERS.index),
            "seats": None,
        }
        p.protected = True

    # Re-signups: the company's original Stripe customer churns and it signs up again.
    for p in pick(
        lambda p: _eligible(p) and p.motion in ("direct", "free_trial") and len(p.children) == 1,
        C.N_RESIGNUPS,
    ):
        p.resignup = {
            "month": rng.randint(A + 1, LAST - 1),
            "day": rng.randint(5, 22),
            "mode": rng.choice(["domain", "override", "hubspot_id"]),
        }
        p.protected = True

    # Dunning: a failed payment cancels the subscription; it is re-created days later.
    for p in pick(
        lambda p: (
            _eligible(p, A - 1)
            and p.motion in ("direct", "design_partner")
            and p.gp >= 0.3
            and len(p.children) == 1
        ),
        C.N_DUNNING_AT_ANCHOR,
    ):
        p.dunning.append(
            (0, A, rng.randint(clock.days_in(A) - 10, clock.days_in(A) - 3), rng.randint(6, 20))
        )
        p.protected = True
    for p in pick(lambda p: _eligible(p, 20) and p.motion != "reseller", C.N_DUNNING_OTHER):
        m = rng.randint(max(p.children[0].start + p.free + 2, 3), LAST - 1)
        p.dunning.append(
            (0, m, rng.randint(clock.days_in(m) - 10, clock.days_in(m) - 3), rng.randint(5, 25))
        )

    # Direct EU accounts that move to Fremen Distribution.
    for p in pick(
        lambda p: (
            _eligible(p)
            and p.motion == "direct"
            and p.country in ("DE", "FR", "NL")
            and len(p.children) == 1
        ),
        C.N_MOVERS_TO_FREMEN,
    ):
        p.move_to_fremen = rng.randint(A + 3, A + 8)
        p.children[0].interval = "month"
        p.protected = True

    # Benign duplicates: a second Stripe customer for the same company that never subscribes.
    for p in pick(
        lambda p: (
            not p.ghost and p.motion != "reseller" and p.benign_dup is None and p.hero is None
        ),
        C.N_BENIGN_DUPLICATES,
    ):
        p.benign_dup = {
            "month": rng.randint(p.children[0].start, LAST),
            "mode": rng.choice(["domain", "hubspot_id", "override"]),
        }

    # HubSpot duplicate company records (different casing and domain), some referenced by Stripe.
    for p in pick(lambda p: not p.ghost and p.motion != "reseller", 14):
        p.dup_company_id = ids.take()
        if rng.random() < 0.6:
            p.children[0].meta_mode = "dup_company"

    # Early churners (before the headline base) for a realistic history.
    for p in pick(lambda p: _eligible(p, 8) and p.motion != "design_partner", 14):
        p.early_churn = rng.randint(p.children[0].start + 2 + p.free, A - 1)

    # Contractors: seats and usage shrink in the headline window.
    for p in pick(lambda p: _eligible(p) and p.early_churn is None, C.N_CONTRACTORS):
        p.contractor = (rng.randint(A + 1, LAST - 1), rng.uniform(0.2, 0.5))
        p.gp = 0.0
        p.protected = True


def _plan_manual(parents, rng):
    for p in parents:
        if p.manual is None or p.manual.get("forced"):
            if p.manual is not None:
                p.manual.setdefault("hp", 0.6)
                p.manual.setdefault("pre", 0.0)
                p.manual.setdefault("discount", [0] * len(p.manual["periods"]))
                p.manual.setdefault("void", [False] * len(p.manual["periods"]))
                p.manual.setdefault("open", [False] * len(p.manual["periods"]))
            continue
        first_paid = p.children[0].start + p.free
        c0 = rng.randint(first_paid + 1, max(first_paid + 1, A - 1))
        periods, m = [], c0
        while m <= LAST:
            per = rng.choices([12, 6, 24, 3], weights=[70, 15, 5, 10])[0]
            periods.append(per)
            m += per
        p.manual = {
            "c0": c0,
            "m0": rng.randint(3, 15) * 1_000_00,
            "pre": rng.uniform(0.0, 0.25),
            "hp": rng.uniform(0.2, 1.0),
            "periods": periods,
            "discount": [rng.choice([0, 0, 0, 10])] * len(periods),
            "void": [rng.random() < 0.12 for _ in periods],
            "open": [False for _ in periods],
        }
        p.protected = True


SUFFIX_VARIANTS = {
    "Inc.": ["Inc", "Incorporated", "inc.", "INC"],
    "LLC": ["llc", "Llc"],
    "Corp.": ["Corporation", "Corp"],
    "Ltd.": ["Ltd", "Limited"],
    "Ltd": ["Limited", "LTD", "Ltd."],
    "Limited": ["Ltd", "Ltd."],
    "plc": ["PLC", "Plc"],
    "GmbH": ["GMBH", "Gmbh"],
    "AG": ["Ag"],
}


def _typo(name: str, rng: random.Random) -> str:
    letters = [i for i, ch in enumerate(name) if ch.isalpha() and 1 <= i < len(name) - 4]
    i = rng.choice(letters)
    kind = rng.choice(["swap", "drop", "double"])
    if kind == "swap":
        return name[:i] + name[i + 1] + name[i] + name[i + 2 :]
    if kind == "drop":
        return name[:i] + name[i + 1 :]
    return name[:i] + name[i] + name[i:]


def _plan_names(parents, rng):
    """Free-text end-customer names in reseller statements."""
    for p in parents:
        if p.motion != "reseller" and p.move_to_fremen is None:
            continue
        legal_suffix = p.legal[len(p.base) + 1 :]
        variants = [p.legal, p.legal, p.base, p.legal.upper()]
        for v in SUFFIX_VARIANTS.get(legal_suffix, []):
            variants.append(f"{p.base} {v}")
        if p.reseller == "fremen" or p.move_to_fremen:
            variants.append(f"{p.base}  {legal_suffix}")
        p.name_variants = variants
        if p.ghost:
            p.typo_names = [_typo(p.legal, rng) + rng.choice(["", " (Neukunde)", " - EU"])]
            p.name_variants = p.typo_names
        elif rng.random() < 0.3 or p.hero == "richese":
            p.typo_names = [_typo(p.legal, rng)]


# --------------------------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------------------------


@dataclass
class Knobs:
    seat_growth: float = C.SEAT_GROWTH_SCALE
    manual_growth: float = C.MANUAL_GROWTH_SCALE
    usage_growth: dict = field(default_factory=lambda: dict(C.USAGE_GROWTH))
    n_churn: int = C.N_CHURN


def _churners(plan: Plan, n: int) -> set[str]:
    cands = [
        p
        for p in plan.parents
        if _eligible(p, A - 1)
        and p.early_churn is None
        and p.contractor is None
        and p.churn_weight > 0
    ]
    ranked = sorted(cands, key=lambda p: (-(p.churn_key ** (1.0 / p.churn_weight)), p.key))
    return {p.key for p in ranked[:n]}


def _factor(i, st, pre, post, contractor_from=None):
    """Growth factor at month-end i for something that started at month st.

    ``pre`` and ``post`` are annual multipliers before and after the anchor month (Oct 2025).
    """
    if i <= st:
        return 1.0
    pre_exp = max(0, min(i, A) - st) / 12
    post_exp = max(0, i - max(st, A)) / 12
    if contractor_from is not None and i >= contractor_from:
        post_exp = max(0, contractor_from - 1 - max(st, A)) / 12
    return pre**pre_exp * post**post_exp


def _seat_path(
    ch: ChildPlan, p: ParentPlan, knobs: Knobs, start: int, end: int, seats0=None, tier0=None
) -> dict[int, tuple[str, int]]:
    """Month-end (tier, seats) for months start..end, changing only on change months."""
    seats0 = seats0 or ch.seats0
    tier = tier0 or ch.tier0
    path = {}
    seats = seats0
    contractor = p.contractor
    for i in range(start, end + 1):
        change = i > start and ((i - start) % ch.period == ch.phase % ch.period)
        if contractor and i == contractor[0]:
            change = True
        if change:
            if contractor and i >= contractor[0]:
                if i == contractor[0]:
                    seats = max(1, round(seats * (1 - contractor[1])))
            else:
                f = _factor(i, start, 1 + p.pre, 1 + knobs.seat_growth * p.gp)
                seats = max(1, round(seats0 * f))
            if tier == "sietch" and seats >= 20:
                tier = "landsraad"
            elif tier == "landsraad" and seats >= 75:
                tier = "imperium"
        path[i] = (tier, seats)
    return path


@dataclass
class Segment:
    customer: str
    start: int  # instant
    end: int | None
    reason: str | None


class Builder:
    def __init__(self, plan: Plan, knobs: Knobs):
        self.plan = plan
        self.knobs = knobs
        self.seed = plan.seed
        self.rng = rng_for(plan.seed, "build")
        self.prices: dict[tuple, Price] = {}
        self.customers: list[Customer] = []
        self.subs: list[Subscription] = []
        self.manual: list[ManualLine] = []
        self.reseller_lines: list[ResellerLine] = []
        self.usage: dict[tuple[str, int], list[int]] = {}  # (ws, month) -> [billable, promo]
        self.usage_days: dict[tuple[str, int], list[int]] = {}
        self.workspace_owner: dict[str, str | None] = {}
        self.reseller_workspaces: list[tuple[str, str, str]] = []
        self.ws_counter = 0
        self.companies: list[Company] = []
        self.overrides: list[dict] = []
        self.deals: list[Deal] = []
        self.parents: dict[str, ParentInfo] = {}
        self.dp_rows: list[dict] = []
        self.churners = _churners(plan, knobs.n_churn)

    # -- catalogue ---------------------------------------------------------------------------
    def price(self, tier, component, currency, interval) -> Price:
        k = (tier, component, currency, interval)
        if k not in self.prices:
            if component == "platform":
                amount = C.PLATFORM_PRICE[currency][tier]
            elif component == "seat":
                amount = C.SEAT_PRICE[currency][tier]
            else:
                amount = C.OVERAGE_PER_1K[currency][tier]
            if interval == "year":
                amount *= C.YEARLY_MULTIPLE
            self.prices[k] = Price(
                id=make_id("price", f"{self.seed}:{k}", 24),
                tier=tier,
                component=component,
                currency=currency,
                interval=interval,
                unit_amount=amount,
                created=clock.day_instant(0, 1, 3600),
            )
        return self.prices[k]

    def coupons(self) -> list[Coupon]:
        t = clock.day_instant(0, 1, 7200)
        return [
            Coupon("DP100-3M", "Design partner (3 months free)", 100, "repeating", 3, t),
            Coupon("DP100-6M", "Design partner (6 months free)", 100, "repeating", 6, t),
            Coupon("LAUNCH20", "Launch 20% forever", 20, "forever", None, t),
            Coupon("PARTNER10", "Partner 10% forever", 10, "forever", None, t),
        ]

    def workspace(self, style: str) -> str:
        self.ws_counter += 1
        n = 100_000 + self.ws_counter * 7
        return f"ws_{n}" if style == "lower" else f"WS-{n}"

    # -- people & companies -------------------------------------------------------------------
    def build(self) -> World:
        for p in self.plan.parents:
            self.build_parent(p)
        self.restate()
        for tier in C.TIERS:
            for cur in C.CURRENCIES:
                self.price(tier, "overage", cur, None)
        for p in self.plan.abandoned:
            self.build_abandoned(p)
        for ch in self.plan.tests:
            self.build_test(ch)
        self.build_companies()
        world = World(
            companies=sorted(self.companies, key=lambda c: c.id),
            prices=sorted(self.prices.values(), key=lambda pr: pr.id),
            coupons=self.coupons(),
            customers=self.customers,
            subscriptions=self.subs,
            manual_lines=self.manual,
            reseller_lines=self.reseller_lines,
            usage=[
                UsageMonth(ws, m, v[0], v[1], self.usage_days.get((ws, m), []))
                for (ws, m), v in sorted(self.usage.items())
            ],
            deals=self.deals,
            owners=self.plan.owners,
            parents=self.parents,
            design_partner_rows=self.dp_rows,
            overrides=self.overrides,
            fx=make_fx(self.seed),
            workspace_owner=self.workspace_owner,
            reseller_workspaces=sorted(set(self.reseller_workspaces)),
        )
        return world

    def parent_key(self, p: ParentPlan) -> str:
        if p.ghost:
            return C.RESELLERS[p.reseller]["placeholder"]
        return str(p.company_id)

    def new_customer(
        self,
        ch: ChildPlan,
        p: ParentPlan | None,
        created: int,
        mode: str,
        email: str | None = None,
        suffix: str = "",
    ) -> Customer:
        cid = make_id("cus", f"{self.seed}:{ch.key}{suffix}")
        email = email or ch.email
        company_id = ch.company_id if p else None
        meta: dict = {}
        if mode == "hubspot_id":
            meta["hubspot_id"] = str(company_id)
        elif mode == "hs_company":
            meta["hs_company"] = str(company_id)
        elif mode == "crm_id":
            meta["crm_id"] = f"HS-{company_id}"
        elif mode == "dup_company":
            meta["hubspot_id"] = str(p.dup_company_id)
        if mode == "override":
            first, _last = person(self.rng)
            if "@" in email and email.split("@")[1].lower() not in FREE_EMAIL:
                email = f"{first.lower()}{self.rng.randint(1, 99)}@{self.rng.choice(FREE_EMAIL)}"
            self.overrides.append(
                {
                    "source": "stripe_customer",
                    "source_key": cid,
                    "hubspot_company_id": str(company_id),
                    "reason": "personal email, no CRM id; confirmed by account owner",
                }
            )
        if mode == "domain" and p is not None:
            dom = ch.domain or p.domain
            email = f"{email.split('@')[0]}@{dom}"
        if self.rng.random() < 0.25:
            meta["signup_source"] = self.rng.choice(["web", "sales", "partner", "Web"])
        cust = Customer(
            id=cid,
            email=email,
            name=(ch.company_name if p else "CHOAM internal"),
            created=created,
            currency=(p.currency if p else ("eur" if "eur" in email else "usd")),
            company_id=company_id,
            parent_key=(self.parent_key(p) if p else None),
            metadata=meta,
            is_test=p is None,
        )
        self.customers.append(cust)
        return cust

    def attach_workspaces(self, cust: Customer, ch: ChildPlan, n: int, existing=None):
        wss = existing or [self.workspace(ch.ws_style) for _ in range(n)]
        cust.workspaces.extend(wss)
        cust.metadata["workspace_id"] = ",".join(wss)
        for ws in wss:
            canonical = ws.lower().replace("-", "_")
            self.workspace_owner[canonical] = cust.id
        return wss

    # -- per parent ---------------------------------------------------------------------------
    def build_parent(self, p: ParentPlan):
        knobs = self.knobs
        churn = None
        if p.key in self.churners or p.hero == "tleilax":
            churn = (p.churn_month, p.churn_day)
        if p.early_churn is not None:
            churn = (p.early_churn, p.churn_day)
        pkey = self.parent_key(p)
        if not p.ghost:
            self.parents[pkey] = ParentInfo(
                pkey, p.legal, p.motion, p.reseller, p.segment, p.country, p.hero
            )
        else:
            spec = C.RESELLERS[p.reseller]
            self.parents.setdefault(
                pkey,
                ParentInfo(
                    pkey, f"Unmapped ({spec['name']})", "reseller", p.reseller, "Unknown", "", None
                ),
            )
        motion = p.motion
        g = knobs.usage_growth[motion]
        if p.motion == "design_partner":
            self.dp_rows.append(self.dp_row(p))
        for ci, ch in enumerate(p.children):
            first_bill = ch.start
            end_month = LAST if churn is None else churn[0]
            if p.consolidate and ci < len(p.children):
                end_month = min(end_month, p.consolidate["month"])
            if first_bill > end_month:
                continue
            path = _seat_path(ch, p, knobs, first_bill, LAST)
            ug = 0.75 if p.contractor else g * ch.u_disp
            if p.motion == "reseller" and p.to_direct is None:
                self.reseller_child(p, ch, path, first_bill, end_month, churn, ug)
            elif p.to_direct is not None:
                ws = self.reseller_child(p, ch, path, first_bill, p.to_direct - 1, None, ug)
                self.stripe_child(
                    p, ch, ci, path, p.to_direct, 5, end_month, churn, ug, existing_ws=[ws]
                )
            elif p.move_to_fremen is not None:
                ws = self.stripe_child(
                    p,
                    ch,
                    ci,
                    path,
                    first_bill,
                    ch.start_day,
                    p.move_to_fremen - 1,
                    None,
                    ug,
                    end_at=clock.month_start(p.move_to_fremen),
                    reason="moved_to_reseller",
                )
                self.reseller_child(
                    p, ch, path, p.move_to_fremen, end_month, churn, ug, reseller="fremen", ws=ws[0]
                )
            elif p.consolidate:
                cons = p.consolidate
                self.stripe_child(
                    p,
                    ch,
                    ci,
                    path,
                    first_bill,
                    ch.start_day,
                    cons["month"],
                    None,
                    ug,
                    end_at=clock.day_instant(cons["month"], cons["day"]),
                    reason="consolidated",
                )
            else:
                self.stripe_child(p, ch, ci, path, first_bill, ch.start_day, end_month, churn, ug)
        if p.consolidate:
            self.consolidated_child(p, churn, g)
        if p.manual:
            self.manual_contracts(p, churn)
        if p.benign_dup:
            ch = p.children[0]
            m = p.benign_dup["month"]
            self.new_customer(
                ch, p, clock.day_instant(m, 14, 4000), p.benign_dup["mode"], suffix="-dup"
            )
        self.deals_for(p, churn)

    def dp_row(self, p):
        rng = rng_for(self.seed, f"dp:{p.key}")
        d = clock.first_day(p.children[0].start).replace(day=p.children[0].start_day)
        fmt = rng.choice(["%Y-%m-%d", "%d/%m/%Y", "%B %d %Y", "%m/%d/%y", "%d.%m.%Y"])
        name = rng.choice([p.legal, p.base, p.legal.upper(), p.legal.lower()])
        free = rng.choice(
            {
                3: ["3 months", "90 days", "3 mo", "three months"],
                6: ["6 months", "180 days", "6 mo"],
            }[p.free]
        )
        first, last = person(rng)
        return {
            "Company": name,
            "Start date": d.strftime(fmt),
            "Free period": free,
            "Converted?": rng.choice(["Yes", "yes", "Y", "TRUE", ""]),
            "Champion": f"{first} {last}",
            "Notes": rng.choice(
                [
                    "",
                    "",
                    "weekly sync",
                    "wants SSO before paying",
                    "agent eval benchmark shared",
                    "intro via seed investor",
                    "renewal call booked; see deal",
                ]
            ),
            "company": name,
        }

    def stripe_child(
        self,
        p,
        ch,
        ci,
        path,
        start,
        start_day,
        end_month,
        churn,
        ug,
        end_at=None,
        reason=None,
        existing_ws=None,
    ):
        """One child company billed in Stripe from month ``start`` to ``end_month``."""
        start_at = clock.day_instant(start, start_day, 3600 * 9 + self.rng.randint(0, 3000))
        if end_at is None and churn is not None and churn[0] <= end_month:
            end_at = clock.day_instant(churn[0], churn[1], 3600 * 15)
            reason = "cancellation_requested"
        mode = ch.meta_mode
        cust = self.new_customer(ch, p, start_at - DAY * self.rng.randint(0, 20), mode)
        segments = [Segment(cust.id, start_at, end_at, reason)]
        ws = self.attach_workspaces(cust, ch, ch.n_workspaces, existing=existing_ws)
        ws_map = [(cust, ws, start_at, end_at)]
        # Dunning: cancel for non-payment, re-subscribe within days (same customer).
        for child_idx, m, day, gap in p.dunning:
            if child_idx != ci:
                continue
            if not (start < m < (end_month if end_at is None else clock.month_of(end_at))):
                continue
            seg = segments[-1]
            t1 = clock.day_instant(m, day, 3600 * 3)
            t2 = t1 + gap * DAY + 3600 * 6
            segments[-1] = Segment(seg.customer, seg.start, t1, "payment_failed")
            segments.append(Segment(seg.customer, t2, seg.end, seg.reason))
        # Re-signup: the original customer ends; a new customer for the same company continues.
        if (
            p.resignup
            and p.resignup["month"] > start
            and (end_at is None or p.resignup["month"] < clock.month_of(end_at))
        ):
            r = p.resignup
            t1 = clock.day_instant(r["month"], r["day"], 3600 * 11)
            seg = segments[-1]
            segments[-1] = Segment(seg.customer, seg.start, t1, "cancellation_requested")
            new = self.new_customer(ch, p, t1 + 1800, r["mode"], suffix="-resignup")
            nws = self.attach_workspaces(new, ch, 1)
            segments.append(Segment(new.id, t1 + 3600, seg.end, seg.reason))
            ws_map = [(cust, ws, start_at, t1), (new, nws, t1 + 3600, end_at)]
        self.make_subscriptions(p, ch, path, segments)
        self.make_usage(p, ch, ws_map, segments, ug)
        return ws

    def consolidated_child(self, p, churn, g):
        cons = p.consolidate
        m = cons["month"]
        seats = cons["seats"] or sum(
            _seat_path(c, p, self.knobs, c.start, m)[m][1] for c in p.children if c.start <= m
        )
        base_child = p.children[0]
        ch = ChildPlan(
            key=f"{p.key}-ent",
            company_id=p.company_id,
            company_name=p.legal,
            domain=p.domain,
            tier0=cons["tier"],
            seats0=seats,
            interval="year" if p.hero != "ixian" else "month",
            period=3,
            phase=1,
            change_day=12,
            start=m,
            start_day=cons["day"],
            u0=sum(c.u0 for c in p.children),
            u_disp=1.0,
            n_workspaces=1,
            meta_mode="hubspot_id",
            email=f"procurement@{p.domain}",
            coupon=None,
            noise=base_child.noise,
            promo={},
            consolidated=True,
        )
        path = _seat_path(ch, p, self.knobs, m, LAST, seats0=seats, tier0=cons["tier"])
        start_at = clock.day_instant(m, cons["day"], 3600 * 10)
        end_at = None
        if churn is not None and churn[0] > m:
            end_at = clock.day_instant(churn[0], churn[1], 3600 * 15)
        cust = self.new_customer(ch, p, start_at - DAY * 2, "hubspot_id")
        ws = self.attach_workspaces(cust, ch, 1)
        seg = [Segment(cust.id, start_at, end_at, "cancellation_requested" if end_at else None)]
        self.make_subscriptions(p, ch, path, seg)
        # Usage of the enterprise workspace continues the children's trajectory.
        st = min(c.start for c in p.children)
        for i in range(m, LAST + 1):
            frac = _active_fraction(i, start_at, end_at)
            if frac <= 0:
                continue
            u = ch.u0 * _factor(i, st, p.pre_u, g) * ch.noise[i] * frac
            self.add_usage(ws[0], i, round(u), 0, start_at, end_at)

    def make_subscriptions(self, p, ch, path, segments):
        for n, seg in enumerate(segments):
            sid = make_id("sub", f"{self.seed}:{ch.key}:{n}:{seg.customer}")
            sub = Subscription(
                id=sid,
                customer_id=seg.customer,
                created=seg.start,
                ended=seg.end,
                cancel_reason=seg.reason,
                interval=ch.interval,
                currency=p.currency,
            )
            if n == 0 and p.trial and not ch.consolidated:
                sub.trial_start, sub.trial_end = seg.start, seg.start + 30 * DAY
            if n == 0 and p.free and not ch.consolidated:
                sub.coupon_id = f"DP100-{p.free}M"
                sub.discount_start = seg.start
                fm = clock.month_of(seg.start) + p.free
                sub.discount_end = clock.day_instant(
                    fm, clock.to_date(seg.start).day, seg.start % DAY
                )
            elif ch.coupon:
                sub.coupon_id, sub.discount_start = ch.coupon, seg.start
            self.items_for(sub, ch, path, seg)
            self.subs.append(sub)

    def items_for(self, sub, ch, path, seg):
        m0 = clock.month_of(seg.start)
        last = LAST if seg.end is None else min(LAST, clock.month_of(seg.end))

        def state_at(t):
            m = clock.month_of(t)
            if m not in path:
                return path[min(path)]
            change_at = clock.day_instant(m, ch.change_day, 3600 * 12)
            if t >= change_at or (m - 1) not in path:
                return path[m]
            return path[m - 1]

        tier, seats = state_at(seg.start)
        plat = self.new_item(sub, tier, "platform", 1, seg.start, ch)
        seat = self.new_item(sub, tier, "seat", seats, seg.start, ch)
        for m in range(m0, last + 1):
            t = clock.day_instant(m, ch.change_day, 3600 * 12)
            if t <= seg.start or (seg.end is not None and t >= seg.end):
                continue
            nt, ns = state_at(t)
            if nt != tier:
                plat.ended = t
                plat = self.new_item(sub, nt, "platform", 1, t, ch)
            if nt != tier or ns != seats:
                seat.ended = t
                seat = self.new_item(sub, nt, "seat", ns, t, ch)
            tier, seats = nt, ns
        if seg.end is not None:
            for it in sub.items:
                if it.ended is None:
                    it.ended = seg.end

    def new_item(self, sub, tier, component, qty, t, ch):
        from .model import Item

        price = self.price(tier, component, sub.currency, sub.interval)
        item = Item(make_id("si", f"{sub.id}:{len(sub.items)}"), price.id, qty, t, None)
        sub.items.append(item)
        return item

    def make_usage(self, p, ch, ws_map, segments, ug):
        st = ch.start
        free_until = None
        if p.trial:
            free_until = segments[0].start + 30 * DAY
        if p.free:
            fm = clock.month_of(segments[0].start) + p.free
            free_until = clock.day_instant(
                fm, clock.to_date(segments[0].start).day, segments[0].start % DAY
            )
        for cust, wss, a, b in ws_map:
            for i in range(clock.month_of(a), LAST + 1):
                frac = _active_fraction(i, a, b, segments)
                if frac <= 0:
                    continue
                u = ch.u0 * _factor(i, st, p.pre_u, ug, p.contractor[0] if p.contractor else None)
                if p.contractor and i >= p.contractor[0]:
                    u *= (1 - p.contractor[1] * 0.6) * 0.75 ** ((i - p.contractor[0]) / 12)
                total = round(u * ch.noise[i] * frac)
                free_frac = _free_fraction(i, a, b, free_until)
                promo = round(total * free_frac) + ch.promo.get(i, 0)
                billable = total - round(total * free_frac)
                shares = [1.0] if len(wss) == 1 else [0.65, 0.35]
                left_b, left_p = billable, promo
                for k, ws in enumerate(wss):
                    if k == len(wss) - 1:
                        wb, wp = left_b, left_p
                    else:
                        wb, wp = int(billable * shares[k]), int(promo * shares[k])
                    left_b -= wb
                    left_p -= wp
                    self.add_usage(ws, i, wb, wp, a, b)

    def add_usage(self, ws, i, billable, promo, a, b):
        if billable <= 0 and promo <= 0:
            return
        key = (ws.lower().replace("-", "_"), i)
        cur = self.usage.setdefault(key, [0, 0])
        cur[0] += billable
        cur[1] += promo
        lo = clock.to_date(a).day if clock.month_of(a) == i else 1
        hi = clock.days_in(i)
        if b is not None and clock.month_of(b) == i:
            hi = max(lo, clock.to_date(b).day - 1) if clock.to_date(b).day > 1 else lo
        days = self.usage_days.setdefault(key, [])
        rng = rng_for(self.seed, f"days:{key}")
        for d in range(lo, hi + 1):
            weekday = clock.first_day(i).replace(day=d).weekday()
            if d not in days and rng.random() < (0.85 if weekday < 5 else 0.25):
                days.append(d)
        if not days:
            days.append(lo)
        days.sort()

    # -- resellers ----------------------------------------------------------------------------
    def reseller_child(self, p, ch, path, start, end_month, churn, ug, reseller=None, ws=None):
        reseller = reseller or p.reseller
        spec = C.RESELLERS[reseller]
        cur = spec["currency"]
        if ws is None:
            ws = self.workspace(ch.ws_style)
            self.workspace_owner[ws.lower().replace("-", "_")] = None
        rng = rng_for(self.seed, f"reseller-names:{p.key}")
        pkey = self.parent_key(p)
        last = end_month if churn is None else min(end_month, churn[0] - 1)
        for i in range(start, last + 1):
            tier, seats = path[i]
            u = ch.u0 * _factor(i, ch.start, p.pre_u, ug, p.contractor[0] if p.contractor else None)
            if p.contractor and i >= p.contractor[0]:
                u *= (1 - p.contractor[1] * 0.6) * 0.75 ** ((i - p.contractor[0]) / 12)
            credits = round(u * ch.noise[i])
            self.add_usage(ws, i, credits, ch.promo.get(i, 0), clock.month_start(i), None)
            overage = max(0, credits - C.INCLUDED_CREDITS[tier])
            usage_gross = (overage * C.OVERAGE_PER_1K[cur][tier] + 500) // 1000
            if p.typo_names and (p.ghost or rng.random() < 0.35):
                raw = rng.choice(p.typo_names)
                key = f"{reseller}|{raw}"
                if not p.ghost and not any(o["source_key"] == key for o in self.overrides):
                    self.overrides.append(
                        {
                            "source": "reseller_customer",
                            "source_key": key,
                            "hubspot_company_id": str(p.company_id),
                            "reason": "typo in reseller statement; matched by partner manager",
                        }
                    )
            else:
                raw = rng.choice(p.name_variants)
            if i == start:
                # The partner's workspace register names the end customer as its first statement did.
                self.reseller_workspaces.append((reseller, raw, ws))
            lines = [
                ("platform", 1, C.PLATFORM_PRICE[cur][tier]),
                ("seats", seats, C.SEAT_PRICE[cur][tier] * seats),
            ]
            if usage_gross > 0:
                if reseller == "fremen":
                    usage_gross = (usage_gross + 2) // 5 * 5
                lines.append(("credits", credits, usage_gross))
            for product, qty, gross in lines:
                if gross <= 0:
                    continue
                pct = spec["margin_pct"]
                if reseller == "fremen":
                    margin, net = None, gross * (100 - pct) // 100
                elif reseller == "guild":
                    margin = (gross * pct + 50) // 100
                    net = gross - margin
                else:
                    margin = None
                    net = (gross * (100 - pct) + 50) // 100
                self.reseller_lines.append(
                    ResellerLine(
                        reseller=reseller,
                        period=i,
                        raw_name=raw,
                        product=product,
                        quantity=qty,
                        gross=gross,
                        margin=margin,
                        net=net,
                        version=1,
                        file_month=i,
                        parent_key=pkey,
                        tier=tier,
                    )
                )
        return ws

    def restate(self):
        """Spacing Partners re-delivers two months; the restated version is the true one."""
        from copy import copy

        for lab in ("2025-08", "2026-03"):
            i = clock.index_of(lab)
            rows = [ln for ln in self.reseller_lines if ln.reseller == "spacing" and ln.period == i]
            credits = sorted((ln for ln in rows if ln.product == "credits"), key=lambda ln: -ln.net)
            wrong = credits[:2]
            for ln in rows:
                first = copy(ln)
                if ln in wrong:
                    first.net = ln.net * 112 // 100
                    first.quantity = ln.quantity * 112 // 100
                    first.gross = None
                self.reseller_lines.append(first)
                ln.version, ln.file_month = 2, i + 2

    # -- contracts ----------------------------------------------------------------------------
    def manual_contracts(self, p, churn):
        mp = p.manual
        cust = self._enterprise_customer(p)
        if cust is None:
            return
        m, c0 = mp["c0"], mp["c0"]
        for n, per in enumerate(mp["periods"]):
            if m > LAST:
                break
            if churn is not None and m >= churn[0]:
                break
            pre = (1 + mp["pre"]) ** (max(0, min(m, A) - c0) / 12)
            post = (1 + self.knobs.manual_growth * mp["hp"]) ** (max(0, m - max(c0, A)) / 12)
            annual = round(mp["m0"] * pre * post / 1200) * 1200
            if mp.get("consolidation"):
                annual = round(mp["m0"] * (1 + self.knobs.manual_growth * 0.25) / 1200) * 1200
            amount = annual * per // 12
            disc = amount * mp["discount"][n] // 100
            created = clock.day_instant(m, 1, 3600 * 14) - DAY * 3
            period_start, period_end = clock.month_start(m), clock.month_start(m + per)
            inv_key = f"{p.key}:{n}"
            if mp["void"][n]:
                self.manual.append(
                    ManualLine(
                        make_id("in", inv_key + ":void"),
                        make_id("il", inv_key + ":void"),
                        cust.id,
                        cust.currency,
                        amount + 1_000_00 * (1 + n % 3),
                        0,
                        period_start,
                        period_end,
                        "void",
                        created - DAY * 2,
                        f"Enterprise agreement OF-{p.idx:03d}-{n + 1} (draft)",
                    )
                )
            status = "open" if m >= LAST - 1 and self.rng.random() < 0.5 else "paid"
            deal_id = 30_000_000 + p.idx * 100 + n
            self.manual.append(
                ManualLine(
                    make_id("in", inv_key),
                    make_id("il", inv_key),
                    cust.id,
                    cust.currency,
                    amount,
                    disc,
                    period_start,
                    period_end,
                    status,
                    created,
                    f"Enterprise agreement OF-{p.idx:03d}-{n + 1}",
                    deal_id,
                )
            )
            self.deals.append(
                Deal(
                    id=deal_id,
                    company_id=p.company_id,
                    name=f"{p.base} - {'Renewal' if n else 'Enterprise'} {clock.label(m)}",
                    amount=f"{(amount - disc) / 100:.2f}",
                    close_date=created - DAY * 5,
                    stage="closedwon",
                    pipeline="enterprise",
                    is_design_partner="",
                    pilot="",
                    reseller="",
                    contract_start=clock.first_day(m).isoformat(),
                    contract_end=clock.add_days(clock.first_day(m + per), -1).isoformat(),
                    owner_id=p.owner_id,
                )
            )
            m += per

    def _enterprise_customer(self, p):
        if p.consolidate:
            key = make_id("cus", f"{self.seed}:{p.key}-ent")
        else:
            key = make_id("cus", f"{self.seed}:{p.children[0].key}")
        for c in reversed(self.customers):
            if c.id == key:
                return c
        return None

    def deals_for(self, p, churn):
        if p.ghost:
            return
        rng = rng_for(self.seed, f"deals:{p.key}")
        ch = p.children[0]
        first = ch.start
        flags = {"is_design_partner": "", "pilot": "", "reseller": ""}
        if p.motion == "design_partner":
            flags["is_design_partner"] = rng.choices(
                ["true", "Yes", "1", ""], weights=[45, 15, 10, 30]
            )[0]
            flags["pilot"] = rng.choices(["true", "", "pilot"], weights=[30, 60, 10])[0]
        elif p.motion == "reseller":
            flags["reseller"] = rng.choices(
                [C.RESELLERS[p.reseller]["name"], p.reseller.title(), ""], weights=[50, 30, 20]
            )[0]
        elif rng.random() < 0.06:
            flags["pilot"] = "true"
        amount = (
            C.PLATFORM_PRICE[p.currency][ch.tier0] + C.SEAT_PRICE[p.currency][ch.tier0] * ch.seats0
        ) * 12
        self.deals.append(
            Deal(
                id=30_000_000 + p.idx * 100 + 99,
                company_id=p.company_id,
                name=f"{p.base} - New business",
                amount=f"{amount / 100:.2f}" if rng.random() < 0.85 else "",
                close_date=clock.day_instant(first, max(1, ch.start_day - 1), 3600 * 16),
                stage="closedwon",
                pipeline="default" if p.motion != "reseller" else "partner",
                contract_start="",
                contract_end="",
                owner_id=p.owner_id,
                **flags,
            )
        )

    def build_abandoned(self, p):
        ch = p.children[0]
        start_at = clock.day_instant(ch.start, ch.start_day, 3600 * 8)
        cust = self.new_customer(ch, p, start_at - 600, ch.meta_mode)
        cust.parent_key = str(p.company_id)
        self.attach_workspaces(cust, ch, 1)
        sub = Subscription(
            make_id("sub", f"{self.seed}:{ch.key}:trial"),
            cust.id,
            start_at,
            start_at + 30 * DAY,
            "trial_expired",
            "month",
            p.currency,
        )
        sub.trial_start, sub.trial_end = start_at, start_at + 30 * DAY
        path = {ch.start: (ch.tier0, ch.seats0), ch.start + 1: (ch.tier0, ch.seats0)}
        self.items_for(sub, ch, path, Segment(cust.id, start_at, start_at + 30 * DAY, None))
        self.subs.append(sub)
        for i in (ch.start, ch.start + 1):
            if i <= LAST:
                frac = _active_fraction(i, start_at, start_at + 30 * DAY)
                promo = int(ch.u0 * 0.4 * frac)
                self.add_usage(cust.workspaces[0], i, 0, promo, start_at, start_at + 30 * DAY)
        self.abandoned_companies = getattr(self, "abandoned_companies", [])
        self.abandoned_companies.append(p)

    def build_test(self, ch):
        start_at = clock.day_instant(ch.start, ch.start_day, 3600 * 7)
        cust = self.new_customer(ch, None, start_at - 300, "none", email=ch.email, suffix="-test")
        cust.name = "CHOAM AI (internal)" if "choam" in ch.email.lower() else "Test account"
        cust.currency = "eur" if "eur" in ch.email else "usd"
        self.attach_workspaces(cust, ch, 1)
        p = ParentPlan(
            key=ch.key,
            idx=0,
            base="",
            legal="",
            country="US",
            currency=cust.currency,
            segment="",
            motion="test",
            reseller=None,
            company_id=0,
            domain="choam.ai",
            children=[ch],
            gp=1.2,
            pre=0.4,
            pre_u=1.0,
            churn_weight=0,
            churn_key=0,
            churn_month=0,
            churn_day=0,
        )
        path = _seat_path(ch, p, Knobs(seat_growth=1.0), ch.start, LAST)
        seg = Segment(cust.id, start_at, None, None)
        sub_key = len(self.subs)
        self.make_subscriptions(p, ch, path, [seg])
        del sub_key
        for i in range(ch.start, LAST + 1):
            u = ch.u0 * 0.5 * ch.noise[i] * _active_fraction(i, start_at, None)
            self.add_usage(cust.workspaces[0], i, int(u), 0, start_at, None)

    def build_companies(self):
        rng = rng_for(self.seed, "companies")
        seg_raw = {
            "Enterprise": ["Enterprise", "Ent", "enterprise ", "ENT", "Enterprise"],
            "Mid-Market": ["Mid-Market", "MM", "mid market", "Mid Market", "MM "],
            "SMB": ["SMB", "smb", "Small business", "SMB "],
        }
        for p in self.plan.parents + getattr(self, "abandoned_companies", []):
            if p.ghost:
                continue
            created = clock.day_instant(max(0, p.children[0].start - 1), rng.randint(1, 28))
            domain = p.domain
            style = rng.random()
            if style < 0.2:
                domain = f"https://www.{domain}/"
            elif style < 0.35:
                domain = f"www.{domain}"
            elif style < 0.4:
                domain = domain.upper()
            self.companies.append(
                Company(
                    id=p.company_id,
                    name=p.legal,
                    domain=domain,
                    parent_id=None,
                    segment_raw=rng.choice(seg_raw[p.segment]),
                    country=p.country,
                    created=created,
                    owner_id=p.owner_id,
                    lifecycle="customer" if p in self.plan.parents else "opportunity",
                )
            )
            if len(p.children) > 1:
                for ch in p.children:
                    self.companies.append(
                        Company(
                            id=ch.company_id,
                            name=ch.company_name,
                            domain=ch.domain,
                            parent_id=p.company_id,
                            segment_raw=rng.choice(["", "", "SMB", "MM"]),
                            country=p.country,
                            created=created + DAY * rng.randint(1, 60),
                            owner_id=p.owner_id,
                        )
                    )
            if p.dup_company_id:
                dup_name = rng.choice([p.legal.upper(), p.legal.lower(), p.base.title(), p.legal])
                dup_domain = f"{slug(p.base).replace('-', '')}.io"
                self.companies.append(
                    Company(
                        id=p.dup_company_id,
                        name=dup_name,
                        domain=dup_domain,
                        parent_id=None,
                        segment_raw=rng.choice(["", "SMB", "Ent", "MM"]),
                        country=p.country,
                        created=created + DAY * rng.randint(30, 300),
                        owner_id=p.owner_id,
                        dup_of=p.company_id,
                    )
                )
                self.overrides.append(
                    {
                        "source": "hubspot_company",
                        "source_key": str(p.dup_company_id),
                        "hubspot_company_id": str(p.company_id),
                        "reason": "duplicate HubSpot record; merge pending in CRM",
                    }
                )
        for name, cid in self.plan.reseller_companies.items():
            spec = C.RESELLERS[name]
            self.companies.append(
                Company(
                    id=cid,
                    name=spec["name"],
                    domain=f"{name}-partners.com",
                    parent_id=None,
                    segment_raw="Partner",
                    country=spec["countries"][0],
                    created=clock.day_instant(1, 10),
                    owner_id=self.plan.owners[0][0],
                    lifecycle="partner",
                )
            )
        self.companies.extend(self.plan.prospects)


def _active_fraction(i, a, b, segments=None) -> float:
    """Share of month i during which the customer had an active subscription."""
    ms, me = clock.month_start(i), clock.month_start(i + 1)
    spans = [(s.start, s.end) for s in segments] if segments else [(a, b)]
    active = 0
    for s, e in spans:
        s2 = max(s, a, ms)
        e2 = min(e if e is not None else me, b if b is not None else me, me)
        if e2 > s2:
            active += e2 - s2
    return active / (me - ms)


def _free_fraction(i, a, b, free_until) -> float:
    if free_until is None:
        return 0.0
    ms, me = clock.month_start(i), clock.month_start(i + 1)
    s = max(ms, a)
    e = min(me, b if b is not None else me)
    if e <= s:
        return 0.0
    free = max(0, min(e, free_until) - s)
    return free / (e - s)


def make_fx(seed: int) -> dict[str, dict]:
    """Daily USD-per-unit rates on business days; USD strengthens over the headline year."""
    rng = rng_for(seed, "fx")
    anchors = {"eur": (1.075, 1.112, 1.078), "gbp": (1.265, 1.318, 1.278)}
    out: dict[str, dict] = {"eur": {}, "gbp": {}}
    start, end = clock.first_day(0), clock.last_day(clock.N_MONTHS - 1)
    noise = {"eur": 0.0, "gbp": 0.0}
    holidays = {d for d in clock.daterange(start, end) if d.weekday() < 5 and rng.random() < 0.015}
    for d in clock.daterange(start, end):
        mi = (d.year * 12 + d.month - 1) - (clock.FIRST_YEAR * 12 + clock.FIRST_MONTH - 1)
        pos = mi + (d.day - 1) / clock.days_in(mi)
        for cur, (a, b, c) in anchors.items():
            trend = a + (b - a) * pos / A if pos <= A else b + (c - b) * (pos - A) / (LAST + 1 - A)
            noise[cur] = noise[cur] * 0.9 + rng.gauss(0, 0.0025)
            if d.weekday() >= 5 or d in holidays:
                continue
            out[cur][d.isoformat()] = f"{trend + noise[cur]:.6f}"
    return out


def generate_world(seed: int = C.SEED, knobs: Knobs | None = None) -> World:
    plan = make_plan(seed)
    return Builder(plan, knobs or Knobs()).build()


def plan_and_world(seed: int = C.SEED, knobs: Knobs | None = None):
    plan = make_plan(seed)
    return plan, Builder(plan, knobs or Knobs()).build()


__all__ = ["Builder", "Knobs", "generate_world", "make_plan", "normalize_company_name"]
