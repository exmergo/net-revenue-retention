"""The locked policies of #1, written as executable rules over the world.

Every rule here is also documented in ``docs/requests/001-raw-sources.md`` so the governed
dbt models of Phase 3 can implement it in SQL and reproduce ``truth.json`` exactly.

Amounts are integers. Committed ARR is held in *micro* units (minor units x 100) so percentage
coupons stay exact; usage and reseller amounts are plain minor units.
"""

from __future__ import annotations

import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal, getcontext

from . import clock
from . import config as C
from .model import Customer, ManualLine, ResellerLine, Subscription, World
from .names import normalize_company_name

getcontext().prec = 40
DUNNING_WINDOW = 30 * 86_400
CENT = Decimal("0.01")


# ---------------------------------------------------------------- identity ----------------


def is_test_email(email: str) -> bool:
    e = email.strip().lower()
    return e.endswith("@choam.ai") or e.startswith("test+")


def normalize_domain(raw: str | None) -> str | None:
    if not raw:
        return None
    d = raw.strip().lower()
    d = re.sub(r"^https?://", "", d)
    d = re.sub(r"^www\.", "", d)
    d = d.split("/")[0].strip()
    return d or None


def email_domain(email: str) -> str:
    return email.strip().lower().split("@")[-1]


def normalize_workspace(raw: str) -> str:
    return raw.strip().lower().replace("-", "_")


def workspaces_of(meta: dict) -> list[str]:
    raw = meta.get("workspace_id") or ""
    return [normalize_workspace(w) for w in raw.split(",") if w.strip()]


def normalize_segment(raw: str | None) -> str:
    s = (raw or "").strip().lower()
    if not s:
        return "Unknown"
    if s.startswith("ent"):
        return "Enterprise"
    if s in ("mm", "mid-market", "mid market", "midmarket"):
        return "Mid-Market"
    if s in ("smb", "small business"):
        return "SMB"
    if s == "partner":
        return "Partner"
    return "Unknown"


class Spine:
    """Account spine: Stripe customer / reseller name -> canonical company -> parent account.

    Order (locked in #1): HubSpot id in Stripe metadata (keys hubspot_id, hs_company, crm_id,
    digits only) -> normalized email domain = normalized HubSpot domain -> reviewed seed
    ``account_overrides.csv``. A ``hubspot_company`` override folds a duplicate HubSpot record
    into its canonical company. The parent is the top of the canonical parent_company_id chain.
    """

    META_KEYS = ("hubspot_id", "hs_company", "crm_id")

    def __init__(self, world: World):
        self.companies = {c.id: c for c in world.companies}
        self.override = {
            (o["source"], o["source_key"]): int(o["hubspot_company_id"]) for o in world.overrides
        }
        self.by_domain: dict[str, int] = {}
        dup_domains = set()
        for c in world.companies:
            d = normalize_domain(c.domain)
            if d is None:
                continue
            if d in self.by_domain:
                dup_domains.add(d)
            self.by_domain[d] = c.id
        for d in dup_domains:
            del self.by_domain[d]
        self.by_name: dict[str, set[str]] = defaultdict(set)
        for c in world.companies:
            if c.lifecycle == "partner":
                continue
            self.by_name[normalize_company_name(c.name)].add(self.parent_of_company(c.id))

    def canonical(self, cid: int) -> int:
        seen = set()
        while ("hubspot_company", str(cid)) in self.override and cid not in seen:
            seen.add(cid)
            cid = self.override[("hubspot_company", str(cid))]
        return cid

    def parent_of_company(self, cid: int) -> str:
        cid = self.canonical(cid)
        while self.companies[cid].parent_id is not None:
            cid = self.canonical(self.companies[cid].parent_id)
        return str(cid)

    def company_of_customer(self, cust: Customer) -> int | None:
        if is_test_email(cust.email):
            return None
        for key in self.META_KEYS:
            raw = cust.metadata.get(key)
            if raw:
                digits = re.sub(r"\D", "", str(raw))
                if digits and int(digits) in self.companies:
                    return self.canonical(int(digits))
        cid = self.by_domain.get(email_domain(cust.email))
        if cid is not None:
            return self.canonical(cid)
        cid = self.override.get(("stripe_customer", cust.id))
        if cid is not None:
            return self.canonical(cid)
        return None

    def parent_of_customer(self, cust: Customer) -> str | None:
        cid = self.company_of_customer(cust)
        return None if cid is None else self.parent_of_company(cid)

    def by_name_parent(self, raw: str) -> str | None:
        parents = self.by_name.get(normalize_company_name(raw), set())
        return next(iter(parents)) if len(parents) == 1 else None

    def parent_of_reseller_name(self, reseller: str, raw: str) -> str:
        parents = self.by_name.get(normalize_company_name(raw), set())
        if len(parents) == 1:
            return next(iter(parents))
        cid = self.override.get(("reseller_customer", f"{reseller}|{raw}"))
        if cid is not None:
            return self.parent_of_company(cid)
        return C.RESELLERS[reseller]["placeholder"]


