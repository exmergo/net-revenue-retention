"""``choam-nrr generate --drift 2026-11``: November 2026 lands, with four planted drifts.

The October world (``generate``) is the accepted baseline. This overlay appends what the
November exports bring, projected from October's files so that ordinary month-on-month growth
stays inside load chatter: each reseller's November statement and November's usage metering.
Stripe's export carries the subscription state and the catalogue (committed ARR is read from
subscription state, not invoices); November's invoices are not projected, so that no finding
comes from anything but the four planted changes, one per drift class Phase 5 (#6) tells:

1. **Schema**: Fremen Distribution's November statement renames ``Endkunde`` to ``Kunde`` and
   switches from German amounts (``1.234,50``) to English ones (``1,234.50``).
2. **Semantic and coverage**: Stripe introduces an "Agent seat" price in each currency, sold to
   a dozen live subscriptions from November, which ``seeds/plan_catalog.csv`` does not list.
3. **Spine**: HubSpot re-parents two companies first paid after October 2025 under two
   accounts already in the NRR base, which restates history (the acquired ARR becomes
   "expansion" in every month the base parent is eligible).
4. **Volume on a closed month**: the metering vendor re-delivers September 2026 in full,
   including the low-volume days its pipeline dropped, ingested in November.

``truth.json`` is not touched: it is the October truth. The overlay writes what it planted to
``tests/fixtures/drift-2026-11.json`` so tests and the drift story can hold Dex's findings to
it. Nothing here changes the governed calendar (``calendar_end`` stays October 2026).
"""

from __future__ import annotations

import calendar
import csv
import io
import json
from datetime import UTC, date, datetime
from pathlib import Path

from . import config as C
from .io import write_csv, write_jsonl, write_text
from .simulate import make_id, rng_for

DRIFT_MONTHS = ("2026-11",)
PREVIOUS = "2026-10"
BACKFILLED = "2026-09"

AGENT_SEAT_PRICE = {"usd": 1900, "eur": 1700, "gbp": 1500}  # monthly, minor units
AGENT_SEAT_PRODUCT = "prod_AgentSeat2026"
N_AGENT_SEAT_SUBSCRIPTIONS = 12
N_REPARENTED = 2
# Days the metering pipeline dropped in September: a workspace-day under this many billable
# credits was never flushed. The backfill re-sends them.
DROPPED_DAY_MAX_CREDITS = 400


# ------------------------------------------------------------------------------------------
# helpers
# ------------------------------------------------------------------------------------------


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _read_csv(path: Path, delimiter: str = ",") -> tuple[list[str], list[list[str]]]:
    rows = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8")), delimiter=delimiter))
    return rows[0], rows[1:]


def _epoch(d: datetime) -> int:
    return int(d.timestamp())


def _shift_month(ts: int, months: int = 1) -> int:
    """The same day-of-month and time ``months`` later (clamped to the month's last day)."""
    d = datetime.fromtimestamp(ts, tz=UTC)
    total = d.year * 12 + d.month - 1 + months
    y, m = divmod(total, 12)
    m += 1
    day = min(d.day, calendar.monthrange(y, m)[1])
    return _epoch(d.replace(year=y, month=m, day=day))


def _month_bounds(label: str) -> tuple[int, int]:
    y, m = (int(p) for p in label.split("-"))
    start = datetime(y, m, 1, tzinfo=UTC)
    end = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=UTC)
    return _epoch(start), _epoch(end)


def _en_amount(text: str) -> str:
    """German ``1.234,50`` -> English ``1,234.50``."""
    whole, cents = text.split(",")
    return f"{int(whole.replace('.', '')):,}.{cents}"


# ------------------------------------------------------------------------------------------
# 1. resellers: November statements; Fremen's schema drifts
# ------------------------------------------------------------------------------------------


