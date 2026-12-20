"""Phase 5 (#6): the drift baseline and the November drift story, run with open-source Dex.

This is Dex Enterprise's Drift Check run by hand:

1. **Baseline** (``baseline``): on a known-good build, ``dex explore map --full`` and
   ``dex explore relationships --verify --use-project`` measure every object and every join
   (the project's declared ones and Dex's inferred ones, each with its orphan fraction), then ``dex maintain snapshot`` pins them as ``.dex/snapshot.json``.
   ``maintain check`` against it reports only the Standing Findings below.
2. **November lands** (``land``): ``choam-nrr generate --drift 2026-11`` into a separate tree,
   loaded into its own warehouse. The committed sources stay October's.
3. **Drift check** (``check``): ``dex maintain check`` on the November warehouse against the
   baseline. ``classify`` holds every finding to a cause: one of the four planted drifts, one of
   their known downstream consequences, or a Standing Finding. Anything else is unexplained.
4. **Reconcile** (``reconcile``): ``dex maintain reconcile`` stores its proposals as a plan;
   mechanical fixes go through ``dex transform``, business decisions become an issue.

The snapshot holds measured column values (ranges and small value domains). Dex already leaves
out the values of the columns it flags as personal data; ``sanitize_snapshot`` also withholds the
columns the Phase 2 policy treats as personal data that Dex does not flag (``POLICY_PII``), since
the snapshot is committed. Drift is judged on counts and fractions, never on those values.
"""

from __future__ import annotations

import json
import shutil
from decimal import Decimal
from pathlib import Path

from choam_nrr import dex
from choam_nrr.load import load
from choam_nrr.scope.session import POLICY_PII, VALUE_FIELDS

CATALOG = "analytics"
MONTH = "2026-11"

# Columns the Phase 2 policy treats as personal data, wherever they are copied (the dbt seed
# copy lives in schema main).
SNAPSHOT_POLICY_PII = {
    **POLICY_PII,
    f"{CATALOG}.main.account_overrides": ("reviewed_by",),
}

# Findings `maintain check` reports on the accepted baseline itself, each by design. They are
# measured on every run (null fractions are not diffed against the snapshot), so they are named
# here with the reason they stand, and never count as drift.
STANDING: dict[tuple, str] = {
    ("grain", "fully_null_column", "main.stg_reseller__spacing", "gross_minor"): (
        "Spacing Partners reports net amounts only (docs/requests/002-staging.md)"
    ),
    ("grain", "fully_null_column", "main.stg_reseller__spacing", "margin_minor"): (
        "Spacing Partners reports net amounts only (docs/requests/002-staging.md)"
    ),
    ("grain", "mostly_null_column", "raw.hubspot_deals", "Is design partner"): (
        "the flag is set on design-partner deals only (docs/data-quality.md)"
    ),
    ("grain", "no_rows", "main.reviewed_acquisitions", None): (
        "no acquisition is reviewed by October 2026 (docs/requests/014-november-decisions.md)"
    ),
    ("grain", "no_rows", "main.int_parent_acquisitions", None): (
        "no acquisition is reviewed by October 2026 (docs/requests/014-november-decisions.md)"
    ),
}
# The Standing Findings that last only until the first acquisition is reviewed.
STANDING_UNTIL_ACQUISITION = {k for k in STANDING if k[1] == "no_rows"}

# The four planted drifts and the finding each must produce (generator/drift.py).
PLANTED: dict[tuple, str] = {
    ("schema", "column_added", "raw.reseller_fremen", "Kunde"): "schema",
    ("grain", "join_orphans_increased", "main.stg_stripe__subscription_items", "price_id"): (
        "semantic"
    ),
    ("grain", "join_orphans_increased", "main.stg_hubspot__companies", "parent_company_id"): (
        "spine"
    ),
    ("volume", "row_count_changed", "raw.usage_daily", None): "volume",
}

