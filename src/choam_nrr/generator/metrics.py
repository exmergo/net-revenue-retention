"""Reference implementation of every #1 metric over the clean world: the source of truth.json.

The naive -> governed bridge is a chain of nine views, each changing exactly one thing:

    0 naive        Stripe customer grain, subscription items only, coupons applied, trials 0,
                   month-end spot FX, test accounts included
    1 excl_test    test / internal customers removed
    2 company      duplicate Stripe customers merged (grain: canonical HubSpot company)
    3 parent       rolled up to the parent account
    4 dunning      cancel + re-subscribe within 30 days carries the cancelled ARR
    5 manual       sales-led manual invoices included
    6 usage        rated usage, trailing 3 complete months x4, included
    7 reseller     reseller statements, net of margin, included (reported currency)
    8 governed     constant currency at base-month (M-12) rates
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from . import clock
from .model import World
from .policy import (
    DUNNING_WINDOW,
    Spine,
    dunning_carries,
    latest_reseller_lines,
    manual_arr_micro,
    month_average_rates_micro,
    month_end_rates,
    normalize_segment,
    normalize_workspace,
    rate_usage,
    revenue_cents,
    subscription_arr_micro,
    to_usd,
    workspaces_of,
)

N = clock.N_MONTHS
DP_COUPON_PREFIX = "DP100-"  # design partners' free months: 100% off for 3 or 6 months
ME = [clock.month_end(i) for i in range(N)]
ZERO = Decimal("0.00")

VIEWS = [
    # name, include_test, grain, dunning, manual, usage, reseller, constant_fx
    ("naive", True, "customer", False, False, False, False, False),
    ("excl_test", False, "customer", False, False, False, False, False),
    ("company", False, "company", False, False, False, False, False),
    ("parent", False, "parent", False, False, False, False, False),
    ("dunning", False, "parent", True, False, False, False, False),
    ("manual", False, "parent", True, True, False, False, False),
    ("usage", False, "parent", True, True, True, False, False),
    ("reseller", False, "parent", True, True, True, True, False),
    ("governed", False, "parent", True, True, True, True, True),
]
STEP_LABELS = {
    "excl_test": "Test/internal customers removed",
    "company": "Duplicate Stripe customers merged",
    "parent": "Parent rollup",
    "dunning": "Dunning continuity",
    "manual": "Sales-led manual invoices included",
    "usage": "Usage T3Mx4 included",
    "reseller": "Reseller revenue, net of margin",
    "governed": "Constant currency",
}


def _zeros():
    return [0] * N


class Ledger:
    """Per-customer and per-parent monthly atoms, aggregated into each bridge view.

    The keyword arguments describe the sensitivity scenarios of ``choam-nrr question
    sensitivity`` and ``motions``; their defaults are the governed policy:

    * ``dunning_window``  cancel + re-subscribe gap (seconds) that counts as continuous;
    * ``dp_list_price``   value design partners' free months (the 100% ``DP100-*`` coupons) at
                          list price instead of 0;
    * ``usage_mode``      ``t3m_x4`` (usage of M-2..M x4) or ``current_x12`` (usage of M x12).
    """

    def __init__(
        self,
        world: World,
        *,
        dunning_window: int = DUNNING_WINDOW,
        dp_list_price: bool = False,
        usage_mode: str = "t3m_x4",
    ):
        self.world = world
        self.spine = Spine(world)
        self.rates = month_end_rates(world)
        self.usage_mode = usage_mode
        prices = {p.id: p for p in world.prices}
        pct_of = {c.id: c.percent_off for c in world.coupons}
        if dp_list_price:
            pct_of = {k: 0 if k.startswith(DP_COUPON_PREFIX) else v for k, v in pct_of.items()}
        subs_by_cust = defaultdict(list)
        for s in world.subscriptions:
            subs_by_cust[s.customer_id].append(s)
        self.subs_by_cust = subs_by_cust
        self.customers = world.customers
        self.cust_company = {}
        self.cust_parent = {}
        for c in world.customers:
            self.cust_company[c.id] = self.spine.company_of_customer(c)
            self.cust_parent[c.id] = self.spine.parent_of_customer(c)
        self.sub = defaultdict(_zeros)
        self.carry = defaultdict(_zeros)
        self.manual = defaultdict(_zeros)
        for cid, subs in subs_by_cust.items():
            for s in subs:
                for i in range(clock.month_of(s.created), N):
                    v = subscription_arr_micro(s, ME[i], prices, pct_of)
                    if v:
                        self.sub[cid][i] += v
            for s1, gap_start, gap_end in dunning_carries(subs, dunning_window):
                value = subscription_arr_micro(s1, gap_start - 1, prices, pct_of)
                for i in range(N):
                    if gap_start <= ME[i] < gap_end:
                        self.carry[cid][i] += value
        for ln in world.manual_lines:
            for i in range(N):
                v = manual_arr_micro(ln, ME[i])
                if v:
                    self.manual[ln.customer_id][i] += v
        self.usage = defaultdict(_zeros)
        for (cid, i), amount in rate_usage(world).items():
            self.usage[cid][i] += amount
        # Reseller statements, resolved to parents, net of margin.
        self.res_committed = defaultdict(lambda: defaultdict(_zeros))  # parent -> cur -> micro
        self.res_usage = defaultdict(lambda: defaultdict(_zeros))  # parent -> cur -> minor
        self.res_first: dict[str, tuple[int, str]] = {}
        from . import config as C

        for ln in latest_reseller_lines(world.reseller_lines):
            parent = self.spine.parent_of_reseller_name(ln.reseller, ln.raw_name)
            cur = C.RESELLERS[ln.reseller]["currency"]
            if ln.product == "credits":
                self.res_usage[parent][cur][ln.period] += ln.net
            else:
                self.res_committed[parent][cur][ln.period] += ln.net * 12 * 100
            first = self.res_first.get(parent)
            if first is None or (ln.period, ln.reseller) < first:
                self.res_first[parent] = (ln.period, ln.reseller)
        self._views: dict[str, dict] = {}

    # -- aggregation ---------------------------------------------------------------------
    def view(self, name: str):
        if name in self._views:
            return self._views[name]
        spec = next(v for v in VIEWS if v[0] == name)
        _, include_test, grain, dunning, manual, usage, reseller, _const = spec
        committed = defaultdict(lambda: defaultdict(_zeros))  # key -> cur -> [micro]
        used = defaultdict(lambda: defaultdict(_zeros))  # key -> cur -> [minor/month]
        for c in self.customers:
            if c.is_test and not include_test:
                continue
            if grain == "customer":
                key = c.id
            elif grain == "company":
                key = self.cust_company[c.id]
            else:
                key = self.cust_parent[c.id]
            if key is None:
                continue
            cur = c.currency
            for i in range(N):
                v = self.sub[c.id][i]
                if dunning:
                    v += self.carry[c.id][i]
                if manual:
                    v += self.manual[c.id][i]
                if v:
                    committed[key][cur][i] += v
                if usage and self.usage[c.id][i]:
                    used[key][cur][i] += self.usage[c.id][i]
        if reseller:
            for parent, by_cur in self.res_committed.items():
                for cur, vals in by_cur.items():
                    for i, v in enumerate(vals):
                        committed[parent][cur][i] += v
            for parent, by_cur in self.res_usage.items():
                for cur, vals in by_cur.items():
                    for i, v in enumerate(vals):
                        used[parent][cur][i] += v
        keys = set(committed) | set(used)
        out = {"committed": committed, "usage": used, "keys": sorted(keys, key=str)}
        self._views[name] = out
        return out

    def arr(self, view, key, m: int, rates) -> tuple[Decimal, Decimal]:
        """(committed, usage) ARR in USD for one key at month-end m, at the given rates."""
        if m < 0:
            return ZERO, ZERO
        com = {cur: vals[m] for cur, vals in view["committed"].get(key, {}).items()}
        use = {}
        for cur, vals in view["usage"].get(key, {}).items():
            if self.usage_mode == "current_x12":
                use[cur] = 12 * vals[m]
            else:
                use[cur] = 4 * sum(vals[j] for j in range(max(0, m - 2), m + 1))
        return to_usd(com, rates, 10_000), to_usd(use, rates, 100)

    # -- retention -----------------------------------------------------------------------
    def retention(self, name: str, m: int, keys_filter=None, constant: bool | None = None):
        spec = next(v for v in VIEWS if v[0] == name)
        constant = spec[7] if constant is None else constant
        view = self.view(name)
        rb = self.rates[m - 12]
        rm = rb if constant else self.rates[m]
        rows = []
        for key in view["keys"]:
            if keys_filter is not None and not keys_filter(key):
                continue
            bc, bu = self.arr(view, key, m - 12, rb)
            base = bc + bu
            if base <= 0:
                continue
            cc, cu = self.arr(view, key, m, rm)
            rows.append((key, bc, bu, cc, cu))
        return rows


def _ratio(num: Decimal, den: Decimal) -> float | None:
    if den == 0:
        return None
    return round(float(num / den), 6)


def summarize(rows) -> dict:
    base = sum((r[1] + r[2] for r in rows), ZERO)
    cur = sum((r[3] + r[4] for r in rows), ZERO)
    base_c = sum((r[1] for r in rows), ZERO)
    cur_c = sum((r[3] for r in rows), ZERO)
    capped = sum((min(r[3] + r[4], r[1] + r[2]) for r in rows), ZERO)
    retained = sum(1 for r in rows if r[3] + r[4] > 0)
    return {
        "base_arr": str(base),
        "current_arr": str(cur),
        "capped_arr": str(capped),
        "base_arr_committed": str(base_c),
        "current_arr_committed": str(cur_c),
        "nrr": _ratio(cur, base),
        "nrr_committed": _ratio(cur_c, base_c),
        "grr": _ratio(capped, base),
        "eligible_parents": len(rows),
        "retained_parents": retained,
        "logo_retention": _ratio(Decimal(retained), Decimal(len(rows))) if rows else None,
    }


def headline(world: World, months=(clock.HEADLINE,)) -> dict:
    """The calibration targets (fast path: only the months asked for)."""
    led = Ledger(world)
    out = {}
    for m in months:
        gov = summarize(led.retention("governed", m))
        naive = summarize(led.retention("naive", m))
        motions = {}
        for motion in ("design_partner", "free_trial", "direct", "reseller"):
            keys = {k for k, p in world.parents.items() if p.motion == motion}
            motions[motion] = summarize(led.retention("governed", m, lambda k, ks=keys: k in ks))
        bridge = {v[0]: summarize(led.retention(v[0], m))["nrr"] for v in VIEWS}
        out[m] = {
            "governed": gov,
            "naive": naive,
            "motions": motions,
            "bridge": bridge,
            "arr": str(total_arr(led, m)),
        }
    return out


def total_arr(led: Ledger, m: int, constant: bool = False) -> Decimal:
    view = led.view("governed")
    rates = led.rates[m - 12] if constant else led.rates[m]
    return sum((sum(led.arr(view, k, m, rates), ZERO) for k in view["keys"]), ZERO)


# ---------------------------------------------------------------- truth -------------------


def derive_motion(world: World, led: Ledger, parent: str, first_paid: int) -> str:
    dp_parents = {led.spine.by_name_parent(row["company"]) for row in world.design_partner_rows}
    if parent in dp_parents:
        return "design_partner"
    if any(vals[first_paid] for vals in led.res_committed.get(parent, {}).values()):
        return "reseller"
    if parent.startswith("UNMAPPED-"):
        return "reseller"
    subs = [
        s
        for c in world.customers
        if led.cust_parent[c.id] == parent
        for s in led.subs_by_cust[c.id]
    ]
    if subs and min(subs, key=lambda s: (s.created, s.id)).trial_start is not None:
        return "free_trial"
    return "direct"


def _reseller_workspace_truth(world: World, led) -> dict[str, dict]:
    """Each workspace on a partner's register that no Stripe customer claims, and its parent.

    The end customer resolves exactly as the partner's statement lines do (by name, then a
    reviewed override, else the reseller's placeholder), so cost lands where revenue does. A
    workspace a Stripe customer also lists keeps the Stripe mapping."""
    stripe = {ws for c in world.customers for ws in workspaces_of(c.metadata)}
    out: dict[str, dict] = {}
    for reseller, raw, ws_raw in world.reseller_workspaces:
        ws = normalize_workspace(ws_raw)
        if ws in stripe:
            continue
        parent = led.spine.parent_of_reseller_name(reseller, raw)
        assert out.get(ws, {}).get("parent_account_id", parent) == parent, ws
        out[ws] = {"reseller": reseller, "end_customer": raw, "parent_account_id": parent}
    return dict(sorted(out.items()))


def build_truth(world: World) -> dict:
    led = Ledger(world)
    view = led.view("governed")
    rates = led.rates
    parents_out = {}
    first_paid = {}
    channel = {}
    for key in view["keys"]:
        months = {}
        fp = None
        last_active = None
        for i in range(N):
            c_rep, u_rep = led.arr(view, key, i, rates[i])
            if i >= 12:
                c_con, u_con = led.arr(view, key, i, rates[i - 12])
            else:
                c_con = u_con = None
            if c_rep + u_rep > 0:
                fp = i if fp is None else fp
                last_active = i
            if c_rep or u_rep or (c_con or u_con):
                months[clock.label(i)] = {
                    "committed": str(c_rep),
                    "usage": str(u_rep),
                    "total": str(c_rep + u_rep),
                    "committed_constant": None if c_con is None else str(c_con),
                    "usage_constant": None if u_con is None else str(u_con),
                    "total_constant": None if c_con is None else str(c_con + u_con),
                }
        if fp is None:
            continue
        first_paid[key] = fp
        res_active = any(vals[last_active] for vals in led.res_committed.get(key, {}).values())
        channel[key] = "reseller" if res_active else "direct"
        info = world.parents[key]
        derived = derive_motion(world, led, key, fp)
        if derived != info.motion:
            raise AssertionError(f"motion rule disagrees for {key}: {derived} vs {info.motion}")
        top = led.spine.companies.get(int(key)) if key.isdigit() else None
        parents_out[key] = {
            "name": info.name,
            "motion": info.motion,
            "channel": channel[key],
            "reseller": led.res_first[key][1] if key in led.res_first else None,
            "segment": normalize_segment(top.segment_raw) if top else "Unknown",
            "country": info.country,
            "first_paid_month": clock.label(fp),
            "hero": info.hero,
            "stripe_customers": sorted(
                c.id for c in world.customers if led.cust_parent[c.id] == key
            ),
            "months": months,
        }

    def group(attr):
        out = {}
        for value in sorted({p[attr] for p in parents_out.values() if p[attr]}):
            keys = {k for k, p in parents_out.items() if p[attr] == value}
            out[value] = {
                clock.label(m): summarize(led.retention("governed", m, lambda k, ks=keys: k in ks))
                for m in range(12, N)
            }
        return out

    series = {}
    bridge = {}
    for m in range(12, N):
        gov = summarize(led.retention("governed", m))
        rep = summarize(led.retention("reseller", m))
        naive = summarize(led.retention("naive", m))
        all_parents = sorted(
            ((sum(led.arr(view, k, m, rates[m]), ZERO), k) for k in view["keys"]), reverse=True
        )
        total = sum((a for a, _ in all_parents), ZERO)
        top5 = sum((a for a, _ in all_parents[:5]), ZERO)
        unmapped = sum((a for a, k in all_parents if k.startswith("UNMAPPED-")), ZERO)
        reseller_total = ZERO
        for k in led.res_committed.keys() | led.res_usage.keys():
            c_only = {cur: vals[m] for cur, vals in led.res_committed.get(k, {}).items()}
            u_only = {
                cur: 4 * sum(vals[max(0, m - 2) : m + 1])
                for cur, vals in led.res_usage.get(k, {}).items()
            }
            reseller_total += to_usd(c_only, rates[m], 10_000) + to_usd(u_only, rates[m], 100)
        naive_view = led.view("naive")
        arr_naive = sum((led.arr(naive_view, k, m, rates[m])[0] for k in naive_view["keys"]), ZERO)
        committed_rep = sum((led.arr(view, k, m, rates[m])[0] for k in view["keys"]), ZERO)
        series[clock.label(m)] = {
            **gov,
            "nrr_reported_currency": rep["nrr"],
            "grr_reported_currency": rep["grr"],
            "nrr_naive": naive["nrr"],
            "naive_base_arr": naive["base_arr"],
            "naive_current_arr": naive["current_arr"],
            "arr": str(total_arr(led, m, constant=True)),
            "arr_reported_currency": str(total),
            "arr_committed_reported_currency": str(committed_rep),
            "arr_usage_reported_currency": str(total - committed_rep),
            "arr_naive": str(arr_naive),
            "parent_accounts": sum(1 for a, _ in all_parents if a > 0),
            "top5_concentration": _ratio(top5, total),
            "unmapped_reseller_arr": str(unmapped),
            "reseller_arr": str(reseller_total),
            "unmapped_reseller_share": _ratio(unmapped, reseller_total),
        }
        steps = []
        prev = None
        for v in VIEWS:
            s = summarize(led.retention(v[0], m))
            row = {
                "view": v[0],
                "nrr": s["nrr"],
                "base_arr": s["base_arr"],
                "current_arr": s["current_arr"],
                "eligible": s["eligible_parents"],
            }
            if prev is not None:
                row["step"] = STEP_LABELS[v[0]]
                row["delta_pts"] = round((s["nrr"] - prev["nrr"]) * 100, 4)
            steps.append(row)
            prev = s
        bridge[clock.label(m)] = steps

    accounts = {}
    for m in (N - 2, N - 1):
        rows = led.retention("governed", m)
        base_total = sum((r[1] + r[2] for r in rows), ZERO)
        acc = []
        for key, bc, bu, cc, cu in rows:
            base, cur = bc + bu, cc + cu
            ratio = cur / base
            cls = (
                "churned"
                if cur == 0
                else "expanding"
                if ratio > Decimal("1.10")
                else "contracting"
                if ratio < Decimal("0.90")
                else "stable"
            )
            acc.append(
                {
                    "parent_account_id": key,
                    "name": parents_out[key]["name"],
                    "base_arr": str(base),
                    "current_arr": str(cur),
                    "capped_arr": str(min(base, cur)),
                    "ratio": round(float(ratio), 6),
                    "class": cls,
                    "delta_arr": str(cur - base),
                    "contribution_pts": round(float((cur - base) / base_total * 100), 4),
                }
            )
        acc.sort(key=lambda a: (-Decimal(a["delta_arr"]), a["parent_account_id"]))
        young = []
        for key in parents_out:
            fp = first_paid[key]
            if fp <= m - 12 or fp > m:
                continue
            r0 = rates[fp]
            start = sum(led.arr(view, key, fp, r0), ZERO)
            now = sum(led.arr(view, key, m, r0), ZERO)
            young.append(
                {
                    "parent_account_id": key,
                    "first_paid_month": clock.label(fp),
                    "first_paid_arr": str(start),
                    "current_arr_at_first_paid_rates": str(now),
                    "since_first_paid": round(float(now / start), 6) if start else None,
                }
            )
        young.sort(key=lambda a: a["parent_account_id"])
        classes = defaultdict(int)
        for a in acc:
            classes[a["class"]] += 1
        accounts[clock.label(m)] = {
            "eligible": acc,
            "classes": dict(sorted(classes.items())),
            "under_12_months": young,
        }

    recipe_months = (N - 2, N - 1)
    keys_of = {}
    for k, p in parents_out.items():
        keys_of.setdefault(("cohort", _quarter(p["first_paid_month"])), set()).add(k)
        keys_of.setdefault(("motion", p["motion"]), set()).add(k)

    def within(keys):
        return lambda k, ks=frozenset(keys): k in ks

    by_cohort = {
        value: {
            clock.label(m): summarize(led.retention("governed", m, within(keys)))
            for m in recipe_months
        }
        for (kind, value), keys in sorted(keys_of.items())
        if kind == "cohort"
    }

    # The sensitivity recipe: each scenario changes exactly one governed policy.
    scenarios = {
        "usage_current_x12": Ledger(world, usage_mode="current_x12"),
        "dunning_0d": Ledger(world, dunning_window=0),
        "dunning_60d": Ledger(world, dunning_window=60 * 86_400),
        "dp_free_months_at_list_price": Ledger(world, dp_list_price=True),
    }
    dp_ledger = scenarios.pop("dp_free_months_at_list_price")
    sensitivity = {}
    for m in recipe_months:
        row = {name: summarize(sl.retention("governed", m)) for name, sl in scenarios.items()}
        row["reported_currency"] = summarize(led.retention("governed", m, constant=False))
        sensitivity[clock.label(m)] = row
    # Free months end within 6 months of a design partner's start (Jun-Dec 2024), so pricing them
    # moves NRR only while those months are in the base: the motions recipe reads the series.
    dp_keys = keys_of[("motion", "design_partner")]
    dp_list_price = {
        clock.label(m): {
            "all": summarize(dp_ledger.retention("governed", m)),
            "design_partner": summarize(dp_ledger.retention("governed", m, within(dp_keys))),
        }
        for m in range(12, N)
    }

    resellers = _reseller_truth(world, led, parents_out, first_paid, recipe_months)

    naive_customers = {}
    nv = led.view("naive")
    for key in nv["keys"]:
        months = {}
        for i in range(N):
            c, _ = led.arr(nv, key, i, rates[i])
            if c:
                months[clock.label(i)] = str(c)
        if months:
            naive_customers[key] = months

    revenue_monthly, revenue_totals = _revenue_truth(world, led)

    return {
        "parents": dict(sorted(parents_out.items())),
        "reseller_workspace_map": _reseller_workspace_truth(world, led),
        "revenue_monthly": revenue_monthly,
        "revenue_monthly_total": revenue_totals,
        "series": series,
        "by_motion": group("motion"),
        "by_reseller": group("reseller"),
        "bridge": bridge,
        "accounts": accounts,
        "by_cohort": by_cohort,
        "sensitivity": sensitivity,
        "dp_free_months_at_list_price": dp_list_price,
        "resellers": resellers,
        "naive_customers": dict(sorted(naive_customers.items())),
        "fx_month_end": {
            clock.label(i): {c: str(r) for c, r in rates[i].items() if c != "usd"} for i in range(N)
        },
    }


def _cents(c: int) -> str:
    return str((Decimal(c) / 100).quantize(Decimal("0.01")))


TIER_RANK = {"sietch": 1, "landsraad": 2, "imperium": 3}


def _parent_tiers(world: World, led: Ledger):
    """The parent's plan tier at month i: the tier of the latest platform item (by creation, then
    item id) live at the month-end on a live subscription of any of its Stripe customers, as
    int_usage_rated_monthly picks the tier it rates; failing that, the highest tier on the
    parent's reseller statement lines of the month; else None."""
    from .policy import _active

    prices = {p.id: p for p in world.prices}
    platform = defaultdict(list)
    for sub in world.subscriptions:
        parent = led.cust_parent.get(sub.customer_id)
        if parent is None:
            continue
        for it in sub.items:
            pr = prices[it.price_id]
            if pr.component == "platform":
                platform[parent].append((sub, it, pr.tier))
    reseller = defaultdict(lambda: defaultdict(set))
    for ln in latest_reseller_lines(world.reseller_lines):
        parent = led.spine.parent_of_reseller_name(ln.reseller, ln.raw_name)
        reseller[parent][ln.period].add(ln.tier)

    def tier_of(parent: str, i: int) -> str | None:
        t = ME[i]
        live = [
            (it.created, it.id, tier)
            for sub, it, tier in platform.get(parent, ())
            if _active(sub.created, sub.ended, t) and _active(it.created, it.ended, t)
        ]
        if live:
            return max(live)[2]
        tiers = reseller.get(parent, {}).get(i)
        return max(tiers, key=TIER_RANK.__getitem__) if tiers else None

    return tier_of


