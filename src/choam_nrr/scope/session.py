"""``choam-nrr scope``: replay the Phase 2 Dex session and save its envelopes.

The session runs the ``dex`` CLI in a scratch workspace (a copy of ``.dex/config.yml`` pointed at
the warehouse, plus the dbt project file), so every run starts from an empty exploration cache
and writes the same envelopes. Each envelope is saved as ``.dex/review/NN-<step>.json`` exactly
as Dex returned it, with three edits only:

* machine-local paths are shortened to repo-relative ones;
* columns that hold person names but are not flagged by Dex (``POLICY_PII``) lose their value
  fields (``min_value``, ``max_value``, ``value_domain``), marked ``"pii_policy": "withheld"``;
* nothing else: statuses, notes and warnings are kept as returned.

``scope-manifest.json`` records the command of every envelope and, for each query, which probe
each statement answers. The measured tables in ``docs/data-quality.md`` are rendered from the
envelopes, between markers, so the doc cannot drift from the evidence.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from choam_nrr.load import warehouse_path
from choam_nrr.scope.probes import GROUPS, ProbeGroup

FIRST_NUMBER = 3  # Phase 1 saved 01-connect.json and 02-inventory.json
CATALOG = "analytics"

# Person names and mailboxes Dex's detector does not flag; treated as PII by policy (#3).
POLICY_PII: dict[str, tuple[str, ...]] = {
    f"{CATALOG}.raw.hubspot_owners": ("First Name", "Last Name"),
    f"{CATALOG}.raw.hubspot_companies": ("Company owner",),
    f"{CATALOG}.raw.hubspot_deals": ("Deal owner",),
    f"{CATALOG}.raw.design_partner_agreements": ("Champion",),
    # Role mailboxes of the reviewers; Dex does not flag them as email.
    f"{CATALOG}.seeds.account_overrides": ("reviewed_by",),
}
VALUE_FIELDS = ("min_value", "max_value", "value_domain")

PROFILE_BATCHES: dict[str, tuple[str, ...]] = {
    "stripe": tuple(
        f"raw.stripe_{t}"
        for t in (
            "customers",
            "prices",
            "coupons",
            "subscriptions",
            "subscription_items",
            "invoices",
            "invoice_lines",
            "credit_notes",
        )
    ),
    "hubspot": ("raw.hubspot_companies", "raw.hubspot_deals", "raw.hubspot_owners"),
    "resellers": ("raw.reseller_fremen", "raw.reseller_guild", "raw.reseller_spacing"),
    "usage-fx-partners": ("raw.usage_daily", "raw.fx_rates", "raw.design_partner_agreements"),
    "seeds": ("seeds.account_overrides", "seeds.plan_catalog"),
}

MARK_BEGIN = "<!-- choam-nrr scope: measured tables begin (generated, do not edit) -->"
MARK_END = "<!-- choam-nrr scope: measured tables end -->"

TS = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)?")


@dataclass
class Step:
    stem: str
    argv: list[str]
    group: ProbeGroup | None = None
    envelope: dict = field(default_factory=dict)


def steps() -> list[Step]:
    out = [
        Step("connect", ["connect", "test"]),
        Step("inventory", ["explore", "inventory", "--rank", "--all"]),
        Step("map", ["explore", "map", "--detail"]),
    ]
    for name, tables in PROFILE_BATCHES.items():
        qualified = [f"{CATALOG}.{t}" for t in tables]
        out.append(Step(f"profile-{name}", ["explore", "profile", *qualified, "--columns", "all"]))
    out.append(
        Step("relationships", ["explore", "relationships", "--verify", "--infer-by-overlap"])
    )
    for g in GROUPS:
        out.append(Step(f"probe-{g.slug}", ["explore", "query", *[p.sql for p in g.probes]], g))
    for i, s in enumerate(out):
        s.stem = f"{FIRST_NUMBER + i:02d}-{s.stem}"
    return out


def dex_executable() -> str:
    beside = Path(sys.executable).with_name("dex")
    if beside.exists():
        return str(beside)
    found = shutil.which("dex")
    if not found:
        raise FileNotFoundError("dex is not installed; run `uv sync` (exmergo-dex-core)")
    return found


def _workspace(root: Path, warehouse: Path, into: Path) -> None:
    (into / ".dex").mkdir(parents=True)
    (into / ".dex" / "config.yml").write_text(
        "connector: duckdb\n"
        "duckdb:\n"
        f"  path: {json.dumps(str(warehouse))}\n"
        "dbt_project_dir: .\n"
        "dbt_target: dev\n"
        "semantic:\n"
        "  vendor: dbt\n"
        "  deployment: local\n"
        "cache:\n"
        "  backend: filesystem\n"
    )
    for name in ("dbt_project.yml", "profiles.yml"):
        if (root / name).exists():
            shutil.copy(root / name, into / name)


def _shorten(text: str, workspace: Path, warehouse: Path) -> str:
    """Repo-relative paths; the longest spelling first (macOS /private/var aliases /var)."""
    swaps = [(str(p), "warehouse/analytics.duckdb") for p in (warehouse, warehouse.resolve())]
    for ws in (str(workspace), str(workspace.resolve())):
        swaps += [(ws + "/", ""), (ws, ".")]
    for old, new in sorted(set(swaps), key=lambda s: -len(s[0])):
        text = text.replace(old, new)
    return text


def withhold_policy_pii(node):
    """Drop value fields of the POLICY_PII columns wherever a profile lists them."""
    if isinstance(node, dict):
        ident = node.get("identifier")
        cols = node.get("columns")
        if ident in POLICY_PII and isinstance(cols, list):
            for col in cols:
                if isinstance(col, dict) and col.get("name") in POLICY_PII[ident]:
                    for key in VALUE_FIELDS:
                        if key in col:
                            col[key] = None
                    col["pii_policy"] = "withheld"
        for value in node.values():
            withhold_policy_pii(value)
    elif isinstance(node, list):
        for value in node:
            withhold_policy_pii(value)
    return node


def run_dex(argv: list[str], cwd: Path) -> dict:
    proc = subprocess.run(
        [dex_executable(), *argv], cwd=cwd, capture_output=True, text=True, check=False
    )
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"dex {' '.join(argv[:2])} printed no envelope: {proc.stderr}") from exc


def query_results(envelope: dict) -> list[dict]:
    """Per-statement results of a query envelope (one statement comes back unwrapped)."""
    data = envelope.get("data") or {}
    if "results" in data:
        return data["results"]
    return [dict(data, status=envelope.get("status"))] if data else []


def run_session(root: Path, warehouse: str | None = None) -> list[Step]:
    root = Path(root).resolve()
    db = warehouse_path(root, warehouse)
    if not db.exists():
        raise FileNotFoundError(f"no warehouse at {db}; run `choam-nrr load` first")
    plan = steps()
    with tempfile.TemporaryDirectory(prefix="choam-nrr-scope-") as tmp:
        ws = Path(tmp)
        _workspace(root, db, ws)
        for step in plan:
            env = run_dex(step.argv, ws)
            text = _shorten(json.dumps(env, ensure_ascii=False), ws, db)
            step.envelope = withhold_policy_pii(json.loads(text))
    return plan


def manifest(plan: list[Step]) -> dict:
    entries = []
    for s in plan:
        entry: dict = {"file": f"{s.stem}.json", "status": s.envelope.get("status")}
        if s.group is None:
            entry["command"] = "dex " + " ".join(s.argv)
        else:
            entry["command"] = "dex explore query <statements>"
            entry["title"] = s.group.title
            entry["statements"] = [
                {"index": i, "probe": p.name, "question": p.question, "sql": p.sql.strip()}
                for i, p in enumerate(s.group.probes)
            ]
        entries.append(entry)
    return {"phase": "2 (#3)", "generated_by": "choam-nrr scope", "envelopes": entries}


def write_evidence(plan: list[Step], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for s in plan:
        path = out_dir / f"{s.stem}.json"
        path.write_text(json.dumps(s.envelope, indent=2, ensure_ascii=False) + "\n")
        written.append(path)
    path = out_dir / "scope-manifest.json"
    path.write_text(json.dumps(manifest(plan), indent=2, ensure_ascii=False) + "\n")
    written.append(path)
    return written


def _cell(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value).replace("|", "\\|")


def render_measurements(plan: list[Step]) -> str:
    lines = [MARK_BEGIN, ""]
    for s in plan:
        if s.group is None:
            continue
        lines += [f"### {s.group.title}", "", f"Evidence: `.dex/review/{s.stem}.json`", ""]
        for probe, result in zip(s.group.probes, query_results(s.envelope), strict=True):
            lines += [f"**`{probe.name}`**: {probe.question}", ""]
            if result.get("status") != "ok":
                lines += [f"> refused: {result.get('error')}", ""]
                continue
            cols = result["columns"]
            lines.append("| " + " | ".join(cols) + " |")
            lines.append("|" + "---|" * len(cols))
            for row in result["cells"]:
                lines.append("| " + " | ".join(_cell(v) for v in row) + " |")
            lines.append("")
    lines.append(MARK_END)
    return "\n".join(lines)


def splice(doc: str, block: str) -> str:
    if MARK_BEGIN not in doc or MARK_END not in doc:
        return doc.rstrip("\n") + "\n\n" + block + "\n"
    head, rest = doc.split(MARK_BEGIN, 1)
    _, tail = rest.split(MARK_END, 1)
    return head + block + tail


def normalized(envelope: dict) -> str:
    """Envelope text with timestamps masked, for run-to-run comparison."""
    return TS.sub("<ts>", json.dumps(envelope, sort_keys=True, ensure_ascii=False))


def scope(
    root: Path, warehouse: str | None = None, out: str | None = None, docs: str | None = None
) -> dict:
    root = Path(root).resolve()
    plan = run_session(root, warehouse)
    out_dir = root / (out or ".dex/review")
    write_evidence(plan, out_dir)
    doc_path = root / (docs or "docs/data-quality.md")
    if doc_path.exists():
        doc_path.write_text(splice(doc_path.read_text(), render_measurements(plan)))
    refused = [
        f"{s.stem}#{p.name}"
        for s in plan
        if s.group is not None
        for p, r in zip(s.group.probes, query_results(s.envelope), strict=False)
        if r.get("status") != "ok"
    ]

    def rel(path: Path) -> str:
        return str(path.relative_to(root)) if path.is_relative_to(root) else str(path)

    return {
        "evidence": rel(out_dir),
        "envelopes": {f"{s.stem}.json": s.envelope.get("status") for s in plan},
        "refused_statements": refused,
        "docs": rel(doc_path) if doc_path.exists() else None,
    }
