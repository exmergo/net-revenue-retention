"""Build and check records: what was built, from which sources and code, and whether it held.

``choam-nrr build`` writes ``.data/build.json`` and ``choam-nrr check`` writes
``.data/check.json`` (both local, git-ignored). A recipe answers only when both records match
the current code (``code_digest``) and each other; every recipe envelope carries their
provenance (source revision, code digest, build and check times).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import choam_nrr
from choam_nrr import dex
from choam_nrr.load import warehouse_path

BLOCKING_SEVERITIES = ("high", "critical", "error")

# What defines the numbers: the dbt project, the Dex config, the lockfile and this package.
DIGEST_FILES = ("pyproject.toml", "uv.lock", "dbt_project.yml", "profiles.yml", ".dex/config.yml")
DIGEST_DIRS = ("models", "macros", "seeds", "data_tests")


def now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def records_dir(root: Path) -> Path:
    return Path(root).resolve() / ".data"


def read_record(root: Path, name: str) -> dict | None:
    path = records_dir(root) / f"{name}.json"
    return json.loads(path.read_text()) if path.exists() else None


def write_record(root: Path, name: str, record: dict) -> None:
    path = records_dir(root) / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True, default=str) + "\n")


def _hash_tree(digest, base: Path, paths) -> None:
    for path in sorted(paths):
        if path.is_file() and "__pycache__" not in path.parts:
            digest.update(str(path.relative_to(base)).encode())
            digest.update(b"\0")
            digest.update(path.read_bytes())
            digest.update(b"\0")


def code_digest(root: Path) -> str:
    """sha256 over the project files that define the numbers, plus this package's source."""
    root = Path(root).resolve()
    digest = hashlib.sha256()
    _hash_tree(digest, root, [root / name for name in DIGEST_FILES])
    for folder in DIGEST_DIRS:
        _hash_tree(digest, root, (root / folder).rglob("*"))
    package = Path(choam_nrr.__file__).resolve().parent
    _hash_tree(digest, package.parent, package.rglob("*.py"))
    return "sha256:" + digest.hexdigest()