# ---------------------------------------------------------------- committed ---------------


def _active(created: int, ended: int | None, t: int) -> bool:
    return created <= t and (ended is None or ended > t)


def subscription_arr_micro(sub: Subscription, t: int, prices: dict, pct_of: dict) -> int:
    """Committed ARR of one subscription at instant t, in micro units of its currency."""
    if not _active(sub.created, sub.ended, t):
        return 0
    if sub.trial_end is not None and sub.trial_end > t:
        return 0
    pct = 0
    if (
        sub.coupon_id
        and sub.discount_start is not None
        and _active(sub.discount_start, sub.discount_end, t)
    ):
        pct = pct_of[sub.coupon_id]
    total = 0
    for it in sub.items:
        if _active(it.created, it.ended, t):
            pr = prices[it.price_id]
            mult = 12 if pr.interval == "month" else 1
            total += pr.unit_amount * it.quantity * mult * (100 - pct)
    return total


def dunning_carries(
    subs: list[Subscription], window: int = DUNNING_WINDOW
) -> list[tuple[Subscription, int, int]]:
    """(cancelled subscription, gap start, gap end) for each cancel + re-subscribe within
    ``window`` seconds (the governed policy: 30 days; the sensitivity recipe also reads 0 and 60)."""
    out = []
    for s1 in subs:
        if s1.ended is None:
            continue
        nxt = [s2 for s2 in subs if s2 is not s1 and s1.ended < s2.created <= s1.ended + window]
        if nxt:
            out.append((s1, s1.ended, min(s2.created for s2 in nxt)))
    return out


def months_between(start: int, end: int) -> int:
    return clock.month_of(end) - clock.month_of(start)


def manual_arr_micro(line: ManualLine, t: int) -> int:
    if line.status not in ("paid", "open"):
        return 0
    if not (line.period_start <= t < line.period_end):
        return 0
    months = months_between(line.period_start, line.period_end)
    value = (line.amount - line.discount) * 12 * 100
    assert value % months == 0, line
    return value // months


# ---------------------------------------------------------------- usage -------------------


def rate_usage(world: World) -> dict[tuple[str, int], int]:
    return {k: v[0] for k, v in rate_usage_detail(world).items()}