def _resellers(root: Path, month: str) -> dict:
    out = root / "raw" / "resellers"
    y, m = month.split("-")
    py, pm = PREVIOUS.split("-")
    planted = {}
    # Fremen: `Endkunde` -> `Kunde`, German -> English amounts.
    header, rows = _read_csv(out / "fremen" / f"{PREVIOUS}.csv", ";")
    rows = [r for r in rows if r[0] == f"{pm}/{py}"]
    i_amount = header.index("Betrag brutto (EUR)")
    new_header = ["Kunde" if h == "Endkunde" else h for h in header]
    new_rows = []
    for r in rows:
        r = list(r)
        r[0] = f"{m}/{y}"
        r[i_amount] = _en_amount(r[i_amount])
        new_rows.append(r)
    write_csv(out / "fremen" / f"{month}.csv", new_header, new_rows, delimiter=";")
    planted["fremen"] = {
        "file": f"raw/resellers/fremen/{month}.csv",
        "renamed": {"Endkunde": "Kunde"},
        "amount_format": {"before": "1.234,50", "after": "1,234.50"},
        "rows": len(new_rows),
        "rows_at_or_over_1000_eur": sum(
            1 for r in new_rows if len(r[i_amount].split(".")[0].replace(",", "")) >= 4
        ),
    }
    # Guild and Spacing: business as usual.
    label = datetime(int(y), int(m), 1).strftime("%b %Y")
    prev_label = datetime(int(py), int(pm), 1).strftime("%b %Y")
    header, rows = _read_csv(out / "guild" / f"{PREVIOUS}.csv")
    rows = [[label, *r[1:]] for r in rows if r[0] == prev_label]
    write_csv(out / "guild" / f"{month}.csv", header, rows)
    header, rows = _read_csv(out / "spacing" / f"{PREVIOUS}.csv")
    v = header.index("statement_version")
    rows = [[month, *r[1:v], "1", *r[v + 1 :]] for r in rows if r[0] == PREVIOUS]
    write_csv(out / "spacing" / f"{month}.csv", header, rows)
    return planted


# ------------------------------------------------------------------------------------------
# 2. Stripe: the Agent seat price nobody catalogued
# ------------------------------------------------------------------------------------------


def _stripe(root: Path, month: str, seed: int) -> dict:
    out = root / "raw" / "stripe"
    rng = rng_for(seed, f"drift-{month}-stripe")
    month_start, _ = _month_bounds(month)

    prices = _read_jsonl(out / "prices.jsonl")
    agent_prices = {}
    for cur in C.CURRENCIES:
        price = {
            "active": True,
            "created": month_start + 3600,
            "currency": cur,
            "id": make_id("price", f"agent-seat:{cur}", 24),
            "nickname": "Agent seat (monthly)",
            "object": "price",
            "product": AGENT_SEAT_PRODUCT,
            "recurring": {"interval": "month", "usage_type": "licensed"},
            "type": "recurring",
            "unit_amount": AGENT_SEAT_PRICE[cur],
        }
        agent_prices[cur] = price["id"]
        prices.append(price)
    write_jsonl(out / "prices.jsonl", prices)

    subs = _read_jsonl(out / "subscriptions.jsonl")
    live = sorted(
        (s for s in subs if s["status"] == "active" and s["ended_at"] is None),
        key=lambda s: s["id"],
    )
    chosen = sorted(rng.sample(live, N_AGENT_SEAT_SUBSCRIPTIONS), key=lambda s: s["id"])
    items = _read_jsonl(out / "subscription_items.jsonl")
    agent_items = {}
    for k, s in enumerate(chosen):
        item = {
            "created": month_start + 86400 * (2 + k),
            "ended_at": None,
            "id": make_id("si", f"agent-seat:{s['id']}"),
            "object": "subscription_item",
            "price": agent_prices[s["currency"]],
            "quantity": rng.randint(2, 10),
            "subscription": s["id"],
        }
        agent_items[s["id"]] = item
        items.append(item)
    write_jsonl(out / "subscription_items.jsonl", items)

    return {
        "agent_seat_prices": agent_prices,
        "agent_seat_items": sorted(i["id"] for i in agent_items.values()),
        "agent_seat_subscriptions": sorted(agent_items),
    }


# ------------------------------------------------------------------------------------------
# 3. HubSpot: two acquisitions re-parent companies
# ------------------------------------------------------------------------------------------