# What the planted drifts break downstream while the project is not yet reconciled: the views
# over the raw tables see November before any model is fixed. With the reconciled staging
# (docs/requests/012-november-reconcile.md) none of them is reported.
CONSEQUENCES: dict[tuple, str] = {
    # November's Fremen lines have no `Endkunde`, so their name is NULL and their ids collide.
    ("grain", "key_lost_uniqueness", "main.int_reseller_lines", "reseller_line_id"): "schema",
    ("grain", "key_lost_uniqueness", "main.int_reseller_customer_map", "end_customer_name"): (
        "schema"
    ),
    # The re-delivered September rows double the month until staging keeps the latest delivery.
    ("volume", "row_count_changed", "main.stg_usage_daily", None): "volume",
}


# Joins whose orphan share moves with every month that lands, by design, so a monthly check
# always reports them: they are not drift of the month, and their reason is named.
RECURRING: dict[tuple, str] = {
    ("grain", "join_orphans_increased", "raw.usage_daily", "workspace_id"): (
        "usage of reseller-managed workspaces has no Stripe workspace (reseller usage comes from "
        "the statements), and their share of each month grows with the reseller channel"
    ),
    ("grain", "join_orphans_increased", "main.stg_usage_daily", "workspace_id"): (
        "usage of reseller-managed workspaces has no Stripe workspace (reseller usage comes from "
        "the statements), and their share of each month grows with the reseller channel"
    ),
}
# Dex's own name-only guesses: joins it inferred from a shared column name and, at the
# baseline, measured almost entirely orphaned ("the shared name is not evidence of a shared
# key"). Any new row moves them.
NAME_ONLY_ORPHAN_FLOOR = 0.9


def _name_only(finding: dict) -> bool:
    before = (finding.get("data") or {}).get("orphan_fraction_before")
    return (
        finding.get("code") == "join_orphans_increased"
        and before is not None
        and before >= NAME_ONLY_ORPHAN_FLOOR
    )


def finding_key(finding: dict) -> tuple:
    identifier = finding.get("identifier") or ""
    if identifier.startswith(f"{CATALOG}."):
        identifier = identifier[len(CATALOG) + 1 :]
    return (finding.get("axis"), finding.get("code"), identifier, finding.get("column"))


def classify(findings: list[dict]) -> dict:
    """Hold every finding to a cause: a planted drift, a consequence of one, a recurring
    movement or a Standing Finding. ``missing`` (planted drifts not reported) and
    ``unexplained`` (findings with no cause) must both be empty."""
    seen = {finding_key(f): f for f in findings}
    out: dict = {
        "planted": {},
        "consequences": {},
        "recurring": {},
        "standing": {},
        "unexplained": [],
    }
    for key, f in seen.items():
        brief = {"severity": f.get("severity"), "detail": f.get("detail")}
        label = "|".join("" if k is None else str(k) for k in key)
        if key in PLANTED:
            out["planted"][label] = {"drift": PLANTED[key], **brief}
        elif key in CONSEQUENCES:
            out["consequences"][label] = {"drift": CONSEQUENCES[key], **brief}
        elif key in RECURRING:
            out["recurring"][label] = {"reason": RECURRING[key], **brief}
        elif _name_only(f):
            out["recurring"][label] = {
                "reason": "a join Dex inferred from a shared column name and measured "
                f"{f['data']['orphan_fraction_before']:.0%} orphaned at the baseline; any new "
                "row moves it",
                **brief,
            }
        elif key in STANDING:
            out["standing"][label] = {"reason": STANDING[key], **brief}
        else:
            out["unexplained"].append({"key": label, **brief})
    out["missing"] = sorted(PLANTED[k] for k in PLANTED if k not in seen)
    return out


def blocking_drift(findings: list[dict]) -> list[dict]:
    """Blocking findings of a ``maintain check`` once the Standing Findings and the recurring
    movements are set aside."""
    from choam_nrr.lifecycle import blocking

    return [
        f
        for f in blocking(findings)
        if finding_key(f) not in STANDING and finding_key(f) not in RECURRING and not _name_only(f)
    ]


