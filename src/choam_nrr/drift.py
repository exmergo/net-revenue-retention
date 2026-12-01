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
}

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


def run(
    root: Path, month: str = MONTH, tree: Path | str | None = None, warehouse: str | None = None
) -> dict:
    """``choam-nrr drift``: land ``month`` over a copy of the built warehouse, hold
    ``dex maintain check`` to the committed baseline and store ``dex maintain reconcile``'s
    proposals. ``summary.held`` is true when every planted drift was reported and every
    finding has a cause."""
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
    write_record(root, "drift", record)
    return record
