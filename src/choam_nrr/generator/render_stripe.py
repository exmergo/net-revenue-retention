"""Stripe API dump: one JSONL file per object, epoch seconds, amounts in minor units."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from . import clock
from .io import write_jsonl
from .model import World
from .policy import rate_usage_detail
from .simulate import make_id, rng_for

EXPORT = clock.month_start(clock.N_MONTHS)  # 2026-11-01T00:00:00Z
DAY = 86_400


def _add_months(ts: int, n: int) -> int:
    m = clock.month_of(ts) + n
    d = clock.to_date(ts)
    return clock.day_instant(m, min(d.day, 28), ts % DAY) if m < clock.N_MONTHS + 24 else EXPORT * 2


def _status(sub) -> str:
    if sub.ended is not None and sub.ended <= EXPORT:
        return "canceled"
    if sub.trial_end is not None and sub.trial_end > EXPORT:
        return "trialing"
    return "active"


def render(world: World, root: Path, seed: int) -> dict[str, int]:
    rng = rng_for(seed, "render-stripe")
    out = root / "raw" / "stripe"
    prices = {p.id: p for p in world.prices}
    coupons = {c.id: c for c in world.coupons}
    counts = {}

    counts["stripe_customers"] = write_jsonl(
        out / "customers.jsonl",
        [
            {
                "id": c.id,
                "object": "customer",
                "created": c.created,
                "email": c.email,
                "name": c.name,
                "currency": c.currency,
                "livemode": True,
                "delinquent": False,
                "metadata": c.metadata,
                "description": None if rng.random() < 0.8 else rng.choice(["self-serve", "sales"]),
            }
            for c in sorted(world.customers, key=lambda c: (c.created, c.id))
        ],
    )

    def nickname(p):
        if p.component == "overage":
            return f"{p.tier.title()} agent compute overage (per 1k credits)"
        what = "platform" if p.component == "platform" else "seat"
        return f"{p.tier.title()} {what} ({'annual' if p.interval == 'year' else 'monthly'})"

    counts["stripe_prices"] = write_jsonl(
        out / "prices.jsonl",
        [
            {
                "id": p.id,
                "object": "price",
                "active": True,
                "created": p.created,
                "currency": p.currency,
                "unit_amount": p.unit_amount,
                "nickname": nickname(p),
                "product": make_id("prod", f"{p.tier}:{p.component}"),
                "recurring": None
                if p.interval is None
                else {"interval": p.interval, "usage_type": "licensed"},
                "type": "one_time" if p.interval is None else "recurring",
            }
            for p in sorted(world.prices, key=lambda p: p.id)
        ],
    )
    counts["stripe_coupons"] = write_jsonl(
        out / "coupons.jsonl",
        [
            {
                "id": c.id,
                "object": "coupon",
                "name": c.name,
                "percent_off": c.percent_off,
                "duration": c.duration,
                "duration_in_months": c.duration_in_months,
                "created": c.created,
                "valid": True,
            }
            for c in world.coupons
        ],
    )

    sub_rows, item_rows = [], []
    for s in sorted(world.subscriptions, key=lambda s: (s.created, s.id)):
        discount = None
        if s.coupon_id:
            c = coupons[s.coupon_id]
            discount = {
                "coupon": {
                    "id": c.id,
                    "percent_off": c.percent_off,
                    "duration": c.duration,
                    "duration_in_months": c.duration_in_months,
                },
                "start": s.discount_start,
                "end": s.discount_end,
            }
        sub_rows.append(
            {
                "id": s.id,
                "object": "subscription",
                "customer": s.customer_id,
                "created": s.created,
                "start_date": s.created,
                "status": _status(s),
                "canceled_at": None
                if s.ended is None
                else s.ended - (0 if s.cancel_reason != "cancellation_requested" else DAY * 3),
                "ended_at": s.ended,
                "currency": s.currency,
                "cancellation_details": None
                if s.ended is None
                else {
                    "reason": {"payment_failed": "payment_failed", "trial_expired": None}.get(
                        s.cancel_reason, "cancellation_requested"
                    ),
                    "comment": {
                        "moved_to_reseller": "Moving to Fremen Distribution",
                        "consolidated": "Consolidated into enterprise agreement",
                    }.get(s.cancel_reason),
                },
                "trial_start": s.trial_start,
                "trial_end": s.trial_end,
                "discount": discount,
                "collection_method": "charge_automatically",
                "billing_cycle_anchor": s.created,
            }
        )
        for it in s.items:
            item_rows.append(
                {
                    "id": it.id,
                    "object": "subscription_item",
                    "subscription": s.id,
                    "price": it.price_id,
                    "quantity": it.quantity,
                    "created": it.created,
                    "ended_at": it.ended,
                }
            )
    counts["stripe_subscriptions"] = write_jsonl(out / "subscriptions.jsonl", sub_rows)
    counts["stripe_subscription_items"] = write_jsonl(out / "subscription_items.jsonl", item_rows)

    invoices, lines, notes = [], [], []
    seq = defaultdict(int)

    def new_invoice(
        cust_id, created, currency, sub_id, reason, status, method, key, period_start, period_end
    ):
        seq[cust_id] += 1
        inv = {
            "id": make_id("in", key),
            "object": "invoice",
            "customer": cust_id,
            "subscription": sub_id,
            "created": created,
            "currency": currency,
            "status": status,
            "billing_reason": reason,
            "collection_method": method,
            "number": f"{cust_id[4:12].upper()}-{seq[cust_id]:04d}",
            "period_start": period_start,
            "period_end": period_end,
        }
        invoices.append(inv)
        return inv

    def close(inv, inv_lines):
        subtotal = sum(ln["amount"] for ln in inv_lines)
        disc = sum(d["amount"] for ln in inv_lines for d in ln["discount_amounts"])
        inv["subtotal"] = subtotal
        inv["total"] = subtotal - disc
        inv["amount_due"] = inv["total"]
        inv["amount_paid"] = inv["total"] if inv["status"] == "paid" else 0
        lines.extend(inv_lines)

    pct_of = {c.id: c.percent_off for c in world.coupons}
    for s in sorted(world.subscriptions, key=lambda s: (s.created, s.id)):
        step = 12 if s.interval == "year" else 1
        t, k = s.created, 0
        last_t = s.created
        while t < EXPORT and (s.ended is None or t < s.ended):
            nxt = _add_months(s.created, step * (k + 1))
            trialing = s.trial_end is not None and s.trial_end > t
            pct = 0
            if (
                s.coupon_id
                and s.discount_start <= t
                and (s.discount_end is None or s.discount_end > t)
            ):
                pct = pct_of[s.coupon_id]
            status = "paid"
            if s.cancel_reason == "payment_failed" and s.ended is not None and nxt >= s.ended:
                status = "uncollectible"
            elif t > EXPORT - 5 * DAY:
                status = "open"
            inv = new_invoice(
                s.customer_id,
                t,
                s.currency,
                s.id,
                "subscription_create" if k == 0 else "subscription_cycle",
                status,
                "charge_automatically",
                f"{s.id}:{k}",
                t,
                nxt,
            )
            inv_lines = []
            for n, it in enumerate(s.items):
                if k > 0 and last_t < it.created < t:
                    # Proration for a mid-period change: charge the new item for the rest of the period.
                    pr = prices[it.price_id]
                    frac = (t - it.created) / (t - last_t)
                    amt = round(pr.unit_amount * it.quantity * frac)
                    inv_lines.append(
                        _line(inv, it, s, pr, amt, True, it.created, t, 0, pct_of, n, "p+")
                    )
                if k > 0 and it.ended is not None and last_t < it.ended < t and it.ended != s.ended:
                    pr = prices[it.price_id]
                    frac = (t - it.ended) / (t - last_t)
                    amt = -round(pr.unit_amount * it.quantity * frac)
                    inv_lines.append(
                        _line(inv, it, s, pr, amt, True, it.ended, t, 0, pct_of, n, "p-")
                    )
                if it.created <= t and (it.ended is None or it.ended > t):
                    pr = prices[it.price_id]
                    amt = 0 if trialing else pr.unit_amount * it.quantity
                    inv_lines.append(_line(inv, it, s, pr, amt, False, t, nxt, pct, pct_of, n, "c"))
            close(inv, inv_lines)
            if (
                s.ended is not None
                and s.interval == "year"
                and s.cancel_reason == "cancellation_requested"
                and nxt > s.ended
                and inv["total"] > 0
                and rng.random() < 0.6
            ):
                refund = round(inv["total"] * (nxt - s.ended) / (nxt - t))
                notes.append(
                    {
                        "id": make_id("cn", inv["id"]),
                        "object": "credit_note",
                        "invoice": inv["id"],
                        "customer": s.customer_id,
                        "amount": refund,
                        "currency": s.currency,
                        "created": s.ended + 3600,
                        "reason": "order_change",
                        "status": "issued",
                    }
                )
            last_t = t
            k += 1
            t = nxt

    # Usage overage, billed in arrears on the 1st of the following month.
    cust_currency = {c.id: c.currency for c in world.customers}
    overage_price = {(p.tier, p.currency): p for p in world.prices if p.component == "overage"}
    for (cust, month), (amount, tier, over) in sorted(rate_usage_detail(world).items()):
        created = clock.month_start(month + 1) + 3 * 3600
        if created >= EXPORT:
            continue
        cur = cust_currency[cust]
        pr = overage_price[(tier, cur)]
        key = f"overage:{cust}:{month}"
        inv = new_invoice(
            cust,
            created,
            cur,
            None,
            "manual",
            "paid",
            "charge_automatically",
            key,
            clock.month_start(month),
            clock.month_start(month + 1),
        )
        close(
            inv,
            [
                {
                    "id": make_id("il", key),
                    "object": "line_item",
                    "invoice": inv["id"],
                    "type": "invoiceitem",
                    "subscription": None,
                    "subscription_item": None,
                    "price": pr.id,
                    "quantity": over,
                    "amount": amount,
                    "currency": cur,
                    "description": f"Agent compute credits above plan allowance ({clock.label(month)})",
                    "period": {
                        "start": clock.month_start(month),
                        "end": clock.month_start(month + 1),
                    },
                    "proration": False,
                    "discount_amounts": [],
                }
            ],
        )
        if rng.random() < 0.04:
            notes.append(
                {
                    "id": make_id("cn", key),
                    "object": "credit_note",
                    "invoice": inv["id"],
                    "customer": cust,
                    "amount": amount // rng.choice([2, 4, 10]),
                    "currency": cur,
                    "created": created + 9 * DAY,
                    "reason": "product_unsatisfactory",
                    "status": "issued",
                }
            )

    # Sales-led manual invoices (outside subscriptions).
    for ml in sorted(world.manual_lines, key=lambda m: (m.created, m.invoice_id)):
        if ml.created >= EXPORT:
            continue
        seq[ml.customer_id] += 1
        inv = {
            "id": ml.invoice_id,
            "object": "invoice",
            "customer": ml.customer_id,
            "subscription": None,
            "created": ml.created,
            "currency": ml.currency,
            "status": ml.status,
            "billing_reason": "manual",
            "collection_method": "send_invoice",
            "number": f"{ml.customer_id[4:12].upper()}-{seq[ml.customer_id]:04d}",
            "period_start": ml.period_start,
            "period_end": ml.period_end,
            "metadata": {"order_form": ml.description.split()[-1]} if ml.deal_id else {},
        }
        invoices.append(inv)
        close(
            inv,
            [
                {
                    "id": ml.line_id,
                    "object": "line_item",
                    "invoice": ml.invoice_id,
                    "type": "invoiceitem",
                    "subscription": None,
                    "subscription_item": None,
                    "price": None,
                    "quantity": 1,
                    "amount": ml.amount,
                    "currency": ml.currency,
                    "description": ml.description,
                    "period": {"start": ml.period_start, "end": ml.period_end},
                    "proration": False,
                    "discount_amounts": [{"amount": ml.discount, "discount": "negotiated"}]
                    if ml.discount
                    else [],
                }
            ],
        )

    invoices.sort(key=lambda i: (i["created"], i["id"]))
    lines.sort(key=lambda ln: (ln["invoice"], ln["id"]))
    notes.sort(key=lambda n: (n["created"], n["id"]))
    for inv in invoices:
        inv.setdefault("metadata", {})
    counts["stripe_invoices"] = write_jsonl(out / "invoices.jsonl", invoices)
    counts["stripe_invoice_lines"] = write_jsonl(out / "invoice_lines.jsonl", lines)
    counts["stripe_credit_notes"] = write_jsonl(out / "credit_notes.jsonl", notes)
    return counts


def _line(inv, it, s, pr, amount, proration, start, end, pct, pct_of, n, tag):
    disc = amount * pct // 100 if pct and amount > 0 else 0
    return {
        "id": make_id("il", f"{inv['id']}:{n}:{tag}"),
        "object": "line_item",
        "invoice": inv["id"],
        "type": "subscription",
        "subscription": s.id,
        "subscription_item": it.id,
        "price": pr.id,
        "quantity": it.quantity,
        "amount": amount,
        "currency": s.currency,
        "description": None,
        "period": {"start": start, "end": end},
        "proration": proration,
        "discount_amounts": [{"amount": disc, "discount": s.coupon_id}] if disc else [],
    }