def _withhold(node):
    if isinstance(node, dict):
        ident, cols = node.get("identifier"), node.get("columns")
        if ident in SNAPSHOT_POLICY_PII and isinstance(cols, list):
            for col in cols:
                if isinstance(col, dict) and col.get("name") in SNAPSHOT_POLICY_PII[ident]:
                    for key in VALUE_FIELDS:
                        if key in col:
                            col[key] = None
                    col["pii_policy"] = "withheld"
        for value in node.values():
            _withhold(value)
    elif isinstance(node, list):
        for value in node:
            _withhold(value)
    return node


def sanitize_snapshot(root: Path) -> Path:
    path = Path(root) / ".dex" / "snapshot.json"
    snap = _withhold(json.loads(path.read_text()))
    path.write_text(json.dumps(snap, indent=2, ensure_ascii=False) + "\n")
    return path


def baseline(root: Path, warehouse: Path | None = None) -> dict[str, dict]:
    """Measure the built warehouse and pin it as the drift baseline; then hold it to itself."""
    root = Path(root).resolve()
    envelopes = {
        "map": dex.run(root, "explore", "map", "--full", warehouse=warehouse),
        "relationships": dex.run(
            root, "explore", "relationships", "--verify", "--use-project", warehouse=warehouse
        ),
        "snapshot": dex.run(root, "maintain", "snapshot", warehouse=warehouse),
    }
    sanitize_snapshot(root)
    envelopes["check"] = dex.run(root, "maintain", "check", warehouse=warehouse)
    envelopes["verify"] = dex.run(root, "maintain", "verify", warehouse=warehouse)
    return envelopes


def land(
    source_root: Path, tree: Path, baseline_warehouse: Path, month: str = MONTH
) -> tuple[dict, Path]:
    """Copy the generated sources at ``source_root`` to ``tree`` and append ``month`` with its
    planted drift; then load it over a copy of the baseline warehouse, as the November load
    lands in production: raw tables replaced, models as last built. The copy is
    ``tree/warehouse/analytics.duckdb``, named like the baseline's so identifiers match."""
    from choam_nrr.generator.drift import apply_drift

    source_root, tree = Path(source_root).resolve(), Path(tree).resolve()
    if tree.exists():
        shutil.rmtree(tree)
    for rel in ("raw", "seeds"):
        shutil.copytree(source_root / rel, tree / rel)
    fixtures = tree / "tests" / "fixtures"
    fixtures.mkdir(parents=True)
    shutil.copy2(source_root / "tests" / "fixtures" / "truth.json", fixtures / "truth.json")
    manifest = apply_drift(tree, month)
    db = tree / "warehouse" / "analytics.duckdb"
    db.parent.mkdir(parents=True)
    shutil.copy2(baseline_warehouse, db)
    load(tree, str(db))
    return manifest, db


def check(root: Path, warehouse: Path | None = None) -> tuple[dict, dict]:
    """``dex maintain check`` against the committed baseline, and its classification."""
    envelope = dex.run(Path(root).resolve(), "maintain", "check", warehouse=warehouse)
    return envelope, classify(envelope["data"].get("findings", []))


def reconcile(root: Path, warehouse: Path | None = None) -> dict:
    return dex.run(Path(root).resolve(), "maintain", "reconcile", warehouse=warehouse)


def save(envelope: dict, path: Path, root: Path, aliases: dict[str, str] | None = None) -> Path:
    """Write ``envelope`` as committed evidence: machine-local paths shortened (``aliases``
    first, then ``root`` to repo-relative), the policy's personal-data columns withheld."""
    root = Path(root).resolve()
    swaps = dict(aliases or {})
    for spelling in {str(root), str(root.resolve())}:
        swaps[spelling + "/"] = ""
        swaps[spelling] = "."
    text = json.dumps(envelope, ensure_ascii=False)
    for old in sorted(swaps, key=len, reverse=True):
        text = text.replace(old, swaps[old])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_withhold(json.loads(text)), indent=2, ensure_ascii=False) + "\n")
    return path