def _revenue_truth(world: World, led: Ledger):
    """Monthly billed revenue per parent account and month (the export to ai-cost-to-serve):
    committed MRR (governed committed ARR / 12) + usage billed for the month, at the month's
    average FX rate. Same parents, sources and rules as the governed ARR view. Only months with a
    non-zero amount are listed; the totals list every month."""
    view = led.view("governed")
    avg = month_average_rates_micro(world)
    tier_of = _parent_tiers(world, led)
    per_parent: dict[str, dict] = {}
    totals = {clock.label(i): 0 for i in range(N)}
    for key in view["keys"]:
        months = {}
        for i in range(N):
            com = {cur: vals[i] for cur, vals in view["committed"].get(key, {}).items() if vals[i]}
            use = {cur: vals[i] for cur, vals in view["usage"].get(key, {}).items() if vals[i]}
            c, u = revenue_cents(com, use, avg[i])
            if c or u:
                months[clock.label(i)] = {
                    "committed": _cents(c),
                    "usage": _cents(u),
                    "total": _cents(c + u),
                    "tier": tier_of(key, i),
                }
                totals[clock.label(i)] += c + u
        if months:
            per_parent[key] = months
    return dict(sorted(per_parent.items())), {k: _cents(v) for k, v in totals.items()}


# ---------------------------------------------------------------- recipe helpers ----------

