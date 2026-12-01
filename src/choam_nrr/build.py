"""``choam-nrr build``: load the raw sources and build the governed dbt project through Dex.

1. ``choam-nrr load``: raw/ and the reviewed seeds into the DuckDB warehouse, as found;
2. ``dex transform build --target dev --verify``: seeds, models and data tests (``dbt build``),
   then Dex's verification of the built nodes (row population, grain, joins, warned tests).

The models were authored through ``dex transform plan`` / ``apply`` (docs/requests/002-008);
this command only rebuilds them, for people, for the recipes and for the tests.

The summary keeps the data tests' outcome: a failing test, or a verification finding of high or
critical severity, fails the command; the Standing Violation (unmapped reseller names) is
reported with its count while it only warns. ``.data/build.json`` records the summary with the
source revision and code digest the recipes cite; ``.data/dex-build.json`` keeps Dex's envelope.
"""

from __future__ import annotations

import json
import shutil
from decimal import Decimal
from pathlib import Path

import duckdb

from choam_nrr import dex, lifecycle
from choam_nrr.load import load, warehouse_path

# What a copy of the dbt project needs (``workspace``); everything else stays behind.
PROJECT_FILES = ("dbt_project.yml", "profiles.yml")
PROJECT_DIRS = ("models", "macros", "seeds", "data_tests")
STANDING_VIOLATIONS = ("assert_unmapped_reseller_names",)


def workspace(root: Path, dest: Path, warehouse: Path) -> Path:
    """Copy the dbt project to ``dest`` with a ``.dex/config.yml`` pointed at ``warehouse``.

    Builds and Dex sessions in the copy leave the repository's ``target/`` and ``.dex/`` alone.
    """
    root, dest = Path(root).resolve(), Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for name in PROJECT_FILES:
        shutil.copy2(root / name, dest / name)
    for name in PROJECT_DIRS:
        shutil.copytree(root / name, dest / name, dirs_exist_ok=True)
    (dest / ".dex").mkdir(exist_ok=True)
    config = (root / ".dex" / "config.yml").read_text()
    config = config.replace("path: warehouse/analytics.duckdb", f"path: {warehouse}")
    (dest / ".dex" / "config.yml").write_text(config)
    return dest


def _run_results(root: Path, envelope: dict) -> list[dict]:
    artifacts = envelope.get("data", {}).get("artifact_directory")
    path = (root / artifacts / "run_results.json") if artifacts else None
    return json.loads(path.read_text())["results"] if path and path.exists() else []


def build(
    root: Path,
    warehouse: str | None = None,
    *,
    raw_root: Path | None = None,
    load_raw: bool = True,
) -> dict:
    """Load ``raw_root`` (default ``root``) and build the project at ``root`` through Dex."""
    root = Path(root).resolve()
    raw_root = Path(raw_root or root).resolve()
    db = warehouse_path(root, warehouse)
    if load_raw:
        load(raw_root, str(db))
    elif not db.exists():
        raise FileNotFoundError(f"no warehouse at {db}; run `choam-nrr load` first")

    envelope = dex.run(
        root, "transform", "build", "--target", "dev", "--verify", warehouse=db, check=False
    )
    data = envelope.get("data", {})
    statuses: dict[str, int] = {}
    failed, warned = [], {}
    by_name = {node["unique_id"]: node for node in _run_results(root, envelope)}
    for node in data.get("nodes") or by_name.values():
        status = node["status"]
        statuses[status] = statuses.get(status, 0) + 1
        name = node["unique_id"].split(".")[-1]
        if status in ("error", "fail", "skipped", "runtime error"):
            failed.append(name)
        elif status == "warn":
            warned[name] = int(by_name.get(node["unique_id"], node).get("failures") or 0)
    verification = data.get("verification") or {}
    findings = verification.get("findings", [])
    blocking = lifecycle.blocking(findings)
    ok = (
        envelope.get("status") == "ok"
        and data.get("success") is True
        and verification.get("ran") is True
    )
    summary = {
        "warehouse": str(db),
        "success": ok and not failed and not blocking,
        "outcome": data.get("outcome"),
        "nodes": dict(sorted(statuses.items())),
        "failed": sorted(failed),
        "standing_violations": {k: v for k, v in warned.items() if k in STANDING_VIOLATIONS},
        "other_warnings": {k: v for k, v in warned.items() if k not in STANDING_VIOLATIONS},
        "verification": {
            "ran": verification.get("ran") is True,
            "by_severity": dict(
                sorted(
                    {
                        s: sum(1 for f in findings if f.get("severity") == s)
                        for s in {f.get("severity") for f in findings}
                    }.items()
                )
            ),
            "findings": [
                {k: f.get(k) for k in ("axis", "code", "identifier", "severity")} for f in findings
            ],
            "blocking": [
                {k: f.get(k) for k in ("code", "identifier", "severity", "detail")}
                for f in blocking
            ],
        },
    }
    if envelope.get("status") != "ok" or not data.get("success"):
        summary["error"] = envelope.get("reason") or envelope.get("errors") or data.get("notes")
    if summary["success"]:
        summary["headline"] = headline(db)
    record = {
        "built_at": lifecycle.now(),
        "code_digest": lifecycle.code_digest(root),
        "source_revision": lifecycle.source_revision(raw_root),
        "calendar": calendar(db) if summary["success"] else None,
        "summary": summary,
    }
    lifecycle.write_record(root, "build", record)
    lifecycle.write_record(root, "dex-build", envelope)
    return summary


def calendar(db: Path) -> dict:
    """First and last month of the governed calendar (the last is the latest complete month)."""
    with duckdb.connect(str(db), read_only=True) as con:
        first, last = con.execute(
            "select strftime(min(month_end), '%Y-%m'), strftime(max(month_end), '%Y-%m') "
            "from main.int_month_ends"
        ).fetchone()
    return {"first_month": first, "last_month": last}


def _ratio(num, den) -> float | None:
    return None if not den else round(float(Decimal(num) / Decimal(den)), 6)


def headline(db: Path) -> dict:
    """The last calendar month's governed and naive numbers, read back from the marts."""
    with duckdb.connect(str(db), read_only=True) as con:
        month, base, retained, capped, base_c, retained_c, eligible, retained_n = con.execute(
            """
            select strftime(month_end, '%Y-%m'), sum(eligible_base_arr), sum(retained_arr),
                   sum(capped_arr), sum(eligible_base_arr_committed),
                   sum(retained_arr_committed), count(*) filter (where is_eligible),
                   count(*) filter (where is_retained)
            from main.fct_nrr_account_month
            where month_end = (select max(month_end) from main.fct_nrr_account_month)
            group by 1
            """
        ).fetchone()
        arr, arr_reported, parents = con.execute(
            """
            select sum(arr), sum(arr_reported), count(*) filter (where is_active)
            from main.fct_arr_monthly
            where month_end = (select max(month_end) from main.fct_arr_monthly)
            """
        ).fetchone()
        naive_base, naive_cur = con.execute(
            """
            select sum(naive_base_arr), sum(naive_retained_arr) from main.fct_arr_naive_monthly
            where month_end = (select max(month_end) from main.fct_arr_naive_monthly)
            """
        ).fetchone()
    return {
        "month": month,
        "nrr": _ratio(retained, base),
        "nrr_committed": _ratio(retained_c, base_c),
        "grr": _ratio(capped, base),
        "nrr_naive": _ratio(naive_cur, naive_base),
        "logo_retention": _ratio(retained_n, eligible),
        "eligible_parents": eligible,
        "parent_accounts": parents,
        "arr": str(arr),
        "arr_reported_currency": str(arr_reported),
    }