# A usage month closes at the end of this day of the next month (#19, locked on #1); the models
# write it as a literal (stg_usage_daily), and this reads it to say which months had closed.
USAGE_CLOSE_DAY = 7


def _monthly(db: Path) -> dict[str, dict]:
    """Governed ARR and NRR per calendar month of a built warehouse, exact."""
    import duckdb

    with duckdb.connect(str(db), read_only=True) as con:
        rows = con.execute(
            """
            select strftime(a.month_end, '%Y-%m'), a.arr, a.arr_reported, n.base, n.retained
            from (select month_end, sum(arr) as arr, sum(arr_reported) as arr_reported
                  from main.fct_arr_monthly group by month_end) as a
            left join (select month_end, sum(eligible_base_arr) as base,
                              sum(retained_arr) as retained
                       from main.fct_nrr_account_month group by month_end) as n
                using (month_end)
            order by 1
            """
        ).fetchall()
    return {
        m: {"arr": str(arr), "arr_reported": str(rep), "base": str(base), "retained": str(ret)}
        for m, arr, rep, base, ret in rows
    }


def closed_months(baseline_db: Path, landed_db: Path, month: str = MONTH) -> dict:
    """Hold every month that had closed before ``month`` landed to the baseline, to the cent.

    Month M closes at the end of day ``USAGE_CLOSE_DAY`` of M+1, so when ``month`` lands (its
    first day) the month before it is still open: it may take its own on-time late rows. Every
    earlier month is closed and must read exactly as the baseline warehouse does.
    """
    from datetime import date, timedelta

    landed_on = date.fromisoformat(f"{month}-01")
    before, after = _monthly(baseline_db), _monthly(landed_db)

    def closes(label: str) -> date:
        y, m = (int(p) for p in label.split("-"))
        return date(y + (m == 12), m % 12 + 1, 1) + timedelta(days=USAGE_CLOSE_DAY)

    closed = [m for m in before if closes(m) <= landed_on]
    still_open = [m for m in before if closes(m) > landed_on]
    moved = [m for m in closed if before[m] != after.get(m)]
    return {
        "closed": [closed[0], closed[-1]] if closed else [],
        "moved": moved,
        "unchanged": not moved,
        "open_at_landing": {
            m: {"baseline": before[m], "reviewed": after.get(m)} for m in still_open
        },
    }


# The reviewed seeds finance's review of a drift month writes (generator.drift.apply_reviews).
REVIEWED_SEEDS = ("plan_catalog", "reviewed_parent_companies", "reviewed_acquisitions")


def resolve(
    root: Path,
    tree: Path,
    nov_db: Path,
    work: Path,
    month: str = MONTH,
    acquired_at: str | None = None,
) -> dict:
    """Close the escalated decisions (#13) on a landed month, as the worked example tells it.

    1. **As landed**: the project builds the month before anyone reviews it. The locked rules
       (#19) already apply: a closed month is frozen, so September's re-delivery moves nothing.
       The unreviewed re-parents keep the locked spine rule and restate history, and both
       coverage contracts warn.
    2. **Reviewed**: finance's review lands in the seeds (``apply_reviews``): the Agent-seat
       prices catalogued as seats, the re-parents reviewed as acquisitions dated
       ``acquired_at`` (default 1 November 2026). The project builds again.

    Each build runs in its own workspace pointed at ``nov_db`` (``work/landed``,
    ``work/reviewed``): Dex refuses a build whose config and profile disagree.
    """
    from choam_nrr.build import build, workspace
    from choam_nrr.generator.drift import ACQUIRED_AT, apply_reviews

    root, tree, work = Path(root).resolve(), Path(tree).resolve(), Path(work).resolve()
    landed = build(workspace(root, work / "landed", nov_db), str(nov_db), load_raw=False)
    reviews = apply_reviews(tree, month, acquired_at or ACQUIRED_AT)
    reviewed_ws = workspace(root, work / "reviewed", nov_db)
    for name in REVIEWED_SEEDS:
        shutil.copy2(tree / "seeds" / f"{name}.csv", reviewed_ws / "seeds" / f"{name}.csv")
    reviewed = build(reviewed_ws, str(nov_db), load_raw=False)
    return {
        "landed": landed,
        "reviews": reviews,
        "reviewed": reviewed,
        "workspace": reviewed_ws,
    }


