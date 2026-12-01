"""``choam-nrr build``: build the governed dbt project into the DuckDB warehouse.

Runs ``dbt build`` (seeds, models, data tests) in a subprocess against the ``dev`` profile, which reads
the warehouse path from ``$CHOAM_NRR_WAREHOUSE``, then reads the headline month back from the
marts. The models themselves were authored through ``dex transform plan`` / ``apply``
(docs/requests/002-008); this command only rebuilds them, for people and for the tests.

The data tests' outcome is part of the summary: a failing test fails the command, and the
Standing Violation (unmapped reseller names) is reported with its count while it only warns.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import duckdb

from choam_nrr.load import warehouse_path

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


def _dbt() -> str:
    exe = Path(sys.executable).with_name("dbt")
    return str(exe) if exe.exists() else (shutil.which("dbt") or "dbt")


def build(root: Path, warehouse: str | None = None) -> dict:
    """Run ``dbt build`` for the project at ``root``; return the summary (see ``main``)."""
    root = Path(root).resolve()
    db = warehouse_path(root, warehouse)
    if not db.exists():
        raise FileNotFoundError(f"no warehouse at {db}; run `choam-nrr load` first")
    target = root / "target"
    cmd = [
        _dbt(),
        "build",
        "--project-dir",
        str(root),
        "--profiles-dir",
        str(root),
        "--target-path",
        str(target),
        "--log-path",
        str(root / "logs"),
    ]
    env = dict(os.environ, CHOAM_NRR_WAREHOUSE=str(db), DBT_SEND_ANONYMOUS_USAGE_STATS="false")
    proc = subprocess.run(cmd, check=False, cwd=root, env=env, capture_output=True, text=True)
    statuses: dict[str, int] = {}
    failed, warned = [], {}
    results_file = target / "run_results.json"
    results = json.loads(results_file.read_text())["results"] if results_file.exists() else []
    for node in results:
        status = node["status"]
        statuses[status] = statuses.get(status, 0) + 1
        name = node["unique_id"].split(".")[-1]
        if status in ("error", "fail", "skipped"):
            failed.append(name)
        elif status == "warn":
            warned[name] = int(node.get("failures") or 0)
    summary = {
        "warehouse": str(db),
        "success": proc.returncode == 0 and not failed,
        "nodes": dict(sorted(statuses.items())),
        "failed": sorted(failed),
        "standing_violations": {k: v for k, v in warned.items() if k in STANDING_VIOLATIONS},
        "other_warnings": {k: v for k, v in warned.items() if k not in STANDING_VIOLATIONS},
    }
    if proc.returncode != 0 and not failed:
        summary["error"] = (proc.stdout + proc.stderr)[-2000:]
    if summary["success"]:
        summary["headline"] = headline(db)
    return summary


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