def _hubspot(root: Path, month: str) -> dict:
    path = root / "raw" / "hubspot" / "companies.csv"
    header, rows = _read_csv(path)
    rid, pid = header.index("Record ID"), header.index("Parent Company ID")
    truth = json.loads((root / "tests" / "fixtures" / "truth.json").read_text())
    parents = truth["parents"]
    base_month = f"{int(PREVIOUS[:4]) - 1}-{PREVIOUS[5:]}"
    overridden = set()
    seed_path = root / "seeds" / "account_overrides.csv"
    for o in csv.DictReader(io.StringIO(seed_path.read_text())):
        overridden |= {o["source_key"], o["hubspot_company_id"]}
    ids = {r[rid] for r in rows}
    with_children = {r[pid] for r in rows if r[pid]}

    def arr(p, label):
        return float(parents[p]["months"].get(label, {}).get("total") or 0)

    def simple(p):
        return p in ids and p not in with_children and p not in overridden

    # Acquired: direct new logos (first paid after the base month), still paying in October.
    acquired = sorted(
        (
            p
            for p, v in parents.items()
            if v["channel"] == "direct"
            and v["first_paid_month"] > base_month
            and arr(p, PREVIOUS) > 0
            and simple(p)
        ),
        key=lambda p: (-arr(p, PREVIOUS), p),
    )[:N_REPARENTED]
    # Acquirers: direct parents in the NRR base (paid at the base month), still paying.
    acquirers = sorted(
        (
            p
            for p, v in parents.items()
            if v["channel"] == "direct"
            and v["first_paid_month"] <= base_month
            and arr(p, base_month) > 0
            and arr(p, PREVIOUS) > 0
            and simple(p)
            and p not in acquired
        ),
        key=lambda p: (-arr(p, base_month), p),
    )[:N_REPARENTED]
    moves = dict(zip(acquired, acquirers))
    for r in rows:
        if r[rid] in moves:
            r[pid] = moves[r[rid]]
    write_csv(path, header, rows)
    return {
        "reparented": [
            {
                "hubspot_company_id": child,
                "new_parent_company_id": parent,
                "child_first_paid_month": parents[child]["first_paid_month"],
                "child_arr_oct_2026": parents[child]["months"][PREVIOUS]["total"],
            }
            for child, parent in moves.items()
        ]
    }


# ------------------------------------------------------------------------------------------
# 4. usage: November metering, and the September re-delivery
# ------------------------------------------------------------------------------------------