def run(
    root: Path,
    month: str = MONTH,
    tree: Path | str | None = None,
    warehouse: str | None = None,
    resolve_decisions: bool = False,
) -> dict:
    """``choam-nrr drift``: land ``month`` over a copy of the built warehouse, hold
    ``dex maintain check`` to the committed baseline and store ``dex maintain reconcile``'s
    proposals. ``summary.held`` is true when every planted drift was reported and every
    finding has a cause. With ``resolve_decisions`` (``--resolve``), it then builds the month
    as landed and again after finance's review (``resolve``): held also needs the reviewed build
    to warn on nothing but the Standing Violation and the closed headline month to read exactly
    as the baseline warehouse does."""
    from choam_nrr.lifecycle import now, write_record
    from choam_nrr.load import warehouse_path

    root = Path(root).resolve()
    if not (root / ".dex" / "snapshot.json").exists():
        raise FileNotFoundError("no committed .dex/snapshot.json: take the baseline first")
    base_db = warehouse_path(root, warehouse)
    if not base_db.exists():
        raise FileNotFoundError(f"no warehouse at {base_db}; run `choam-nrr build` first")
    tree = Path(tree) if tree else Path(".data") / f"drift-{month}"
    tree = tree if tree.is_absolute() else root / tree
    manifest, db = land(root, tree, base_db, month)
    envelope, classified = check(root, db)
    proposals = reconcile(root, db)["data"]

    def rel(path: Path) -> str:
        return str(path.relative_to(root)) if path.is_relative_to(root) else str(path)

    summary = {
        "month": month,
        "warehouse": rel(db),
        "findings": len(envelope["data"].get("findings", [])),
        "planted_reported": sorted({v["drift"] for v in classified["planted"].values()}),
        "missing": classified["missing"],
        "unexplained": classified["unexplained"],
        "consequences": sorted(classified["consequences"]),
        "recurring": sorted(classified["recurring"]),
        "standing": sorted(classified["standing"]),
        "reconcile": {
            k: proposals.get(k) for k in ("plan_id", "mechanical_count", "advisory_count")
        },
        "held": not classified["missing"] and not classified["unexplained"],
    }
    record = {
        "checked_at": now(),
        "manifest": manifest,
        "classified": classified,
        "summary": summary,
    }
    if resolve_decisions:
        from choam_nrr.build import headline

        resolved = resolve(root, tree, db, tree / "workspaces", month)

        def brief(built: dict) -> dict:
            return {
                "success": built["success"],
                "coverage_warnings": built["other_warnings"],
                "headline": built.get("headline"),
            }

        closed = closed_months(base_db, db, month)
        summary["resolution"] = {
            "reviews": resolved["reviews"],
            "landed": brief(resolved["landed"]),
            "reviewed": brief(resolved["reviewed"]),
            "baseline_headline": headline(base_db),
            "closed_months": closed,
        }
        summary["held"] = (
            summary["held"]
            and resolved["reviewed"]["success"]
            and not resolved["reviewed"]["other_warnings"]
            and closed["unchanged"]
        )
    write_record(root, "drift", record)
    return record


# ---------------------------------------------------------------- table view ---------------