# Statements that report gross and margin (Fremen: gross + `Provision %`; Guild: gross + margin).
# Spacing Partners delivers net-only statements, so its margin is not observable.
NET_ONLY_RESELLERS = frozenset({"spacing"})


def _quarter(label: str) -> str:
    """'2024-12' -> '2024-Q4', the format of dim_parent_account.first_paid_quarter."""
    year, month = label.split("-")
    return f"{year}-Q{(int(month) - 1) // 3 + 1}"


def _units(minor: int | None) -> str | None:
    return None if minor is None else str((Decimal(minor) / 100).quantize(Decimal("0.01")))


def _reseller_truth(world: World, led: Ledger, parents_out: dict, first_paid: dict, months):
    """Per reseller: statement margin (trailing 12 periods), unmapped share, and channel moves.

    * margin: latest statement version, periods M-11..M, local currency; margin = gross - net
      over lines that report gross (None for net-only statements);
    * unmapped share: ARR of the reseller's UNMAPPED placeholder / reseller-statement ARR of the
      parents whose reseller (earliest statement line) is that reseller, reported currency;
    * channel moves: parents whose channel at their first paid month (reseller when reseller
      committed revenue exists then, else direct) differs from their channel now.
    """
    from . import config as C

    view = led.view("governed")
    rates = led.rates
    latest = latest_reseller_lines(world.reseller_lines)

    def reseller_arr(key: str, m: int) -> Decimal:
        com = {cur: vals[m] for cur, vals in led.res_committed.get(key, {}).items()}
        use = {
            cur: 4 * sum(vals[max(0, m - 2) : m + 1])
            for cur, vals in led.res_usage.get(key, {}).items()
        }
        return to_usd(com, rates[m], 10_000) + to_usd(use, rates[m], 100)

    by_reseller = {}
    for r in sorted(C.RESELLERS):
        attributed = sorted(k for k, p in parents_out.items() if p["reseller"] == r)
        placeholder = C.RESELLERS[r]["placeholder"]
        per_month = {}
        for m in months:
            lines = [ln for ln in latest if ln.reseller == r and m - 11 <= ln.period <= m]
            net = sum(ln.net for ln in lines)
            gross = None if r in NET_ONLY_RESELLERS else sum(ln.gross for ln in lines)
            margin = None if gross is None else gross - net
            total = sum((reseller_arr(k, m) for k in attributed), ZERO)
            unmapped = (
                sum(led.arr(view, placeholder, m, rates[m]), ZERO)
                if placeholder in parents_out
                else ZERO
            )
            per_month[clock.label(m)] = {
                "statement_lines_t12m": len(lines),
                "net_t12m": _units(net),
                "gross_t12m": _units(gross),
                "margin_t12m": _units(margin),
                "margin_rate": _ratio(Decimal(margin), Decimal(gross)) if gross else None,
                "reseller_arr": str(total),
                "unmapped_arr": str(unmapped),
                "unmapped_share": _ratio(unmapped, total),
            }
        by_reseller[r] = {"currency": C.RESELLERS[r]["currency"], "months": per_month}

    moves = []
    for key, p in sorted(parents_out.items()):
        fp = first_paid[key]
        started = (
            "reseller"
            if any(vals[fp] for vals in led.res_committed.get(key, {}).values())
            else "direct"
        )
        if started != p["channel"]:
            moves.append(
                {
                    "parent_account_id": key,
                    "name": p["name"],
                    "from_channel": started,
                    "to_channel": p["channel"],
                    "reseller": p["reseller"],
                }
            )
    moved = frozenset(m["parent_account_id"] for m in moves)
    return {
        "by_reseller": by_reseller,
        "channel_moves": moves,
        "channel_moves_retention": {
            clock.label(m): summarize(led.retention("governed", m, lambda k: k in moved))
            for m in months
        },
    }