def _usage(root: Path, month: str, seed: int) -> dict:
    out = root / "raw" / "usage"
    header, oct_rows = _read_csv(out / f"{PREVIOUS}.csv")
    e, w, c, t, g = (
        header.index(k)
        for k in ("event_date", "workspace_id", "credits", "credit_type", "ingested_at")
    )

    def shift_row(r):
        d = date.fromisoformat(r[e])
        ny, nm = divmod(d.year * 12 + d.month, 12)
        if d.day > calendar.monthrange(ny, nm + 1)[1]:
            return None
        ing = datetime.strptime(r[g], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        r = list(r)
        r[e] = date(ny, nm + 1, d.day).isoformat()
        r[g] = datetime.fromtimestamp(_shift_month(_epoch(ing)), tz=UTC).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        return r

    november = [s for s in (shift_row(r) for r in oct_rows) if s is not None]

    # September as first delivered: its own file plus the late rows that landed in October's.
    _, sep_rows = _read_csv(out / f"{BACKFILLED}.csv")
    delivered = [r for r in sep_rows + oct_rows if r[e].startswith(BACKFILLED)]
    seen = {(r[w], r[e], r[t]) for r in delivered}
    billable_workspaces = sorted({r[w] for r in delivered if r[t] == "billable"})
    y, m = (int(p) for p in BACKFILLED.split("-"))
    days = [date(y, m, d).isoformat() for d in range(1, calendar.monthrange(y, m)[1] + 1)]
    # The re-delivery streams in over the afternoon of 18 November, one row per second.
    start = datetime(2026, 11, 18, 13, 0, tzinfo=UTC)

    def stamp(k: int) -> str:
        return datetime.fromtimestamp(_epoch(start) + k, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    redelivery = [list(r) for r in delivered]
    dropped = []
    for ws in billable_workspaces:
        for day in days:
            if (ws, day, "billable") in seen:
                continue
            rng = rng_for(seed, f"drift-backfill:{ws}:{day}")
            row = [""] * len(header)
            row[e], row[w], row[t] = day, ws, "billable"
            row[c] = str(rng.randint(40, DROPPED_DAY_MAX_CREDITS))
            dropped.append(row)
    backfill = sorted(redelivery + dropped, key=lambda r: (r[e], r[w], r[t]))
    for k, r in enumerate(backfill):
        r[g] = stamp(k)
    write_csv(out / f"{month}.csv", header, november + backfill)
    return {
        "november_rows": len(november),
        "september_redelivered_rows": len(redelivery),
        "september_dropped_days_backfilled": len(dropped),
        "september_backfilled_credits": sum(int(r[c]) for r in dropped),
        "backfill_ingested": [backfill[0][g], backfill[-1][g]],
    }


# ------------------------------------------------------------------------------------------


# ------------------------------------------------------------------------------------------
# the review that closes #13
# ------------------------------------------------------------------------------------------

# The decisions locked on #1 for #13 (implemented by #19) settle how each finding counts; what
# is left is finance's review of the November data, which these rows record. The rules live in
# the models; the reviewed facts live in the seeds, as every review before them.
DECIDED_AT = "2026-12-03"
ACQUIRED_AT = "2026-11-01"
REVIEWER = "finance"


def _append_csv(path: Path, rows: list[list]) -> None:
    header, existing = _read_csv(path)
    write_csv(path, header, existing + rows)


def apply_reviews(root: Path, month: str = "2026-11", acquired_at: str = ACQUIRED_AT) -> dict:
    """Append finance's review of ``month``'s findings to the seeds of a drifted tree at ``root``:
    each Agent-seat price catalogued as a seat (committed ARR), and each re-parent reviewed as an
    acquisition dated ``acquired_at``, its acquirer's group added to the reviewed parents.

    ``acquired_at`` exists for the what-if in ``tests/test_drift.py``: an acquisition dated more
    than 12 months before the headline month counts in the acquirer's NRR, as a restatement does.
    """
    root = Path(root)
    path = root / "tests" / "fixtures" / f"drift-{month}.json"
    if not path.exists():
        raise FileNotFoundError(f"{month} has not landed under {root}; run apply_drift first")
    manifest = json.loads(path.read_text())
    seeds = root / "seeds"
    if _read_csv(seeds / "reviewed_acquisitions.csv")[1]:
        raise FileExistsError(f"the review of {month} is already applied under {root}/seeds")

    agent = manifest["semantic"]["agent_seat_prices"]
    catalogue = [
        [agent[cur], "", "seat", "month", cur, AGENT_SEAT_PRICE[cur], "", ""]
        for cur in sorted(agent)
    ]
    _append_csv(seeds / "plan_catalog.csv", catalogue)

    moves = manifest["spine"]["reparented"]
    _append_csv(
        seeds / "reviewed_parent_companies.csv",
        [[m["new_parent_company_id"], 1, REVIEWER, DECIDED_AT] for m in moves],
    )
    _append_csv(
        seeds / "reviewed_acquisitions.csv",
        [
            [m["hubspot_company_id"], m["new_parent_company_id"], acquired_at, REVIEWER, DECIDED_AT]
            for m in moves
        ],
    )
    return {
        "catalogued_prices": [row[0] for row in catalogue],
        "acquisitions": [
            {
                "hubspot_company_id": m["hubspot_company_id"],
                "acquirer_company_id": m["new_parent_company_id"],
                "acquired_at": acquired_at,
            }
            for m in moves
        ],
    }


def apply_drift(root: Path, month: str = "2026-11", seed: int = C.SEED) -> dict:
    """Append ``month`` with its planted drift to a generated tree at ``root``."""
    if month not in DRIFT_MONTHS:
        raise ValueError(f"no drift is planted for {month}; known: {', '.join(DRIFT_MONTHS)}")
    root = Path(root)
    if not (root / "tests" / "fixtures" / "truth.json").exists():
        raise FileNotFoundError(f"no generated tree under {root}; run `choam-nrr generate` first")
    if (root / "raw" / "usage" / f"{month}.csv").exists():
        raise FileExistsError(f"{month} is already appended under {root}/raw")
    manifest = {
        "month": month,
        "seed": seed,
        "schema": _resellers(root, month),
        "semantic": _stripe(root, month, seed),
        "spine": _hubspot(root, month),
        "volume": _usage(root, month, seed),
    }
    write_text(
        root / "tests" / "fixtures" / f"drift-{month}.json",
        json.dumps(manifest, indent=1, sort_keys=True) + "\n",
    )
    return manifest