def rate_usage_detail(world: World) -> dict[tuple[str, int], tuple[int, str, int]]:
    """Rated overage (minor units) per Stripe customer and service month.

    Billable credits of the customer's workspaces (from Stripe metadata) in the month, less the
    included credits of the latest platform item overlapping the month, priced per 1,000 credits
    at the overage price of that tier in the customer's currency, rounded half up.
    """
    prices = {p.id: p for p in world.prices}
    ws_owner = {}
    for cust in world.customers:
        for ws in workspaces_of(cust.metadata):
            assert ws not in ws_owner, f"workspace {ws} mapped twice"
            ws_owner[ws] = cust.id
    billable: dict[tuple[str, int], int] = defaultdict(int)
    for u in world.usage:
        owner = ws_owner.get(u.workspace)
        if owner is not None:
            billable[(owner, u.month)] += u.billable
    subs_by_cust = defaultdict(list)
    for s in world.subscriptions:
        subs_by_cust[s.customer_id].append(s)
    currency = {c.id: c.currency for c in world.customers}
    out = {}
    for (cust, month), credits in billable.items():
        ms, me = clock.month_start(month), clock.month_end(month)
        best = None
        for s in subs_by_cust[cust]:
            for it in s.items:
                pr = prices[it.price_id]
                if pr.component != "platform":
                    continue
                overlaps = it.created <= me and (it.ended is None or it.ended > ms)
                if overlaps and (
                    best is None or (it.created, it.id) > (best[0].created, best[0].id)
                ):
                    best = (it, pr)
        if best is None:
            continue
        tier = best[1].tier
        over = max(0, credits - C.INCLUDED_CREDITS[tier])
        amount = (over * C.OVERAGE_PER_1K[currency[cust]][tier] + 500) // 1000
        if amount > 0:
            out[(cust, month)] = (amount, tier, over)
    return out


def latest_reseller_lines(lines: list[ResellerLine]) -> list[ResellerLine]:
    """Restated statements replace the whole period: keep the highest version per period."""
    top: dict[tuple[str, int], int] = {}
    for ln in lines:
        k = (ln.reseller, ln.period)
        top[k] = max(top.get(k, 0), ln.version)
    return [ln for ln in lines if ln.version == top[(ln.reseller, ln.period)]]


# ---------------------------------------------------------------- FX ----------------------


def month_end_rates(world: World) -> list[dict[str, Decimal]]:
    """USD per unit at each month-end: the last published rate on or before the last day."""
    out = []
    for i in range(clock.N_MONTHS):
        last = clock.last_day(i).isoformat()
        rates = {"usd": Decimal(1)}
        for cur, series in world.fx.items():
            best = max(d for d in series if d <= last)
            rates[cur] = Decimal(series[best])
        out.append(rates)
    return out


def month_average_rates_micro(world: World) -> list[dict[str, int]]:
    """USD per unit for each month's flows, in millionths: the mean of the forward-filled daily
    rate over the days of the month that carry a rate, rounded half up to the millionth.

    Monthly billed revenue (a flow) converts at this rate; ARR (a balance) at the month-end rate.
    Integers, so the dbt model reproduces it exactly: (2 x sum + n) // (2 x n).
    """
    out = []
    for i in range(clock.N_MONTHS):
        days = [d.isoformat() for d in clock.daterange(clock.first_day(i), clock.last_day(i))]
        rates = {"usd": 1_000_000}
        for cur, series in world.fx.items():
            published = sorted(series)
            micro = []
            for day in days:
                prior = [d for d in published if d <= day]
                if prior:
                    micro.append(int(Decimal(series[prior[-1]]) * 1_000_000))
            n = len(micro)
            rates[cur] = (2 * sum(micro) + n) // (2 * n)
        out.append(rates)
    return out


def revenue_cents(committed_arr_micro: dict[str, int], usage_minor: dict[str, int], rates_micro):
    """(committed, usage) monthly billed revenue in USD cents, each rounded half up once after
    summing currencies. Committed revenue is committed ARR / 12."""
    com = sum(v * rates_micro[cur] for cur, v in committed_arr_micro.items())
    use = sum(v * rates_micro[cur] for cur, v in usage_minor.items())
    # committed: micro units (minor x 100) x 1e6 per unit / 12 -> cents: divide by 12 x 100 x 1e6
    return (com + 600_000_000) // 1_200_000_000, (use + 500_000) // 1_000_000


def to_usd(amounts: dict[str, int], rates: dict[str, Decimal], scale: int) -> Decimal:
    """Sum of local amounts (scale: units per currency unit) converted, rounded half up to cents."""
    total = sum((Decimal(v) * rates[cur] / scale for cur, v in amounts.items() if v), Decimal(0))
    return total.quantize(CENT, rounding=ROUND_HALF_UP)