_HEADLINE_ROWS = (
    ("NRR", "nrr", "pct"),
    ("NRR, committed only", "nrr_committed", "pct"),
    ("GRR", "grr", "pct"),
    ("NRR, naive billing-only calculation", "nrr_naive", "pct"),
    ("Logo retention", "logo_retention", "pct"),
    ("Parents in the NRR base", "eligible_parents", "int"),
    ("Paying parent accounts", "parent_accounts", "int"),
    ("ARR", "arr", "usd"),
    ("ARR (reported currency)", "arr_reported_currency", "usd"),
)


def _cell(kind: str, value) -> str:
    if value is None:
        return "-"
    if kind == "pct":
        return f"{float(value) * 100:.1f}%"
    if kind == "usd":
        return f"${float(value):,.2f}"
    return str(value)


def _grid(title: str, header: list[str], rows: list[list[str]], numeric: bool = True) -> list[str]:
    widths = [max(len(r[i]) for r in [header, *rows]) for i in range(len(header))]

    def line(values: list[str]) -> str:
        first = values[0].ljust(widths[0])
        rest = (v.rjust(w) if numeric else v.ljust(w) for v, w in zip(values[1:], widths[1:]))
        return "  ".join([first, *rest]).rstrip()

    return ["", title, line(header), "  ".join("-" * w for w in widths), *map(line, rows)]


def render_summary(summary: dict) -> str:
    """The human view of a ``run`` summary: what Dex found, then (``--resolve``) the last
    month before and after the reviews, and whether the closed months held."""
    none = "none"
    rec = summary["reconcile"]
    out = [f"choam-nrr drift: {summary['month']} lands over the accepted baseline"]
    out += _grid(
        "What Dex found",
        ["Item", "Value"],
        [
            ["Findings", str(summary["findings"])],
            ["Planted drifts reported", ", ".join(summary["planted_reported"]) or none],
            ["Planted drifts missed", ", ".join(summary["missing"]) or none],
            ["Unexplained findings", ", ".join(summary["unexplained"]) or none],
            ["Known consequences", str(len(summary["consequences"]))],
            ["Recurring, set aside", str(len(summary["recurring"]))],
            ["Standing, set aside", str(len(summary["standing"]))],
            [
                "Reconcile proposals",
                (
                    f"{rec.get('mechanical_count') or 0} mechanical, "
                    f"{rec.get('advisory_count') or 0} advisory"
                ),
            ],
        ],
        numeric=False,
    )
    res = summary.get("resolution")
    if res is None:
        out += [
            "",
            "Add --resolve to build the month as landed and again after finance's review.",
        ]
    else:
        published, landed, reviewed = (
            res["baseline_headline"],
            res["landed"]["headline"] or {},
            res["reviewed"]["headline"] or {},
        )
        rows = [
            [label, *(_cell(kind, h.get(key)) for h in (published, landed, reviewed))]
            for label, key, kind in _HEADLINE_ROWS
        ]
        rows.append(
            [
                "Build warnings (besides Standing Violations)",
                "-",
                str(len(res["landed"]["coverage_warnings"])),
                str(len(res["reviewed"]["coverage_warnings"])),
            ]
        )
        out += _grid(
            f"{published.get('month')}, before and after finance's review",
            ["Metric", "Published", "As landed", "Reviewed"],
            rows,
        )
        closed = res["closed_months"]
        span = "..".join(closed["closed"]) or none
        if closed["unchanged"]:
            out += ["", f"Closed months {span}: unchanged, to the cent."]
        else:
            out += ["", f"Closed months {span}: MOVED: {', '.join(closed['moved'])}."]
        for month, arr in closed.get("open_at_landing", {}).items():
            before, after = Decimal(arr["baseline"]["arr"]), Decimal(arr["reviewed"]["arr"])
            out += [
                f"{month} was still open when {summary['month']} landed, so it took its own late",
                (
                    f"rows: ARR {_cell('usd', before)} -> {_cell('usd', after)} "
                    f"({'+' if after >= before else '-'}${abs(after - before):,.2f})."
                ),
            ]
    out += [
        "",
        (f"Held: {'yes' if summary['held'] else 'NO'}. The full record: --format json."),
    ]
    return "\n".join(out)
