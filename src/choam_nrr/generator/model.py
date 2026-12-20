"""The clean world the renderers project into messy raw files, and the metrics read."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Company:
    id: int
    name: str
    domain: str | None
    parent_id: int | None
    segment_raw: str
    country: str
    created: int
    owner_id: int
    dup_of: int | None = None  # a duplicate record of another company
    lifecycle: str = "customer"


@dataclass
class Price:
    id: str
    tier: str
    component: str  # platform | seat | overage
    currency: str
    interval: str | None  # month | year | None for overage
    unit_amount: int  # minor units (per 1,000 credits for overage)
    created: int


@dataclass
class Coupon:
    id: str
    name: str
    percent_off: int
    duration: str  # forever | repeating | once
    duration_in_months: int | None
    created: int


@dataclass
class Item:
    id: str
    price_id: str
    quantity: int
    created: int
    ended: int | None


@dataclass
class Subscription:
    id: str
    customer_id: str
    created: int
    ended: int | None
    cancel_reason: str | None
    interval: str
    currency: str
    items: list[Item] = field(default_factory=list)
    trial_start: int | None = None
    trial_end: int | None = None
    coupon_id: str | None = None
    discount_start: int | None = None
    discount_end: int | None = None


@dataclass
class Customer:
    id: str
    email: str
    name: str
    created: int
    currency: str
    company_id: int | None  # intended canonical HubSpot company (None for test accounts)
    parent_key: str | None  # intended parent account id (None for test accounts)
    metadata: dict
    is_test: bool = False
    workspaces: list[str] = field(default_factory=list)


@dataclass
class ManualLine:
    invoice_id: str
    line_id: str
    customer_id: str
    currency: str
    amount: int  # minor units, before discount
    discount: int  # minor units
    period_start: int
    period_end: int
    status: str  # paid | open | void
    created: int
    description: str
    deal_id: int | None = None


@dataclass
class ResellerLine:
    reseller: str
    period: int  # month index
    raw_name: str
    product: str  # platform | seats | credits
    quantity: int
    gross: int | None  # minor units
    margin: int | None
    net: int
    version: int
    file_month: int  # month index of the statement file carrying this row
    parent_key: str  # governed parent (placeholder for unmapped names)
    tier: str


@dataclass
class UsageMonth:
    workspace: str
    month: int
    billable: int
    promo: int
    active_days: list[int]  # days of month with usage


@dataclass
class Deal:
    id: int
    company_id: int
    name: str
    amount: str
    close_date: int
    stage: str
    pipeline: str
    is_design_partner: str
    pilot: str
    reseller: str
    contract_start: str
    contract_end: str
    owner_id: int


@dataclass
class ParentInfo:
    key: str  # parent_account_id (HubSpot id of the top company, or a placeholder)
    name: str
    motion: str
    reseller: str | None
    segment: str
    country: str
    hero: str | None = None


@dataclass
class World:
    companies: list[Company]
    prices: list[Price]
    coupons: list[Coupon]
    customers: list[Customer]
    subscriptions: list[Subscription]
    manual_lines: list[ManualLine]
    reseller_lines: list[ResellerLine]
    usage: list[UsageMonth]
    deals: list[Deal]
    owners: list[tuple[int, str, str, str]]
    parents: dict[str, ParentInfo]
    design_partner_rows: list[dict]
    overrides: list[dict]
    fx: dict[str, dict]  # currency -> {date_iso: rate}
    workspace_owner: dict[str, str | None]  # workspace -> intended Stripe customer (None: reseller)
    # (reseller, end customer as on its statements, workspace as the partner writes it)
    reseller_workspaces: list[tuple[str, str, str]] = field(default_factory=list)