def source_revision(raw_root: Path) -> dict:
    """The raw sources a build loaded: a content hash, and the git commit when they are committed
    unchanged (``None`` outside a repository or with local edits under raw/ or seeds/)."""
    raw_root = Path(raw_root).resolve()
    digest = hashlib.sha256()
    _hash_tree(digest, raw_root, (raw_root / "raw").rglob("*"))
    _hash_tree(digest, raw_root, (raw_root / "seeds").glob("*.csv"))
    commit = None
    try:
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--", "raw", "seeds"],
            cwd=raw_root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if not dirty:
            commit = (
                subprocess.run(
                    ["git", "log", "-1", "--format=%H", "--", "raw", "seeds"],
                    cwd=raw_root,
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout.strip()
                or None
            )
    except (OSError, subprocess.CalledProcessError):
        commit = None
    return {"raw_sha256": "sha256:" + digest.hexdigest(), "git_commit": commit}


def blocking(findings: list[dict]) -> list[dict]:
    return [f for f in findings if f.get("severity") in BLOCKING_SEVERITIES]


def _summarize_findings(findings: list[dict]) -> dict:
    by_severity: dict[str, int] = {}
    for f in findings:
        by_severity[f.get("severity", "unknown")] = by_severity.get(f.get("severity"), 0) + 1
    return {
        "count": len(findings),
        "by_severity": dict(sorted(by_severity.items())),
        "findings": [
            {k: f.get(k) for k in ("axis", "code", "identifier", "severity")} for f in findings
        ],
        "blocking": [
            {k: f.get(k) for k in ("axis", "code", "identifier", "severity", "detail")}
            for f in blocking(findings)
        ],
    }


def check(root: Path, warehouse: str | None = None) -> dict:
    """``choam-nrr check``: hold the current build to Dex before any recipe answers.

    1. the build record matches this code (``code_digest``) and succeeded;
    2. ``dex maintain verify``: the project is correct against its warehouse (no high or
       critical finding);
    3. every metric of the semantic layer answers through ``dex explore semantic query``;
    4. with a committed ``.dex/snapshot.json`` (Phase 5, #6), ``dex maintain check``: no
       blocking drift against the accepted baseline, the Standing Findings and the recurring
       join movements of ``choam_nrr.drift`` set aside (each is listed with its reason).
    """
    root = Path(root).resolve()
    db = warehouse_path(root, warehouse)
    built = read_record(root, "build")
    digest = code_digest(root)
    problems = []
    if not built:
        raise FileNotFoundError("no build record; run `choam-nrr build` first")
    if built.get("code_digest") != digest:
        problems.append("the code changed since the last build; run `choam-nrr build`")
    if not built.get("summary", {}).get("success") or not built.get("calendar"):
        record = {
            "checked_at": now(),
            "code_digest": digest,
            "build_built_at": built.get("built_at"),
            "warehouse": str(db),
            "success": False,
            "problems": [*problems, "the last build did not succeed; fix it and rebuild"],
        }
        write_record(root, "check", record)
        return record

    verify = dex.run(root, "maintain", "verify", warehouse=db)
    verified = _summarize_findings(verify["data"].get("findings", []))
    if verified["blocking"]:
        problems.append("dex maintain verify reported blocking findings")

    catalog = dex.run(root, "explore", "semantic", "list", warehouse=db)
    metrics = sorted(m["name"] for m in catalog["data"]["metrics"])
    last = built["calendar"]["last_month"]
    where = f"{{{{ TimeDimension('metric_time', 'month') }}}} = '{last}-01'"
    answered = dex.rows(
        dex.run(
            root,
            "explore",
            "semantic",
            "query",
            ",".join(metrics),
            "--group-by",
            "metric_time__month",
            "--where",
            where,
            warehouse=db,
        )
    )
    missing = [m for m in metrics if not answered or m not in answered[0]]
    if len(answered) != 1 or missing:
        problems.append(f"semantic smoke query did not answer: {missing or answered}")

    drift = {"ran": False, "reason": "no committed .dex/snapshot.json (Phase 5, #6)"}
    if (root / ".dex" / "snapshot.json").exists():
        from choam_nrr import drift as drift_mod

        result = dex.run(root, "maintain", "check", warehouse=db)
        found = result["data"].get("findings", [])
        drift = {"ran": True, **_summarize_findings(found)}
        drift["blocking"] = [
            {k: f.get(k) for k in ("axis", "code", "identifier", "severity", "detail")}
            for f in drift_mod.blocking_drift(found)
        ]
        classified = drift_mod.classify(found)
        drift["standing"] = sorted(classified["standing"])
        drift["recurring"] = sorted(classified["recurring"])
        if drift["blocking"]:
            problems.append("dex maintain check reported blocking drift")

    record = {
        "checked_at": now(),
        "code_digest": digest,
        "build_built_at": built.get("built_at"),
        "warehouse": str(db),
        "success": not problems,
        "problems": problems,
        "verify": verified,
        "metrics_tested": metrics,
        "drift": drift,
    }
    write_record(root, "check", record)
    return record


def readiness(root: Path) -> dict:
    """Whether recipes may answer: a successful build and a passing check of the current code."""
    root = Path(root).resolve()
    built, checked = read_record(root, "build"), read_record(root, "check")
    digest = code_digest(root)
    reasons = []
    if not built:
        reasons.append("no build: run `choam-nrr build`")
    else:
        if not built.get("summary", {}).get("success"):
            reasons.append("the last build failed: see `choam-nrr question status`")
        if built.get("code_digest") != digest:
            reasons.append("the code changed since the last build: run `choam-nrr build`")
    if not checked:
        reasons.append("no check: run `choam-nrr check`")
    elif built:
        if checked.get("build_built_at") != built.get("built_at"):
            reasons.append("the last build was not checked: run `choam-nrr check`")
        if checked.get("code_digest") != digest:
            reasons.append("the code changed since the last check: run `choam-nrr check`")
        if not checked.get("success"):
            reasons.append("the last check failed: see `choam-nrr question status`")
    return {
        "ready": not reasons,
        "reasons": reasons,
        "code_digest": digest,
        "build": built,
        "check": checked,
    }
