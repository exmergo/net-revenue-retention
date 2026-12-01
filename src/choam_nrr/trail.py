"""``choam-nrr trail``: hold the request trail to what was actually built.

Every model, data test, macro and metric in this repository was written by a ``dex transform``
(or ``dex semantic``) plan that was applied. Each plan is kept in ``.dex/plans/``, each request
that asked for it is a doc in ``docs/requests/`` naming its issue, its pull request and its
evidence in ``.dex/review/``. This module checks that chain end to end and renders the index,
``docs/requests/README.md``:

1. every governed file was written by an applied plan, and is **byte-equal** to what the last
   plan that wrote it applied: nothing was hand-edited afterwards;
2. every applied plan is named by a request doc, and every request doc names its Request Kind,
   issue, pull request, evidence and how it was built;
3. every evidence file a doc cites exists, and every file in ``.dex/review/`` is cited;
4. every metric in ``models/semantic.yml`` traces to the plan that defined it.

It also holds the GitHub issue templates in ``.github/ISSUE_TEMPLATE/`` to the request document
shape Dex Enterprise admits from an issue body (``admissible``), so a template cannot drift into
something admission would refuse. That is a check of the shape only; no Enterprise run is made.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

INDEX = Path("docs/requests/README.md")
PLAN_ID = re.compile(r"\bp[0-9a-f]{10}\b")
REF = re.compile(r"#(\d+)")
REQUIRED_FIELDS = ("Request Kind", "Issue", "PR", "Evidence", "Built with")

# What defines the numbers, and so must come from an applied plan.
GOVERNED_GLOBS = (
    "dbt_project.yml",
    "seeds/_seeds.yml",
    "macros/*.sql",
    "data_tests/*.sql",
    "models/**/*.sql",
    "models/**/*.yml",
)


@dataclass
class Request:
    number: str
    path: Path
    title: str
    fields: dict[str, str]
    plans: list[str]  # named in the Plan(s) row, in order
    mentioned: list[str]  # every plan id the doc mentions
    evidence: list[str] = field(default_factory=list)  # .dex/review file names
    problems: list[str] = field(default_factory=list)

    @property
    def issue(self) -> str | None:
        found = REF.search(self.fields.get("Issue", ""))
        return f"#{found.group(1)}" if found else None

    @property
    def pr(self) -> str | None:
        found = REF.search(self.fields.get("PR", ""))
        return f"#{found.group(1)}" if found else None


def _header(text: str) -> dict[str, str]:
    """The two-column table under the title: ``| Field | value |`` rows."""
    fields: dict[str, str] = {}
    for line in text.splitlines()[1:]:
        if not line.startswith("|"):
            if fields:
                break
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|", 1)]
        if len(cells) == 2 and cells[0] and not set(cells[0]) <= {"-"}:
            fields[cells[0]] = cells[1]
    return fields


def _evidence(cell: str, review: Path) -> tuple[list[str], list[str]]:
    """Resolve an Evidence cell such as ``.dex/review/ 21–29, 30 (note), x.json``."""
    if cell.lower().startswith("none"):
        return [], []
    if "`.dex/review/`" not in cell:
        return [], [f"Evidence is neither `none: …` nor a `.dex/review/` list: {cell!r}"]
    files = sorted(p.name for p in review.glob("*.json"))
    found, problems = [], []
    body = re.sub(r"\([^)]*\)", "", cell.split("`.dex/review/`", 1)[1])
    for token in (t.strip().strip("`") for t in body.split(",")):
        if not token:
            continue
        span = re.fullmatch(r"(\d+)\s*[–-]\s*(\d+)", token)
        if span or token.isdigit():
            lo, hi = (int(span.group(1)), int(span.group(2))) if span else (int(token),) * 2
            for n in range(lo, hi + 1):
                hits = [f for f in files if re.match(rf"0*{n}-", f)]
                if not hits:
                    problems.append(f"evidence {n:02d}-*.json is missing")
                found += hits
        elif token in files:
            found.append(token)
        else:
            problems.append(f"evidence {token} is missing")
    return found, problems


def requests(root: Path) -> list[Request]:
    root = Path(root)
    out = []
    for path in sorted((root / "docs" / "requests").glob("[0-9][0-9][0-9]-*.md")):
        text = path.read_text()
        title = text.splitlines()[0].lstrip("# ").strip()
        fields = _header(text)
        plan_cell = fields.get("Plans", fields.get("Plan", ""))
        req = Request(
            number=path.name[:3],
            path=path.relative_to(root),
            title=title,
            fields=fields,
            plans=list(dict.fromkeys(PLAN_ID.findall(plan_cell))),
            mentioned=list(dict.fromkeys(PLAN_ID.findall(text))),
        )
        for name in REQUIRED_FIELDS:
            if not fields.get(name):
                req.problems.append(f"no `{name}` row")
        if fields.get("Issue") and not req.issue:
            req.problems.append("Issue names no #number")
        if fields.get("PR") and not req.pr:
            req.problems.append("PR names no #number")
        req.evidence, problems = _evidence(fields.get("Evidence", ""), root / ".dex" / "review")
        req.problems += problems
        out.append(req)
    return out


def plans(root: Path) -> dict[str, dict]:
    """Every stored plan, oldest first."""
    found = [json.loads(p.read_text()) for p in (Path(root) / ".dex" / "plans").glob("p*.json")]
    return {p["plan_id"]: p for p in sorted(found, key=lambda p: p["created_at"])}


def governed_files(root: Path) -> list[str]:
    root = Path(root)
    found = {p for pattern in GOVERNED_GLOBS for p in root.glob(pattern) if p.is_file()}
    return sorted(str(p.relative_to(root)) for p in found)


def metrics(root: Path) -> list[dict]:
    path = Path(root) / "models" / "semantic.yml"
    return yaml.safe_load(path.read_text()).get("metrics", []) if path.exists() else []


def trace(root: Path) -> dict:
    """The whole chain, and every gap in it (``problems``; empty when the trail is complete)."""
    root = Path(root).resolve()
    stored = plans(root)
    applied = {pid: p for pid, p in stored.items() if p.get("applied_at")}
    by_apply = sorted(applied.values(), key=lambda p: p["applied_at"])
    docs = requests(root)
    problems = [f"{d.path}: {msg}" for d in docs for msg in d.problems]

    owner: dict[str, str] = {}
    for doc in docs:
        for pid in doc.plans:
            owner.setdefault(pid, doc.number)
    for doc in docs:  # a plan named only in prose still traces to its doc
        for pid in doc.mentioned:
            owner.setdefault(pid, doc.number)
    for pid in applied:
        if pid not in owner:
            problems.append(f"applied plan {pid} is named by no request doc")
        elif not any(pid in d.plans for d in docs):
            problems.append(f"applied plan {pid} is not in any request doc's Plan(s) row")

    writers: dict[str, list[str]] = {}
    last: dict[str, dict] = {}
    for plan in by_apply:
        for edit in plan.get("edits") or []:
            writers.setdefault(edit["path"], []).append(plan["plan_id"])
            last[edit["path"]] = edit
    files = []
    for rel in governed_files(root):
        chain = writers.get(rel, [])
        entry = {
            "path": rel,
            "plans": chain,
            "requests": sorted({owner.get(p, "?") for p in chain}),
        }
        if not chain:
            problems.append(f"{rel} was written by no applied Dex plan")
        else:
            edit = last[rel]
            current = (root / rel).read_text()
            if edit.get("op") != "upsert" or edit.get("new_content") != current:
                problems.append(f"{rel} differs from what its last plan {chain[-1]} applied")
                entry["hand_edited"] = True
        files.append(entry)

    defined: list[dict] = []
    for metric in metrics(root):
        name = metric["name"]
        plan = next(
            (
                p["plan_id"]
                for p in by_apply
                for e in p.get("edits") or []
                if e["path"] == "models/semantic.yml"
                and re.search(
                    rf"^\s*-?\s*name:\s*{re.escape(name)}\s*$",
                    e.get("new_content") or "",
                    re.MULTILINE,
                )
            ),
            None,
        )
        if not plan:
            problems.append(f"metric {name} was defined by no applied Dex plan")
        defined.append(
            {"metric": name, "type": metric.get("type"), "plan": plan, "request": owner.get(plan)}
        )

    cited = {f for d in docs for f in d.evidence}
    review = root / ".dex" / "review"
    for path in sorted(review.glob("*.json")):
        if path.name not in cited:
            problems.append(f".dex/review/{path.name} is cited by no request doc")

    return {
        "complete": not problems,
        "problems": problems,
        "requests": [
            {
                "number": d.number,
                "doc": str(d.path),
                "title": d.title,
                "kind": d.fields.get("Request Kind"),
                "issue": d.issue,
                "pr": d.pr,
                "plans": d.plans,
                "evidence": len(d.evidence),
            }
            for d in docs
        ],
        "plans": {
            pid: {
                "applied": bool(p.get("applied_at")),
                "request": owner.get(pid),
                "intent": p.get("intent", "").splitlines()[0][:160],
                "files": [e["path"] for e in p.get("edits") or []],
            }
            for pid, p in stored.items()
        },
        "files": files,
        "metrics": defined,
    }


def _link(number: str | None, docs: dict[str, dict]) -> str:
    if not number or number not in docs:
        return "?"
    return f"[{number}]({Path(docs[number]['doc']).name})"


def render(record: dict) -> str:
    """``docs/requests/README.md``, from ``trace``."""
    docs = {r["number"]: r for r in record["requests"]}
    lines = [
        "# Request trail",
        "",
        "Generated by `uv run --frozen choam-nrr trail --write` from `.dex/plans/`, the request",
        "docs and `.dex/review/`; `tests/test_trail.py` fails if it is stale or the trail has a",
        "gap. Every model, test, macro and metric below was written by an applied Dex plan and is",
        "byte-equal to what that plan applied. How each request maps to a Dex Enterprise workflow",
        "is in [../dex-enterprise.md](../dex-enterprise.md).",
        "",
        f"**Trail complete: {'yes' if record['complete'] else 'no'}.**",
        "",
    ]
    if record["problems"]:
        lines += ["Gaps:", ""] + [f"- {p}" for p in record["problems"]] + [""]
    lines += [
        "## Requests",
        "",
        "| # | Request | Kind | Issue | PR | Applied plans | Evidence files |",
        "|---|---|---|---|---|---|---|",
    ]
    applied = {pid for pid, p in record["plans"].items() if p["applied"]}
    for r in record["requests"]:
        plans_cell = ", ".join(f"`{p}`" for p in r["plans"] if p in applied) or "none"
        kind = re.sub(r"\s*\([^)]*\)", "", r["kind"] or "?").replace("|", "/")
        lines.append(
            f"| {_link(r['number'], docs)} | {r['title'].split('·', 1)[-1].strip()} | {kind} "
            f"| {r['issue'] or '?'} | {r['pr'] or '?'} | {plans_cell} | {r['evidence']} |"
        )

    def section(title: str, rows: list[dict]) -> None:
        lines.extend(
            ["", f"## {title}", "", "| File | Plans, in order | Requests |", "|---|---|---|"]
        )
        for f in rows:
            plans_cell = " → ".join(f"`{p}`" for p in f["plans"]) or "**none**"
            reqs = ", ".join(_link(n, docs) for n in f["requests"]) or "**none**"
            lines.append(f"| `{f['path']}` | {plans_cell} | {reqs} |")

    files = record["files"]
    section(
        "Models",
        [f for f in files if f["path"].startswith("models/") and f["path"].endswith(".sql")],
    )
    section(
        "Model properties and the semantic layer",
        [f for f in files if f["path"].startswith("models/") and f["path"].endswith(".yml")],
    )
    section(
        "Data tests, macros and project files",
        [f for f in files if not f["path"].startswith("models/")],
    )
    lines += ["", "## Metrics", "", "| Metric | Type | Plan | Request |", "|---|---|---|---|"]
    for m in record["metrics"]:
        lines.append(
            f"| `{m['metric']}` | {m['type']} | `{m['plan']}` | {_link(m['request'], docs)} |"
        )
    drafts = [(pid, p) for pid, p in record["plans"].items() if not p["applied"]]
    order = list(record["plans"])
    lines += [
        "",
        "## Plans never applied",
        "",
        "Drafts superseded by a later plan for the same request, and proposals kept as advisory.",
        "Dex stores every plan it makes; only applied ones change files.",
        "",
        "| Plan | Intent | Superseded by | Request |",
        "|---|---|---|---|",
    ]
    for pid, p in drafts:
        label = p["intent"].split(":", 1)[0]
        later = [
            q
            for q in order[order.index(pid) + 1 :]
            if record["plans"][q]["applied"]
            and record["plans"][q]["intent"].startswith(label + ":")
        ]
        request = p["request"] or (record["plans"][later[0]]["request"] if later else None)
        intent = p["intent"].replace("|", "/")
        by = f"`{later[0]}`" if later else "- (advisory, kept)"
        lines.append(f"| `{pid}` | {intent} | {by} | {_link(request, docs)} |")
    return "\n".join(lines) + "\n"


# --- Dex Enterprise request documents --------------------------------------------------------
#
# The shape Dex Enterprise admits from a GitHub issue: the issue body *is* the YAML request
# document. Build Requests are request schema version 2, one Request Kind each; Scope Requests
# are scope schema version 1. Unknown keys are refused (a request names no authority), so
# business policies belong in ``description``, not in keys of their own.

NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
BUILD_KEYS = {
    "semantic_metric": (
        {"schema_version", "kind", "metric", "description"},
        {"expect", "scope_run_id"},
    ),
    "model": ({"schema_version", "kind", "model", "description", "grain"}, {"scope_run_id"}),
    "data_quality": (
        {"schema_version", "kind", "models", "rules"},
        {"documentation", "scope_run_id"},
    ),
}
SCOPE_KEYS = ({"goal"}, {"schema_version", "kind", "relations"})


def _names(value, label: str, limit: int) -> list[str]:
    if not isinstance(value, list) or not 1 <= len(value) <= limit:
        return [f"{label}: a list of 1 to {limit} names"]
    return [f"{label}: {v!r} is not a plain identifier" for v in value if not NAME.match(str(v))]


def admissible(document: object) -> list[str]:
    """Why Dex Enterprise admission would refuse ``document``; empty when the shape is right.

    ``prior_run_id`` is refused from an issue body (the previous Run comes from history).
    """
    if not isinstance(document, dict):
        return ["the body is not a YAML mapping"]
    if document.get("prior_run_id"):
        return ["prior_run_id: an issue body cannot name the run it follows"]
    doc = {k: v for k, v in document.items() if k != "prior_run_id"}
    kind = doc.get("kind")
    if kind == "scope" or (kind is None and "goal" in doc):
        required, optional = SCOPE_KEYS
        problems = []
        if str(doc.get("schema_version", "1")) != "1":
            problems.append("schema_version: a Scope Request is version 1")
        relations = doc.get("relations", [])
        if not isinstance(relations, list) or len(relations) > 50:
            problems.append("relations: a list of at most 50 names")
    elif kind in BUILD_KEYS:
        required, optional = BUILD_KEYS[kind]
        problems = []
        if str(doc.get("schema_version")) != "2":
            problems.append("schema_version: a Build Request is version 2")
        if kind == "model":
            problems += _names(doc.get("grain"), "grain", 16)
            if not NAME.match(str(doc.get("model", ""))):
                problems.append("model: a plain identifier")
        if kind == "data_quality":
            problems += _names(doc.get("models"), "models", 16)
            rules = doc.get("rules")
            if not isinstance(rules, list) or not 1 <= len(rules) <= 32:
                problems.append("rules: a list of 1 to 32 rules")
        expect = doc.get("expect")
        if kind == "semantic_metric" and expect is not None:
            if not isinstance(expect, dict) or set(expect) != {"group_by", "values"}:
                problems.append("expect: exactly `group_by` and `values`")
            else:
                values = expect["values"]
                if not isinstance(values, list) or not 1 <= len(values) <= 16:
                    problems.append("expect.values: 1 to 16 values")
                else:
                    for v in values:
                        if not isinstance(v, dict) or set(v) != {"key", "value"}:
                            problems.append(f"expect.values: {v!r} is not {{key, value}}")
                        elif not isinstance(v["value"], (int, float)):
                            problems.append(f"expect.values: {v['key']} has no number")
    else:
        return [f"kind: {kind!r} is none of scope, {', '.join(BUILD_KEYS)}"]
    missing = sorted(required - set(doc))
    unknown = sorted(set(doc) - required - optional)
    problems += [f"missing `{k}`" for k in missing]
    problems += [f"`{k}` is not a request field (put policies in the description)" for k in unknown]
    for key in ("description", "goal", "documentation"):
        if key in doc and not (isinstance(doc[key], str) and doc[key].strip()):
            problems.append(f"{key}: non-empty text")
    return problems


def issue_body(form: dict, answers: dict[str, str] | None = None) -> str:
    """The issue body GitHub writes from an issue form: ``### <label>`` then the answer, per
    input. A ``###`` line is a YAML comment, so a one-textarea form yields a YAML document."""
    answers = answers or {}
    parts = []
    for item in form.get("body", []):
        if item.get("type") == "markdown":
            continue
        attrs = item.get("attributes", {})
        value = answers.get(item.get("id"), attrs.get("value", "")) or "_No response_"
        parts.append(f"### {attrs['label']}\n\n{value.rstrip()}")
    return "\n\n".join(parts) + "\n"
