"""``choam-nrr question <recipe>``: the questions an investor asks about NRR, answered from Dex.

Each recipe returns a JSON envelope:

* ``period``      the month answered, its NRR base month (M-12) and any trend window;
* ``metrics``     the governed MetricFlow metrics it read (``dex explore semantic query``);
* ``coverage``    what the answer covers (months, parents, ties to the governed numbers);
* ``provenance``  source revision, code digest, build and check records, Dex version;
* ``sources``     every Dex call behind the answer; ad-hoc SQL (``dex explore query``, firewalled,
                  read-only) carries its statement and why MetricFlow cannot express it;
* ``result``      the numbers; ``tables`` the same numbers for the human table view.

Governed metrics come from the semantic layer wherever it can express the question. The ad-hoc
reads are listed in docs/requests/009-cli-recipes.md, and the scenario metrics a future semantic
layer could own in docs/requests/010-recipe-metrics.md. A recipe answers only after
``choam-nrr build`` and ``choam-nrr check`` passed on the current code (``status`` always runs).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from importlib import metadata
from pathlib import Path

from choam_nrr import dex, lifecycle
from choam_nrr import recipe_sql as q
from choam_nrr.load import warehouse_path

CENT = Decimal("0.01")
MONTH = "{{ TimeDimension('metric_time', 'month') }}"

RECIPES = {
    "headline": "NRR, GRR, committed NRR and naive NRR for the month, plus the 12-month trend",
    "bridge": "The naive -> governed NRR waterfall, each step with its $ and pt effect",
    "accounts": "Account leaderboard: top expanders and detractors by $ contribution, class counts",
    "account": "One parent account: ARR history, child customers, reseller names, sources",
    "motions": "NRR, GRR and logo retention by motion; design-partner free months at list price",
    "resellers": "NRR per reseller, statement margin, unmapped share, channel moves",
    "cohorts": "NRR by first-paid-quarter cohort",
    "sensitivity": "Usage T3Mx4 vs current x12, constant vs reported currency, dunning 0/30/60 days",
    "status": "Build, check and freshness: test results, Dex verification, Standing Violations",
}


class RecipeError(ValueError):
    """The question cannot be answered as asked (unknown recipe, month, account, or not ready)."""


# ---------------------------------------------------------------- values ------------------


def money(value) -> str | None:
    if value is None:
        return None
    return str(Decimal(str(value)).quantize(CENT))


def r6(value) -> float | None:
    return None if value is None else round(float(value), 6)


def ratio(num, den) -> float | None:
    num, den = Decimal(str(num or 0)), Decimal(str(den or 0))
    return None if den == 0 else round(float(num / den), 6)


def pts(new, old) -> float | None:
    return None if new is None or old is None else round((new - old) * 100, 4)


def col(name: str, kind: str = "text") -> dict:
    """A table column; ``kind`` drives the human formatting (text, int, usd, pct, pts, ratio)."""
    return {"name": name, "kind": kind}


# ---------------------------------------------------------------- session -----------------


@dataclass
class Session:
    """One recipe run: the warehouse, the calendar, and every Dex call made."""

    root: Path
    db: Path
    first_month: str
    last_month: str
    sources: list[dict] = field(default_factory=list)
    metrics: list[str] = field(default_factory=list)
    withhold_names: bool = False

    def name_of(self, parent_account_id: str, name: str) -> str:
        """A parent's name, or its id when names are withheld (evidence committed to the repo
        carries no value of a column Dex flags as PII, and parent names match Stripe customer
        names)."""
        return f"[withheld] {parent_account_id}" if self.withhold_names else name

    # -- calendar ---------------------------------------------------------------------------
    def index(self, label: str) -> int:
        y0, m0 = map(int, self.first_month.split("-"))
        y, m = map(int, label.split("-"))
        return (y - y0) * 12 + (m - m0)

    def label(self, index: int) -> str:
        y0, m0 = map(int, self.first_month.split("-"))
        y, m = divmod(m0 - 1 + index, 12)
        return f"{y0 + y}-{m + 1:02d}"

    def nrr_month(self, label: str | None) -> str:
        """The month to answer: the latest complete month by default; NRR needs an M-12."""
        label = label or self.last_month
        try:
            idx = self.index(label)
        except ValueError:
            raise RecipeError(f"--month must be YYYY-MM, got {label!r}") from None
        if not 12 <= idx <= self.index(self.last_month):
            raise RecipeError(
                f"--month must be between {self.label(12)} and {self.last_month} "
                "(NRR needs twelve months of history)"
            )
        return label

    def trend(self, label: str, months: int = 12) -> list[str]:
        end = self.index(label)
        return [self.label(i) for i in range(max(12, end - months + 1), end + 1)]

    # -- Dex calls --------------------------------------------------------------------------
    def semantic(
        self,
        metrics: list[str],
        *,
        months: tuple[str, str],
        group_by: tuple[str, ...] = (),
        where: tuple[str, ...] = (),
    ) -> list[dict]:
        """Governed metrics through ``dex explore semantic query``, grouped by month."""
        clauses = [f"{MONTH} >= '{months[0]}-01'", f"{MONTH} <= '{months[1]}-01'", *where]
        args = [
            "explore",
            "semantic",
            "query",
            ",".join(metrics),
            "--group-by",
            ",".join(("metric_time__month", *group_by)),
            "--where",
            " AND ".join(clauses),
        ]
        out = dex.rows(dex.run(self.root, *args, warehouse=self.db))
        for row in out:
            row["month"] = str(row.pop("metric_time__month"))[:7]
        self.sources.append(
            {
                "via": "dex explore semantic query",
                "metrics": metrics,
                "group_by": ["metric_time__month", *group_by],
                "where": " AND ".join(clauses),
                "rows": len(out),
            }
        )
        self.metrics.extend(m for m in metrics if m not in self.metrics)
        return out

    def sql(self, name: str, statement: str, why: str) -> list[dict]:
        """Ad-hoc SQL through ``dex explore query``, recorded with its reason."""
        statement = statement.strip()
        out = dex.rows(dex.run(self.root, "explore", "query", statement, warehouse=self.db))
        self.sources.append(
            {
                "via": "dex explore query",
                "name": name,
                "why": why,
                "sql": statement,
                "rows": len(out),
            }
        )
        return out

    def scenarios(self, variants: list[str], months: list[str]) -> dict:
        """Scenario NRR per variant x month x scope ('all' and each motion), as Decimal sums."""
        rows = self.sql(
            "scenarios",
            q.scenarios(variants, [self.index(m) for m in months]),
            "A scenario re-runs the ARR policy with one rule changed; the governed models "
            "implement the locked policy only (docs/requests/010-recipe-metrics.md). The "
            "`governed` variant re-derives the governed NRR and is checked against `nrr`.",
        )
        out: dict = {}
        for row in rows:
            for scope in ("all", row["motion"]):
                acc = out.setdefault((row["variant"], row["month"], scope), _zero())
                acc["eligible_parents"] += row["eligible_parents"]
                acc["retained_parents"] += row["retained_parents"]
                for key in ("base_arr", "current_arr", "capped_arr"):
                    acc[key] += Decimal(str(row[key]))
        return {key: _retention(acc) for key, acc in out.items()}


def _zero() -> dict:
    return {
        "eligible_parents": 0,
        "retained_parents": 0,
        "base_arr": Decimal(0),
        "current_arr": Decimal(0),
        "capped_arr": Decimal(0),
    }


def _retention(acc: dict) -> dict:
    return {
        "nrr": ratio(acc["current_arr"], acc["base_arr"]),
        "grr": ratio(acc["capped_arr"], acc["base_arr"]),
        "logo_retention": ratio(acc["retained_parents"], acc["eligible_parents"]),
        "eligible_parents": acc["eligible_parents"],
        "retained_parents": acc["retained_parents"],
        "base_arr": money(acc["base_arr"]),
        "current_arr": money(acc["current_arr"]),
        "capped_arr": money(acc["capped_arr"]),
    }


def _retention_row(row: dict) -> dict:
    """The governed retention metrics of one semantic row."""
    return {
        "nrr": r6(row.get("nrr")),
        "grr": r6(row.get("grr")),
        "nrr_committed": r6(row.get("nrr_committed")),
        "logo_retention": r6(row.get("logo_retention")),
        "eligible_parents": int(row.get("eligible_parents") or 0),
        "retained_parents": int(row.get("retained_parents") or 0),
        "base_arr": money(row.get("nrr_base_arr") or 0),
        "current_arr": money(row.get("nrr_retained_arr") or 0),
    }


RETENTION = [
    "nrr",
    "grr",
    "nrr_committed",
    "logo_retention",
    "eligible_parents",
    "retained_parents",
    "nrr_base_arr",
    "nrr_retained_arr",
]


def _require_self_check(name: str, got, expected) -> None:
    if got != expected:
        raise dex.DexError(
            f"the scenario engine's governed variant does not reproduce `{name}` "
            f"({got} vs {expected}); the scenarios are not reported"
        )


# ---------------------------------------------------------------- recipes -----------------


def headline(s: Session, month: str, **_) -> dict:
    trend = s.trend(month)
    metrics = [
        "nrr",
        "grr",
        "nrr_committed",
        "nrr_naive",
        "nrr_reported_currency",
        "logo_retention",
        "arr",
        "arr_reported_currency",
        "eligible_parents",
        "retained_parents",
        "parent_accounts",
        "nrr_base_arr",
        "nrr_retained_arr",
    ]
    by_month = {r["month"]: r for r in s.semantic(metrics, months=(trend[0], month))}
    series = []
    for label in trend:
        row = by_month.get(label, {})
        series.append(
            {
                "month": label,
                "nrr": r6(row.get("nrr")),
                "grr": r6(row.get("grr")),
                "nrr_committed": r6(row.get("nrr_committed")),
                "nrr_naive": r6(row.get("nrr_naive")),
                "logo_retention": r6(row.get("logo_retention")),
                "eligible_parents": int(row.get("eligible_parents") or 0),
            }
        )
    head = by_month[month]
    result = {
        "month": month,
        "nrr": r6(head["nrr"]),
        "grr": r6(head["grr"]),
        "nrr_committed": r6(head["nrr_committed"]),
        "nrr_naive": r6(head["nrr_naive"]),
        "nrr_reported_currency": r6(head["nrr_reported_currency"]),
        "logo_retention": r6(head["logo_retention"]),
        "arr": money(head["arr"]),
        "arr_reported_currency": money(head["arr_reported_currency"]),
        "nrr_base_arr": money(head["nrr_base_arr"]),
        "nrr_retained_arr": money(head["nrr_retained_arr"]),
        "eligible_parents": int(head["eligible_parents"]),
        "retained_parents": int(head["retained_parents"]),
        "parent_accounts": int(head["parent_accounts"]),
        "gap_naive_to_governed_pts": pts(r6(head["nrr"]), r6(head["nrr_naive"])),
        "trend": series,
    }
    tables = [
        {
            "title": f"Net revenue retention, {month} (trailing 12 months, parent account)",
            "columns": [col("Metric"), col("Value", "auto")],
            "rows": [
                ["NRR (governed, constant currency)", ("pct", result["nrr"])],
                ["GRR", ("pct", result["grr"])],
                ["NRR, committed only", ("pct", result["nrr_committed"])],
                ["NRR, naive billing-only calculation", ("pct", result["nrr_naive"])],
                ["Naive -> governed", ("pts", result["gap_naive_to_governed_pts"])],
                ["Logo retention", ("pct", result["logo_retention"])],
                ["ARR (reported currency)", ("usd", result["arr_reported_currency"])],
                ["Parents in the NRR base", ("int", result["eligible_parents"])],
                ["Paying parent accounts", ("int", result["parent_accounts"])],
            ],
        },
        {
            "title": "12-month trend",
            "columns": [
                col("Month"),
                col("NRR", "pct"),
                col("GRR", "pct"),
                col("Committed", "pct"),
                col("Naive", "pct"),
                col("Logos", "pct"),
                col("Base", "int"),
            ],
            "rows": [
                [
                    t["month"],
                    t["nrr"],
                    t["grr"],
                    t["nrr_committed"],
                    t["nrr_naive"],
                    t["logo_retention"],
                    t["eligible_parents"],
                ]
                for t in series
            ],
        },
    ]
    coverage = {
        "months_requested": len(trend),
        "months_returned": sum(1 for t in trend if t in by_month),
        "complete": all(t in by_month for t in trend),
        "eligible_parents": result["eligible_parents"],
        "parent_accounts": result["parent_accounts"],
    }
    return {"result": result, "tables": tables, "coverage": coverage}


def bridge(s: Session, month: str, **_) -> dict:
    rows = s.sql(
        "bridge",
        q.BRIDGE.format(month_end=q.month_end(month)),
        "The nine bridge views are nine counterfactual definitions of ARR; the semantic layer "
        "publishes the governed one (`nrr`) and the naive one (`nrr_naive`), and the governed "
        "mart fct_nrr_bridge materializes all nine for this read.",
    )
    (governed,) = s.semantic(["nrr", "nrr_naive"], months=(month, month))
    steps, prev = [], None
    for row in rows:
        base, cur = Decimal(str(row["base_arr"])), Decimal(str(row["current_arr"]))
        step = {
            "step": row["bridge_step"],
            "view": row["bridge_view"],
            "label": row["step_label"] or "Naive (billing-only calculation)",
            "eligible": row["eligible_keys"],
            "base_arr": money(base),
            "current_arr": money(cur),
            "nrr": r6(row["nrr"]),
            # from the published (6-decimal) NRRs, so the displayed steps add up exactly
            "delta_pts": None if prev is None else pts(r6(row["nrr"]), prev[2]),
            "delta_base_arr": None if prev is None else money(base - prev[0]),
            "delta_current_arr": None if prev is None else money(cur - prev[1]),
            "delta_net_arr": None if prev is None else money((cur - base) - (prev[1] - prev[0])),
        }
        steps.append(step)
        prev = (base, cur, r6(row["nrr"]))
    ties = (
        bool(steps)
        and steps[0]["nrr"] == r6(governed["nrr_naive"])
        and steps[-1]["nrr"] == r6(governed["nrr"])
    )
    result = {
        "month": month,
        "naive_nrr": steps[0]["nrr"] if steps else None,
        "governed_nrr": steps[-1]["nrr"] if steps else None,
        "total_pts": pts(steps[-1]["nrr"], steps[0]["nrr"]) if steps else None,
        "steps": steps,
    }
    tables = [
        {
            "title": f"Naive -> governed NRR bridge, {month}",
            "columns": [
                col("#", "int"),
                col("Step"),
                col("Base keys", "int"),
                col("Base ARR", "usd"),
                col("Current ARR", "usd"),
                col("NRR", "pct"),
                col("Effect", "pts"),
                col("Net $ effect", "usd"),
            ],
            "rows": [
                [
                    st["step"],
                    st["label"],
                    st["eligible"],
                    st["base_arr"],
                    st["current_arr"],
                    st["nrr"],
                    st["delta_pts"],
                    st["delta_net_arr"],
                ]
                for st in steps
            ],
        }
    ]
    coverage = {"steps": len(steps), "ties_to_governed_metrics": ties}
    return {"result": result, "tables": tables, "coverage": coverage}


def accounts(s: Session, month: str, limit: int = 10, **_) -> dict:
    rows = s.sql(
        "account_leaderboard",
        q.ACCOUNT_ROWS.format(month_end=q.month_end(month)),
        "A leaderboard is one row per parent account; MetricFlow answers aggregates.",
    )
    eligible = sorted(
        (
            {
                "parent_account_id": r["parent_account_id"],
                "name": s.name_of(r["parent_account_id"], r["parent_account_name"]),
                "base_arr": money(r["base_arr"]),
                "current_arr": money(r["current_arr"]),
                "capped_arr": money(r["capped_arr"]),
                "ratio": r6(r["account_nrr"]),
                "class": r["account_class"],
                "delta_arr": money(r["delta_arr"]),
                "contribution_pts": round(float(r["contribution_pts"]), 4),
            }
            for r in rows
        ),
        key=lambda a: (-Decimal(a["delta_arr"]), a["parent_account_id"]),
    )
    young = sorted(
        (
            {
                "parent_account_id": r["parent_account_id"],
                "first_paid_month": r["first_paid_month"],
                "first_paid_arr": money(r["first_paid_arr"]),
                "current_arr_at_first_paid_rates": money(r["current_arr_at_first_paid_rates"]),
                "since_first_paid": r6(r["since_first_paid_ratio"]),
            }
            for r in s.sql(
                "under_12_months",
                q.UNDER_12_MONTHS.format(month_end=q.month_end(month)),
                "Parents paying for under 12 months, one row each (not in the headline).",
            )
        ),
        key=lambda a: a["parent_account_id"],
    )
    by_class = s.semantic(
        ["eligible_parents", "nrr_base_arr", "nrr_retained_arr"],
        months=(month, month),
        group_by=("nrr_account_month__account_class",),
    )
    total_base = sum((Decimal(str(r["nrr_base_arr"])) for r in by_class), Decimal(0))
    classes = {}
    for r in by_class:
        name = r["nrr_account_month__account_class"]
        if name is None:
            continue
        base, cur = Decimal(str(r["nrr_base_arr"])), Decimal(str(r["nrr_retained_arr"]))
        classes[name] = {
            "parents": int(r["eligible_parents"]),
            "base_arr": money(base),
            "current_arr": money(cur),
            "delta_arr": money(cur - base),
            "contribution_pts": round(float((cur - base) / total_base * 100), 4)
            if total_base
            else None,
        }
    classes = {
        k: classes[k] for k in ("expanding", "stable", "contracting", "churned") if k in classes
    }
    top = [a for a in eligible if Decimal(a["delta_arr"]) > 0][:limit]
    bottom = sorted(
        (a for a in eligible if Decimal(a["delta_arr"]) < 0),
        key=lambda a: (Decimal(a["delta_arr"]), a["parent_account_id"]),
    )[:limit]
    result = {
        "month": month,
        "classes": classes,
        "top_expanders": top,
        "top_detractors": bottom,
        "eligible": eligible,
        "under_12_months": young,
    }
    leader_cols = [
        col("Parent account"),
        col("Base ARR", "usd"),
        col("Current ARR", "usd"),
        col("Ratio", "pct"),
        col("Class"),
        col("$ change", "usd"),
        col("NRR pts", "pts"),
    ]

    def leader_rows(items):
        return [
            [
                a["name"],
                a["base_arr"],
                a["current_arr"],
                a["ratio"],
                a["class"],
                a["delta_arr"],
                a["contribution_pts"],
            ]
            for a in items
        ]

    tables = [
        {
            "title": f"Account classes, {month} (eligible parents, T12M at M-12 rates)",
            "columns": [
                col("Class"),
                col("Parents", "int"),
                col("Base ARR", "usd"),
                col("Current ARR", "usd"),
                col("$ change", "usd"),
                col("NRR pts", "pts"),
            ],
            "rows": [
                [
                    k,
                    v["parents"],
                    v["base_arr"],
                    v["current_arr"],
                    v["delta_arr"],
                    v["contribution_pts"],
                ]
                for k, v in classes.items()
            ],
        },
        {
            "title": f"Top {len(top)} expanders by $ contribution",
            "columns": leader_cols,
            "rows": leader_rows(top),
        },
        {
            "title": f"Top {len(bottom)} detractors by $ contribution",
            "columns": leader_cols,
            "rows": leader_rows(bottom),
        },
    ]
    coverage = {
        "eligible_parents": len(eligible),
        "class_counts_match_rows": sum(c["parents"] for c in classes.values()) == len(eligible),
        "under_12_months_not_in_headline": len(young),
    }
    return {"result": result, "tables": tables, "coverage": coverage}


def account(s: Session, month: str, name: str | None = None, **_) -> dict:
    if not name:
        raise RecipeError("`account` needs a parent account name or id, e.g. 'Ixian Robotics'")
    matches = s.sql(
        "find_parent",
        q.FIND_PARENT.format(needle=q.literal(name), pattern=q.literal("%" + name.lower() + "%")),
        "Resolving a name to a parent account is a lookup, not a metric.",
    )
    exact = [
        m
        for m in matches
        if m["parent_account_id"] == name or m["parent_account_name"].lower() == name.lower()
    ]
    if len(exact) == 1:
        matches = exact
    if not matches:
        raise RecipeError(f"no paying parent account matches {name!r}")
    if len(matches) > 1:
        names = ", ".join(f"{m['parent_account_name']} ({m['parent_account_id']})" for m in matches)
        raise RecipeError(f"{name!r} matches {len(matches)} parent accounts: {names}")
    parent = matches[0]
    pid = parent["parent_account_id"]
    entity = f"{{{{ Entity('parent_account') }}}} = {q.literal(pid)}"
    history_rows = s.semantic(
        [
            "arr_committed_reported_currency",
            "arr_usage_reported_currency",
            "arr_reported_currency",
            "arr_committed",
            "arr_usage",
            "arr",
        ],
        months=(s.first_month, s.last_month),
        where=(entity,),
    )
    history = {}
    for r in sorted(history_rows, key=lambda r: r["month"]):
        values = [
            r[k]
            for k in (
                "arr_committed_reported_currency",
                "arr_usage_reported_currency",
                "arr_committed",
                "arr_usage",
            )
        ]
        if not any(values):
            continue
        history[r["month"]] = {
            "committed": money(r["arr_committed_reported_currency"]),
            "usage": money(r["arr_usage_reported_currency"]),
            "total": money(r["arr_reported_currency"]),
            "committed_constant": money(r["arr_committed"]),
            "usage_constant": money(r["arr_usage"]),
            "total_constant": money(r["arr"]),
        }
    (retention,) = s.semantic(
        ["nrr", "grr", "nrr_base_arr", "nrr_retained_arr", "eligible_parents"],
        months=(month, month),
        group_by=("nrr_account_month__account_class", "nrr_account_month__nrr_scope"),
        where=(entity,),
    ) or [{}]
    customers = s.sql(
        "account_stripe_customers",
        q.ACCOUNT_STRIPE_CUSTOMERS.format(parent=q.literal(pid)),
        "The spine's Stripe customers of one parent: rows, not a metric.",
    )
    reseller_names = s.sql(
        "account_reseller_names",
        q.ACCOUNT_RESELLER_NAMES.format(parent=q.literal(pid)),
        "Reseller end-customer names mapped to one parent, counted per reseller (the names are "
        "PII-flagged by Dex's firewall).",
    )
    sources = s.sql(
        "account_sources",
        q.ACCOUNT_SOURCES.format(parent=q.literal(pid), month_end=q.month_end(month)),
        "Revenue lines by source system: a composition of the governed balance.",
    )
    in_base = bool(retention.get("eligible_parents"))
    result = {
        "month": month,
        "parent_account_id": pid,
        "name": s.name_of(pid, parent["parent_account_name"]),
        "motion": parent["motion"],
        "channel": parent["channel"],
        "reseller": parent["reseller"],
        "segment": parent["segment"],
        "country": parent["country"],
        "first_paid_month": parent["first_paid_month"],
        "last_paid_month": parent["last_paid_month"],
        "nrr_scope": retention.get("nrr_account_month__nrr_scope"),
        "class": retention.get("nrr_account_month__account_class"),
        "nrr": r6(retention.get("nrr")) if in_base else None,
        "grr": r6(retention.get("grr")) if in_base else None,
        "base_arr": money(retention.get("nrr_base_arr")) if in_base else None,
        "current_arr": money(retention.get("nrr_retained_arr")) if in_base else None,
        "stripe_customers": [
            {k: c[k] for k in ("stripe_customer_id", "currency", "resolved_by")} for c in customers
        ],
        "reseller_end_customer_names": reseller_names,
        "sources": [
            {
                "revenue_source": r["revenue_source"],
                "component": r["component"],
                "lines": r["lines"],
                "committed_arr_usd": money(r["committed_arr_usd"]),
                "usage_month_usd": money(r["usage_month_usd"]),
            }
            for r in sources
        ],
        "history": history,
    }
    tables = [
        {
            "title": f"{result['name']} ({pid})",
            "columns": [col("Field"), col("Value", "auto")],
            "rows": [
                [
                    "Motion / channel / reseller",
                    f"{result['motion']} / {result['channel']} / {result['reseller'] or '-'}",
                ],
                ["Segment, country", f"{result['segment']}, {result['country'] or '-'}"],
                [
                    "First / last paid month",
                    f"{result['first_paid_month']} / {result['last_paid_month']}",
                ],
                [f"NRR {month} ({result['nrr_scope']})", ("pct", result["nrr"])],
                ["Class", result["class"] or "-"],
                ["Base ARR (M-12)", ("usd", result["base_arr"])],
                ["Current ARR (M-12 rates)", ("usd", result["current_arr"])],
                ["Stripe customers", ", ".join(c["stripe_customer_id"] for c in customers) or "-"],
                [
                    "Reseller end-customer names",
                    ", ".join(
                        f"{r['reseller']} {r['names']} ({r['resolved_by']})" for r in reseller_names
                    )
                    or "-",
                ],
            ],
        },
        {
            "title": f"Revenue sources, {month}",
            "columns": [
                col("Source"),
                col("Component"),
                col("Lines", "int"),
                col("Committed ARR", "usd"),
                col("Usage (month)", "usd"),
            ],
            "rows": [
                [
                    r["revenue_source"],
                    r["component"],
                    r["lines"],
                    r["committed_arr_usd"],
                    r["usage_month_usd"],
                ]
                for r in result["sources"]
            ],
        },
        {
            "title": "ARR history",
            "columns": [
                col("Month"),
                col("Committed", "usd"),
                col("Usage", "usd"),
                col("ARR (reported)", "usd"),
                col("ARR (M-12 rates)", "usd"),
            ],
            "rows": [
                [m, h["committed"], h["usage"], h["total"], h["total_constant"]]
                for m, h in history.items()
            ],
        },
    ]
    coverage = {
        "months_with_arr": len(history),
        "stripe_customers": len(customers),
        "reseller_end_customer_names": sum(r["names"] for r in reseller_names),
        "in_nrr_base": in_base,
    }
    return {"result": result, "tables": tables, "coverage": coverage}


MOTIONS = ("design_partner", "free_trial", "direct", "reseller")


def motions(s: Session, month: str, **_) -> dict:
    trend = s.trend(month)
    rows = s.semantic(
        [*RETENTION, "parent_accounts", "arr_reported_currency"],
        months=(month, month),
        group_by=("parent_account__motion",),
    )
    by_motion = {}
    for r in rows:
        if r["parent_account__motion"] is None:
            continue
        by_motion[r["parent_account__motion"]] = {
            **_retention_row(r),
            "parent_accounts": int(r["parent_accounts"] or 0),
            "arr_reported_currency": money(r["arr_reported_currency"]),
        }
    by_motion = {m: by_motion[m] for m in MOTIONS if m in by_motion}

    governed = s.semantic(["nrr"], months=(trend[0], month))
    governed_dp = s.semantic(
        ["nrr"],
        months=(trend[0], month),
        where=("{{ Dimension('parent_account__motion') }} = 'design_partner'",),
    )
    scen = s.scenarios(["governed", "dp_list_price"], trend)
    for label in trend:
        g_all = next((r6(r["nrr"]) for r in governed if r["month"] == label), None)
        g_dp = next((r6(r["nrr"]) for r in governed_dp if r["month"] == label), None)
        _require_self_check(
            f"nrr {label}", scen.get(("governed", label, "all"), {}).get("nrr"), g_all
        )
        _require_self_check(
            f"nrr (design partners) {label}",
            scen.get(("governed", label, "design_partner"), {}).get("nrr"),
            g_dp,
        )
    dp_series = []
    for label in trend:
        gov = scen.get(("governed", label, "design_partner"), _retention(_zero()))
        alt = scen.get(("dp_list_price", label, "design_partner"), _retention(_zero()))
        gall, aall = scen[("governed", label, "all")], scen[("dp_list_price", label, "all")]
        dp_series.append(
            {
                "month": label,
                "design_partner": {"governed": gov, "list_price": alt},
                "all": {"governed": gall, "list_price": aall},
                "design_partner_delta_pts": pts(alt["nrr"], gov["nrr"]),
                "all_delta_pts": pts(aall["nrr"], gall["nrr"]),
            }
        )
    result = {"month": month, "by_motion": by_motion, "dp_free_months_at_list_price": dp_series}
    tables = [
        {
            "title": f"Retention by acquisition motion, {month}",
            "columns": [
                col("Motion"),
                col("NRR", "pct"),
                col("GRR", "pct"),
                col("Committed", "pct"),
                col("Logos", "pct"),
                col("Base", "int"),
                col("Retained", "int"),
                col("ARR (reported)", "usd"),
            ],
            "rows": [
                [
                    m,
                    v["nrr"],
                    v["grr"],
                    v["nrr_committed"],
                    v["logo_retention"],
                    v["eligible_parents"],
                    v["retained_parents"],
                    v["arr_reported_currency"],
                ]
                for m, v in by_motion.items()
            ],
        },
        {
            "title": "Sensitivity: design partners' free months at list price instead of 0",
            "columns": [
                col("Month"),
                col("DP NRR", "pct"),
                col("at list", "pct"),
                col("Effect", "pts"),
                col("DP base", "int"),
                col("at list", "int"),
                col("All NRR", "pct"),
                col("at list", "pct"),
            ],
            "rows": [
                [
                    d["month"],
                    d["design_partner"]["governed"]["nrr"],
                    d["design_partner"]["list_price"]["nrr"],
                    d["design_partner_delta_pts"],
                    d["design_partner"]["governed"]["eligible_parents"],
                    d["design_partner"]["list_price"]["eligible_parents"],
                    d["all"]["governed"]["nrr"],
                    d["all"]["list_price"]["nrr"],
                ]
                for d in dp_series
            ],
        },
    ]
    coverage = {
        "motions": list(by_motion),
        "eligible_parents": sum(v["eligible_parents"] for v in by_motion.values()),
        "scenario_engine_reproduces_governed": True,
        "trend_months": len(trend),
    }
    notes = [
        (
            "Free months are 0 ARR (locked): a design partner joins the NRR base 12 months "
            "after its first paid month. At list price its free months count, so it joins earlier."
        ),
        (
            "Pricing free months moves NRR only while they are in the base month: every free "
            "period ended within six months of a Jun-Dec 2024 start."
        ),
    ]
    return {"result": result, "tables": tables, "coverage": coverage, "notes": notes}


def resellers(s: Session, month: str, **_) -> dict:
    rows = s.semantic(
        [
            *RETENTION,
            "parent_accounts",
            "reseller_arr_reported_currency",
            "unmapped_reseller_arr_reported_currency",
            "unmapped_reseller_share",
        ],
        months=(month, month),
        group_by=("parent_account__reseller",),
    )
    margin = {
        r["reseller"]: r
        for r in s.sql(
            "reseller_margin",
            q.RESELLER_MARGIN.format(month_end=q.month_end(month)),
            "Statement gross and margin are not ARR; no semantic model reads reseller lines.",
        )
    }
    by_reseller = {}
    for r in sorted(rows, key=lambda r: r["parent_account__reseller"] or ""):
        name = r["parent_account__reseller"]
        if name is None:
            continue
        m = margin.get(name, {})
        by_reseller[name] = {
            **_retention_row(r),
            "parent_accounts": int(r["parent_accounts"] or 0),
            "reseller_arr": money(r["reseller_arr_reported_currency"]),
            "unmapped_arr": money(r["unmapped_reseller_arr_reported_currency"]),
            "unmapped_share": r6(r["unmapped_reseller_share"]),
            "currency": m.get("currency"),
            "statement_lines_t12m": m.get("statement_lines", 0),
            "net_t12m": money(Decimal(m["net_minor"]) / 100)
            if m.get("net_minor") is not None
            else None,
            "gross_t12m": money(Decimal(m["gross_minor"]) / 100)
            if m.get("gross_minor") is not None
            else None,
            "margin_t12m": money(Decimal(m["margin_minor"]) / 100)
            if m.get("margin_minor") is not None
            else None,
            "margin_rate": ratio(m["margin_minor"], m["gross_minor"])
            if m.get("gross_minor")
            else None,
        }
    moves = [
        {
            "parent_account_id": r["parent_account_id"],
            "name": s.name_of(r["parent_account_id"], r["parent_account_name"]),
            "from_channel": r["from_channel"],
            "to_channel": r["to_channel"],
            "reseller": r["reseller"],
        }
        for r in s.sql(
            "channel_moves",
            q.CHANNEL_MOVES,
            "A parent's channel at its first paid month is not a semantic attribute.",
        )
    ]
    moved = {}
    if moves:
        ids = ", ".join(q.literal(m["parent_account_id"]) for m in moves)
        (row,) = s.semantic(
            RETENTION,
            months=(month, month),
            where=(f"{{{{ Entity('parent_account') }}}} IN ({ids})",),
        ) or [{}]
        moved = _retention_row(row)
    result = {
        "month": month,
        "by_reseller": by_reseller,
        "channel_moves": moves,
        "channel_moves_retention": moved,
    }
    tables = [
        {
            "title": f"Retention by reseller, {month} (end customers, net of margin)",
            "columns": [
                col("Reseller"),
                col("NRR", "pct"),
                col("GRR", "pct"),
                col("Logos", "pct"),
                col("Base", "int"),
                col("Reseller ARR", "usd"),
                col("Unmapped", "pct"),
                col("Margin T12M", "pct"),
            ],
            "rows": [
                [
                    k,
                    v["nrr"],
                    v["grr"],
                    v["logo_retention"],
                    v["eligible_parents"],
                    v["reseller_arr"],
                    v["unmapped_share"],
                    v["margin_rate"],
                ]
                for k, v in by_reseller.items()
            ],
        },
        {
            "title": f"Channel moves ({len(moves)} parents; NRR {month}: "
            f"{_fmt('pct', moved.get('nrr'))})",
            "columns": [col("Parent account"), col("From"), col("To"), col("Reseller")],
            "rows": [[m["name"], m["from_channel"], m["to_channel"], m["reseller"]] for m in moves],
        },
    ]
    coverage = {
        "resellers": list(by_reseller),
        "unmapped_arr": money(
            sum((Decimal(v["unmapped_arr"]) for v in by_reseller.values()), Decimal(0))
        ),
        "net_only_statements": [k for k, v in by_reseller.items() if v["gross_t12m"] is None],
        "channel_moves": len(moves),
    }
    notes = [
        "Reseller revenue counts at the end customer, net of the reseller's margin (locked).",
        (
            "Margin T12M = (gross - net) / gross over the statement lines of the last 12 "
            "periods; net-only statements (Spacing Partners) do not report it."
        ),
        (
            "Unmapped share = ARR of the reseller's UNMAPPED placeholder parent / ARR from its "
            "statements; a Standing Violation until the reviewed seed maps the names."
        ),
    ]
    return {"result": result, "tables": tables, "coverage": coverage, "notes": notes}


def cohorts(s: Session, month: str, **_) -> dict:
    rows = s.semantic(
        [*RETENTION, "parent_accounts", "arr_reported_currency"],
        months=(month, month),
        group_by=("parent_account__first_paid_quarter",),
    )
    by_cohort = {}
    for r in sorted(rows, key=lambda r: r["parent_account__first_paid_quarter"] or ""):
        name = r["parent_account__first_paid_quarter"]
        if name is None:
            continue
        by_cohort[name] = {
            **_retention_row(r),
            "parent_accounts": int(r["parent_accounts"] or 0),
            "arr_reported_currency": money(r["arr_reported_currency"]),
        }
    result = {"month": month, "by_cohort": by_cohort}
    tables = [
        {
            "title": f"NRR by first-paid-quarter cohort, {month}",
            "columns": [
                col("Cohort"),
                col("NRR", "pct"),
                col("GRR", "pct"),
                col("Logos", "pct"),
                col("Base", "int"),
                col("Paying now", "int"),
                col("ARR (reported)", "usd"),
            ],
            "rows": [
                [
                    k,
                    v["nrr"],
                    v["grr"],
                    v["logo_retention"],
                    v["eligible_parents"],
                    v["parent_accounts"],
                    v["arr_reported_currency"],
                ]
                for k, v in by_cohort.items()
            ],
        }
    ]
    young = [k for k, v in by_cohort.items() if not v["eligible_parents"]]
    coverage = {
        "cohorts": len(by_cohort),
        "cohorts_in_headline": len(by_cohort) - len(young),
        "cohorts_not_in_headline": young,
    }
    notes = ["A cohort enters the NRR base 12 months after its first paid month."]
    return {"result": result, "tables": tables, "coverage": coverage, "notes": notes}


SENSITIVITY = (
    # (policy, variant, label, governed?)
    ("usage", "governed", "Usage T3M x4 (governed)", True),
    ("usage", "usage_current_x12", "Usage current month x12", False),
    ("currency", "governed", "Constant currency, M-12 rates (governed)", True),
    ("currency", "reported_currency", "Reported currency, each month's rates", False),
    ("dunning", "dunning_0d", "Dunning window 0 days (every cancel is churn)", False),
    ("dunning", "governed", "Dunning window 30 days (governed)", True),
    ("dunning", "dunning_60d", "Dunning window 60 days", False),
)


def sensitivity(s: Session, month: str, **_) -> dict:
    variants = ["governed", "usage_current_x12", "reported_currency", "dunning_0d", "dunning_60d"]
    scen = s.scenarios(variants, [month])
    (gov,) = s.semantic(
        ["nrr", "grr", "logo_retention", "eligible_parents", "nrr_reported_currency"],
        months=(month, month),
    )
    engine = scen[("governed", month, "all")]
    _require_self_check("nrr", engine["nrr"], r6(gov["nrr"]))
    _require_self_check("grr", engine["grr"], r6(gov["grr"]))
    _require_self_check(
        "nrr_reported_currency",
        scen[("reported_currency", month, "all")]["nrr"],
        r6(gov["nrr_reported_currency"]),
    )
    rows = []
    for policy, variant, label, governed in SENSITIVITY:
        v = scen[(variant, month, "all")]
        rows.append(
            {
                "policy": policy,
                "variant": variant,
                "label": label,
                "governed": governed,
                **v,
                "delta_pts": pts(v["nrr"], engine["nrr"]),
            }
        )
    result = {"month": month, "governed_nrr": engine["nrr"], "scenarios": rows}
    tables = [
        {
            "title": f"NRR sensitivity to policy, {month} (one rule changed at a time)",
            "columns": [
                col("Policy"),
                col("Variant"),
                col("NRR", "pct"),
                col("vs governed", "pts"),
                col("GRR", "pct"),
                col("Logos", "pct"),
                col("Base", "int"),
            ],
            "rows": [
                [
                    r["policy"],
                    r["label"],
                    r["nrr"],
                    r["delta_pts"],
                    r["grr"],
                    r["logo_retention"],
                    r["eligible_parents"],
                ]
                for r in rows
            ],
        }
    ]
    coverage = {
        "scenario_engine_reproduces_governed": True,
        "variants": variants,
    }
    notes = [
        (
            "Each variant changes one locked policy and keeps every other one; the governed row "
            "is re-derived by the same SQL and matches `nrr`, `grr` and `nrr_reported_currency`."
        ),
    ]
    return {"result": result, "tables": tables, "coverage": coverage, "notes": notes}


def status(s: Session | None, ready: dict, **_) -> dict:
    built, checked = ready["build"] or {}, ready["check"] or {}
    summary = built.get("summary", {})
    freshness, unmapped = [], []
    if s is not None:
        freshness = s.sql(
            "freshness",
            q.FRESHNESS,
            "Latest observation per source: a freshness probe, not a metric.",
        )
        unmapped = s.sql(
            "unmapped_reseller_names",
            q.UNMAPPED_NAMES,
            "The Standing Violation's names per reseller (the dbt test counts them).",
        )
    standing = summary.get("standing_violations", {})
    result = {
        "ready": ready["ready"],
        "reasons": ready["reasons"],
        "calendar": built.get("calendar"),
        "build": {
            "built_at": built.get("built_at"),
            "success": summary.get("success"),
            "outcome": summary.get("outcome"),
            "nodes": summary.get("nodes"),
            "failed": summary.get("failed"),
            "other_warnings": summary.get("other_warnings"),
            "verification": {
                k: summary.get("verification", {}).get(k)
                for k in ("ran", "by_severity", "blocking")
            },
        },
        "check": {
            "checked_at": checked.get("checked_at"),
            "success": checked.get("success"),
            "problems": checked.get("problems"),
            "verify": {k: checked.get("verify", {}).get(k) for k in ("by_severity", "blocking")},
            "metrics_tested": len(checked.get("metrics_tested", [])),
            "drift": checked.get("drift"),
        },
        "standing_violations": {
            name: {
                "count": count,
                "by_reseller": {r["reseller"]: r["names"] for r in unmapped},
                "policy": "warns at the measured baseline (4 names), fails above it (#1)",
            }
            for name, count in standing.items()
        },
        "freshness": {r["source"]: r["latest"] for r in freshness},
        "rows_after_calendar": {
            r["source"]: r["rows_after_calendar"] for r in freshness if r["rows_after_calendar"]
        },
    }
    rows = [
        ["Ready to answer", "yes" if ready["ready"] else "no: " + "; ".join(ready["reasons"])],
        [
            "Calendar",
            (
                f"{(built.get('calendar') or {}).get('first_month')} .. "
                f"{(built.get('calendar') or {}).get('last_month')} (latest complete month)"
            ),
        ],
        ["Built", f"{built.get('built_at')} ({summary.get('outcome')})"],
        ["dbt nodes", ", ".join(f"{k} {v}" for k, v in (summary.get("nodes") or {}).items())],
        ["Failed nodes", ", ".join(summary.get("failed") or []) or "none"],
        ["Dex build verification", _severities(summary.get("verification", {}))],
        ["Checked", str(checked.get("checked_at"))],
        ["dex maintain verify", _severities(checked.get("verify", {}))],
        ["Semantic metrics answering", str(len(checked.get("metrics_tested", [])))],
        ["Drift check", _drift_line(checked.get("drift") or {})],
    ]
    for name, v in result["standing_violations"].items():
        detail = ", ".join(f"{k} {n}" for k, n in v["by_reseller"].items())
        rows.append([f"Standing Violation: {name}", f"{v['count']} ({detail})"])
    tables = [
        {"title": "Status", "columns": [col("Item"), col("Value")], "rows": rows},
        {
            "title": "Freshness (latest observation per source)",
            "columns": [col("Source"), col("Latest"), col("Dated after the calendar", "int")],
            "rows": [[r["source"], r["latest"], r["rows_after_calendar"]] for r in freshness],
        },
    ]
    coverage = {"sources": len(freshness), "build_recorded": bool(built), "checked": bool(checked)}
    return {"result": result, "tables": tables, "coverage": coverage}


def _severities(block: dict) -> str:
    by = block.get("by_severity") or {}
    text = ", ".join(f"{k} {v}" for k, v in by.items()) or "no findings"
    return text + ("; BLOCKING" if block.get("blocking") else "; nothing blocking")


def _drift_line(drift: dict) -> str:
    """``dex maintain check`` against the committed baseline, as ``choam-nrr check`` read it."""
    if not drift.get("ran"):
        return drift.get("reason", "-")
    set_aside = len(drift.get("standing") or []) + len(drift.get("recurring") or [])
    return f"{drift.get('count', 0)} finding(s), {set_aside} standing or recurring set aside; " + (
        "BLOCKING" if drift.get("blocking") else "nothing blocking"
    )


HANDLERS = {
    "headline": headline,
    "bridge": bridge,
    "accounts": accounts,
    "account": account,
    "motions": motions,
    "resellers": resellers,
    "cohorts": cohorts,
    "sensitivity": sensitivity,
}


# ---------------------------------------------------------------- envelope ----------------


def _dex_version() -> str | None:
    try:
        return metadata.version("exmergo-dex-core")
    except metadata.PackageNotFoundError:
        return None


def answer(
    root: Path,
    recipe: str,
    *,
    name: str | None = None,
    month: str | None = None,
    limit: int = 10,
    warehouse: str | None = None,
    withhold_names: bool = False,
) -> dict:
    """Run one recipe; return its envelope (see the module docstring)."""
    if recipe not in RECIPES:
        raise RecipeError(f"unknown recipe {recipe!r}; one of: {', '.join(RECIPES)}")
    root = Path(root).resolve()
    db = warehouse_path(root, warehouse)
    ready = lifecycle.readiness(root)
    built = ready["build"] or {}
    calendar = built.get("calendar") or {}
    session = None
    if calendar and db.exists():
        session = Session(
            root, db, calendar["first_month"], calendar["last_month"], withhold_names=withhold_names
        )
    if recipe == "status":
        body = status(session, ready)
        period = {"month": calendar.get("last_month")}
    else:
        if not ready["ready"] or session is None:
            raise RecipeError(
                "not ready to answer: " + "; ".join(ready["reasons"] or ["no warehouse"])
            )
        label = session.nrr_month(month)
        body = HANDLERS[recipe](session, label, name=name, limit=limit)
        period = {
            "month": label,
            "base_month": session.label(session.index(label) - 12),
            "trend": session.trend(label) if recipe in ("headline", "motions") else None,
            "latest_complete_month": session.last_month,
        }
    checked = ready["check"] or {}
    envelope = {
        "recipe": recipe,
        "question": RECIPES[recipe],
        "period": period,
        "metrics": session.metrics if session else [],
        "coverage": body["coverage"],
        "provenance": {
            "source_revision": built.get("source_revision"),
            "code_digest": ready["code_digest"],
            "built_at": built.get("built_at"),
            "checked_at": checked.get("checked_at"),
            "ready": ready["ready"],
            "names_withheld": withhold_names,
            "warehouse": str(db.relative_to(root)) if db.is_relative_to(root) else str(db),
            "dex_version": _dex_version(),
        },
        "sources": session.sources if session else [],
        "result": body["result"],
        "notes": body.get("notes", []),
        "tables": body["tables"],
    }
    return envelope


# ---------------------------------------------------------------- table view --------------


def _fmt(kind: str, value) -> str:
    if value is None:
        return "-"
    if isinstance(value, tuple):
        kind, value = value
        return _fmt(kind, value)
    if kind == "usd":
        amount = Decimal(str(value))
        return f"{'-' if amount < 0 else ''}${abs(amount):,.2f}"
    if kind == "pct":
        return f"{float(value) * 100:.1f}%"
    if kind == "pts":
        return f"{float(value):+.1f} pts"
    if kind == "int":
        return f"{int(value):,}"
    return str(value)


def render(envelope: dict) -> str:
    """The human table view of an envelope."""
    out = [f"choam-nrr question {envelope['recipe']}: {envelope['question']}"]
    period = envelope["period"]
    if period.get("base_month"):
        out.append(f"Month {period['month']} (base {period['base_month']})")
    for table in envelope["tables"]:
        cols = table["columns"]
        cells = [[_fmt(c["kind"], v) for c, v in zip(cols, row)] for row in table["rows"]]
        widths = [max([len(c["name"]), *(len(r[i]) for r in cells)]) for i, c in enumerate(cols)]
        right = [c["kind"] not in ("text", "auto") for c in cols]

        def line(values, widths=widths, right=right):
            return "  ".join(
                v.rjust(w) if r else v.ljust(w) for v, w, r in zip(values, widths, right)
            ).rstrip()

        out += ["", table["title"], line([c["name"] for c in cols])]
        out.append("  ".join("-" * w for w in widths))
        out += [line(r) for r in cells] or ["(no rows)"]
    for note in envelope.get("notes", []):
        out += ["", f"Note: {note}"]
    prov = envelope["provenance"]
    revision = prov.get("source_revision") or {}
    out += [
        "",
        (
            f"Sources: {len(envelope['sources'])} Dex call(s); governed metrics: "
            f"{', '.join(envelope['metrics']) or '-'}"
        ),
        (
            f"Source revision {revision.get('git_commit') or revision.get('raw_sha256')}, "
            f"code {prov['code_digest'][:19]}, built {prov['built_at']}, "
            f"checked {prov['checked_at']}"
        ),
    ]
    return "\n".join(out)
