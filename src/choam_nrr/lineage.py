"""The deep-dive lineage: docs/lineage.md (Mermaid, by question) and docs/lineage.html (one
self-contained page, click a node to trace it).

Both are generated from dbt's own manifest (`target/dex/dbt-*/manifest.json` after
`choam-nrr build`), so every node and edge is the project's. Only stable fields are read and
everything is sorted, so the output is byte-for-byte the same on every machine;
`tests/test_lineage.py` regenerates both from a fresh build and compares them to the committed
files.

The only hand-written knowledge here is which rule in docs/definition.md each node implements
(`POLICY`) and which stage of the story an intermediate model belongs to (`STAGES`). The tests
fail if either names a node the manifest does not have, or if a model has no stage.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

REPO_URL = "https://github.com/exmergo/net-revenue-retention"
BLOB = f"{REPO_URL}/blob/main/"
PAGES_URL = "https://exmergo.github.io/net-revenue-retention/"
OUTPUTS = ("docs/lineage.md", "docs/lineage.html")

# The two calendar helpers feed almost every model; they are hidden unless asked for.
CALENDAR = ("model.int_month_ends", "model.metricflow_time_spine")

# Source tables by name prefix -> the system they come from.
SYSTEMS = (
    ("stripe_", "Stripe"),
    ("hubspot_", "HubSpot"),
    ("reseller_", "Resellers"),
    ("design_partner", "Design partners"),
    ("usage_", "Metering"),
    ("fx_", "FX rates"),
)
SYSTEM_ORDER = [s for _, s in SYSTEMS] + ["Reviewed seeds"]

# docs/definition.md sections, by their GitHub anchors.
_D = {
    "headline": ("The headline", "the-headline"),
    "arr": ("ARR", "arr"),
    "parent": ("Who the customer is: the parent account", "who-the-customer-is-the-parent-account"),
    "free": ("Free months: design partners and trials", "free-months-design-partners-and-trials"),
    "resellers": ("Resellers", "resellers"),
    "dunning": ("Dunning", "dunning"),
    "currency": ("Currency", "currency"),
    "naive": (
        "The naive number, and the bridge between them",
        "the-naive-number-and-the-bridge-between-them",
    ),
    "account": ("Account-level NRR", "account-level-nrr"),
    "concentration": ("Concentration and coverage", "concentration-and-coverage"),
    "conventions": ("Conventions", "conventions"),
    "november": ("Decided after the November drift", "decided-after-the-november-drift"),
}

POLICY: dict[str, tuple[str, ...]] = {
    "seed.account_overrides": ("parent", "resellers"),
    "seed.reviewed_acquisitions": ("parent", "november"),
    "seed.reviewed_parent_companies": ("parent",),
    "seed.plan_catalog": ("arr",),
    "model.stg_stripe__credit_notes": ("arr",),
    "model.stg_stripe__invoice_lines": ("arr",),
    "model.stg_stripe__invoices": ("arr",),
    "model.stg_stripe__prices": ("arr", "november"),
    "model.stg_usage_daily": ("arr", "november"),
    "model.stg_fx_daily": ("currency",),
    "model.stg_design_partners": ("free",),
    "model.stg_reseller__fremen": ("resellers",),
    "model.stg_reseller__guild": ("resellers",),
    "model.stg_reseller__spacing": ("resellers",),
    "model.stg_reseller__workspaces": ("resellers",),
    "model.int_hubspot_canonical_company": ("parent",),
    "model.int_stripe_customer_spine": ("parent",),
    "model.int_stripe_workspace_map": ("parent", "arr"),
    "model.int_parent_acquisitions": ("parent", "november"),
    "model.int_reseller_lines": ("resellers",),
    "model.int_reseller_customer_map": ("resellers",),
    "model.int_reseller_workspace_map": ("parent", "resellers"),
    "model.int_subscription_arr_monthly": ("arr",),
    "model.int_dunning_carries": ("dunning",),
    "model.int_usage_rated_monthly": ("arr", "november"),
    "model.int_revenue_lines": ("arr",),
    "model.int_parent_arr_local_monthly": ("arr", "currency"),
    "model.int_bridge_arr_monthly": ("naive",),
    "model.dim_parent_account": ("parent", "free"),
    "model.fct_arr_monthly": ("arr", "currency"),
    "model.fct_nrr_account_month": ("headline", "account"),
    "model.fct_arr_movements": ("conventions",),
    "model.fct_nrr_bridge": ("naive",),
    "model.fct_arr_naive_monthly": ("naive",),
    "semantic_model.naive_customer_month": ("naive",),
    "metric.nrr": ("headline",),
    "metric.grr": ("headline",),
    "metric.nrr_committed": ("headline", "arr"),
    "metric.nrr_reported_currency": ("headline", "currency"),
    "metric.logo_retention": ("headline",),
    "metric.nrr_naive": ("headline", "naive"),
    "metric.arr": ("arr", "currency"),
    "metric.arr_committed": ("arr",),
    "metric.arr_usage": ("arr",),
    "metric.arr_reported_currency": ("arr", "currency"),
    "metric.top5_concentration": ("concentration",),
    "metric.unmapped_reseller_share": ("concentration", "resellers"),
    "metric.new_arr": ("conventions",),
    "metric.expansion_arr": ("conventions",),
    "metric.contraction_arr": ("conventions",),
    "metric.churned_arr": ("conventions",),
    "metric.reactivation_arr": ("conventions",),
}

# The stage of the story each intermediate model belongs to (the overview and the views).
STAGES: dict[str, str] = {
    "model.int_hubspot_canonical_company": "identity",
    "model.int_stripe_customer_spine": "identity",
    "model.int_stripe_workspace_map": "identity",
    "model.int_reseller_customer_map": "identity",
    "model.int_reseller_workspace_map": "identity",
    "model.int_parent_acquisitions": "identity",
    "model.int_subscription_arr_monthly": "components",
    "model.int_dunning_carries": "components",
    "model.int_usage_rated_monthly": "components",
    "model.int_reseller_lines": "components",
    "model.int_revenue_lines": "revenue",
    "model.int_parent_arr_local_monthly": "arr",
    "model.int_bridge_arr_monthly": "arr",
}

LAYERS = ("source", "staging", "intermediate", "mart", "semantic", "metric")
LAYER_LABEL = {
    "source": "Sources and seeds",
    "staging": "Staging",
    "intermediate": "Intermediate",
    "mart": "Marts",
    "semantic": "Semantic models",
    "metric": "Metrics",
}


# --------------------------------------------------------------------------- reading


def find_manifest(root: Path) -> Path:
    """The manifest the last `choam-nrr build` wrote (Dex keeps one per dbt version)."""
    found = sorted((root / "target" / "dex").glob("dbt-*/manifest.json"))
    if found:
        return found[-1]
    plain = root / "target" / "manifest.json"
    if plain.exists():
        return plain
    raise FileNotFoundError(f"no dbt manifest under {root / 'target'}: run `choam-nrr build`")


def _id(unique_id: str) -> str:
    """`model.choam_nrr.int_x` -> `model.int_x`; `source.choam_nrr.raw.t` -> `source.t`."""
    kind, _pkg, *rest = unique_id.split(".")
    return f"{kind}.{rest[-1]}"


def _system(table: str) -> str:
    for prefix, system in SYSTEMS:
        if table.startswith(prefix):
            return system
    raise ValueError(f"source table {table!r} matches no system in lineage.SYSTEMS")


def _text(s: str | None) -> str:
    return " ".join((s or "").split())


def _comment(raw: str) -> str:
    """The leading `--` comment of a singular test: what it asserts."""
    lines = []
    for line in raw.splitlines():
        if line.startswith("--"):
            lines.append(line[2:].strip())
        elif lines or line.strip():
            break
    return " ".join(lines)


def _policy(node_id: str) -> list[dict]:
    return [
        {"label": _D[k][0], "anchor": _D[k][1], "href": f"{BLOB}docs/definition.md#{_D[k][1]}"}
        for k in POLICY.get(node_id, ())
    ]


def load_graph(manifest: dict, truth: dict | None = None) -> dict:
    """The lineage graph: nodes (sorted by id) and edges (sorted), from a dbt manifest."""
    nodes: dict[str, dict] = {}

    def add(node_id: str, **fields) -> None:
        fields.setdefault("policy", _policy(node_id))
        fields.setdefault("tests", [])
        fields.setdefault("columns", [])
        nodes[node_id] = {"id": node_id, **fields}

    for uid, s in manifest["sources"].items():
        add(
            _id(uid),
            name=s["name"],
            kind="source",
            layer="source",
            system=_system(s["name"]),
            path=s["original_file_path"],
            description=_text(s.get("description") or s.get("source_description")),
            relation=f"{s['source_name']}.{s['identifier']}",
        )

    edges: set[tuple[str, str]] = set()
    tests: list[dict] = []
    for uid, n in manifest["nodes"].items():
        rt = n["resource_type"]
        if rt == "test":
            tests.append(n)
            continue
        if rt not in ("model", "seed"):
            continue
        node_id = _id(uid)
        path = n["original_file_path"]
        if rt == "seed":
            layer = "source"
        elif "/staging/" in path:
            layer = "staging"
        elif "/intermediate/" in path:
            layer = "intermediate"
        else:
            layer = "mart"
        dex = (n.get("config", {}).get("meta") or {}).get("dex") or {}
        add(
            node_id,
            name=n["name"],
            kind=rt,
            layer=layer,
            system="Reviewed seeds" if rt == "seed" else None,
            path=path,
            description=_text(n.get("description")),
            materialized=n.get("config", {}).get("materialized") if rt == "model" else "seed",
            grain=list(dex.get("grain") or []),
            population=_text((dex.get("population") or {}).get("rule")),
            assumptions=[
                {k: _text(a.get(k)) for k in ("decision", "chosen", "evidence", "detail", "column")}
                for a in dex.get("assumptions") or []
            ],
            columns=[
                {"name": c["name"], "description": _text(c.get("description")), "tests": []}
                for c in (n.get("columns") or {}).values()
            ],
            calendar=node_id in CALENDAR,
            stage=STAGES.get(node_id),
        )
        for parent in (n.get("depends_on") or {}).get("nodes", []):
            edges.add((_id(parent), node_id))

    for uid, sm in manifest.get("semantic_models", {}).items():
        node_id = _id(uid)
        add(
            node_id,
            name=sm["name"],
            kind="semantic_model",
            layer="semantic",
            path=sm["original_file_path"],
            description=_text(sm.get("description")),
            entities=[
                {"name": e["name"], "type": e["type"], "expr": e.get("expr") or e["name"]}
                for e in sm.get("entities") or []
            ],
            measures=[
                {
                    "name": m["name"],
                    "agg": m["agg"],
                    "expr": m.get("expr") or m["name"],
                    "description": _text(m.get("description")),
                }
                for m in sm.get("measures") or []
            ],
            dimensions=[
                {"name": d["name"], "type": d["type"], "description": _text(d.get("description"))}
                for d in sm.get("dimensions") or []
            ],
        )
        for parent in sm["depends_on"]["nodes"]:
            edges.add((_id(parent), node_id))

    for uid, m in manifest.get("metrics", {}).items():
        node_id = _id(uid)
        tp = m["type_params"]
        if m["type"] == "ratio":
            expr = f"{tp['numerator']['name']} / {tp['denominator']['name']}"
        elif tp.get("measure"):
            expr = f"measure {tp['measure']['name']}"
        else:
            expr = tp.get("expr") or ""
        add(
            node_id,
            name=m["name"],
            kind="metric",
            layer="metric",
            path=m["original_file_path"],
            description=_text(m.get("description")),
            label=m.get("label") or m["name"],
            metric_type=m["type"],
            expr=expr,
            filter=_text(str(m["filter"])) if m.get("filter") else "",
        )
        for parent in m["depends_on"]["nodes"]:
            edges.add((_id(parent), node_id))

    # Staging takes the system of the source it reads.
    parents: dict[str, list[str]] = {}
    for a, b in edges:
        parents.setdefault(b, []).append(a)
    for node in nodes.values():
        if node["layer"] == "staging":
            systems = sorted({nodes[p]["system"] for p in parents.get(node["id"], [])})
            node["system"] = systems[0] if systems else None

    # Tests: generic ones on their model (and column); singular ones on every model they read.
    for t in sorted(tests, key=lambda t: t["unique_id"]):
        meta = t.get("test_metadata") or {}
        sev = (t.get("config") or {}).get("severity") or "error"
        warn_if = (t.get("config") or {}).get("warn_if") or "!= 0"
        entry = {
            "name": t["name"],
            "type": meta.get("name") or "singular",
            "column": t.get("column_name") or "",
            "path": t["original_file_path"],
            "description": _text(t.get("description")) or _comment(t.get("raw_code") or ""),
            "severity": "warn" if sev.lower() == "warn" or warn_if != "!= 0" else "error",
        }
        if t.get("attached_node"):
            targets = [_id(t["attached_node"])]
        else:
            targets = [_id(p) for p in t["depends_on"]["nodes"]]
        for target in targets:
            if target not in nodes:
                continue
            nodes[target]["tests"].append(entry)
            for col in nodes[target]["columns"]:
                if col["name"] == entry["column"]:
                    col["tests"].append(entry["type"])

    # The billing-only path: the naive mart and everything downstream of it alone.
    children: dict[str, list[str]] = {}
    for a, b in edges:
        children.setdefault(a, []).append(b)
    naive = _descendants("model.fct_arr_naive_monthly", children) | {"model.fct_arr_naive_monthly"}
    for node in nodes.values():
        node["billing_only"] = node["id"] in naive
        node.setdefault("calendar", False)

    missing = [k for k in (*POLICY, *STAGES) if k not in nodes]
    if missing:
        raise ValueError(f"lineage.POLICY/STAGES name nodes the manifest lacks: {missing}")

    headline = {}
    if truth:
        month = truth["meta"]["headline_month"]
        steps = truth["bridge"][month]
        headline = {
            "month": month,
            "nrr": steps[-1]["nrr"],
            "nrr_naive": steps[0]["nrr"],
        }

    return {
        "project": manifest["metadata"].get("project_name"),
        "dbt_version": manifest["metadata"].get("dbt_version"),
        "headline": headline,
        "nodes": [nodes[k] for k in sorted(nodes)],
        "edges": sorted([a, b] for a, b in edges if a in nodes and b in nodes),
    }


def _descendants(start: str, children: dict[str, list[str]]) -> set[str]:
    seen: set[str] = set()
    stack = list(children.get(start, []))
    while stack:
        n = stack.pop()
        if n not in seen:
            seen.add(n)
            stack.extend(children.get(n, []))
    return seen


# --------------------------------------------------------------------------- markdown


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _mid(node_id: str) -> str:
    """A Mermaid-safe node id."""
    return re.sub(r"[^A-Za-z0-9_]", "_", node_id)


_MERMAID_CLASSES = (
    "    classDef core fill:#eff6ff,stroke:#1d4ed8,color:#0b1a3a",
    "    classDef ctx fill:#f5f4ef,stroke:#93c5fd,color:#4a5468",
    "    classDef naive fill:#f5f4ef,stroke:#8a91a0,color:#4a5468,stroke-dasharray:4 3",
    "    classDef hub fill:#1d4ed8,stroke:#1d4ed8,color:#ffffff",
)


def _view(g: dict, core: list[str], *, context: str = "parents", hub: tuple[str, ...] = ()) -> str:
    """A Mermaid flowchart of `core`, with its direct neighbours as faint context."""
    by_id = {n["id"]: n for n in g["nodes"]}
    core_set = set(core)
    shown = set(core_set)
    for a, b in g["edges"]:
        if b in core_set and context in ("parents", "both"):
            shown.add(a)
        if a in core_set and context in ("children", "both"):
            shown.add(b)
    shown = {n for n in shown if not by_id[n]["calendar"]}
    lines = ["```mermaid", "flowchart LR"]
    for node_id in sorted(shown, key=lambda n: (LAYERS.index(by_id[n]["layer"]), n)):
        n = by_id[node_id]
        lines.append(f'    {_mid(node_id)}["{n["name"]}"]')
    for a, b in g["edges"]:
        # Only edges into the subject: context nodes are there to say where data comes from.
        if a in shown and b in core_set:
            arrow = "-.->" if by_id[b]["billing_only"] else "-->"
            lines.append(f"    {_mid(a)} {arrow} {_mid(b)}")
    lines.extend(_MERMAID_CLASSES)
    for cls, members in (
        ("hub", [n for n in shown if n in hub]),
        ("naive", [n for n in shown if by_id[n]["billing_only"] and n not in hub]),
        (
            "core",
            [n for n in shown if n in core_set and n not in hub and not by_id[n]["billing_only"]],
        ),
        ("ctx", [n for n in shown if n not in core_set and not by_id[n]["billing_only"]]),
    ):
        if members:
            lines.append(f"    class {','.join(_mid(m) for m in sorted(members))} {cls}")
    lines.append("```")
    return "\n".join(lines)


def _overview(g: dict) -> str:
    """Every node collapsed into its group (system, stage, layer), with the edges between groups."""
    by_id = {n["id"]: n for n in g["nodes"]}
    stage_label = {
        "identity": "Who the customer is (6 models)",
        "components": "Revenue components (4 models)",
        "revenue": "int_revenue_lines",
        "arr": "ARR by parent and bridge (2 models)",
    }

    def group(n: dict) -> str | None:
        if n["calendar"]:
            return None
        if n["layer"] == "source":
            return f"src:{n['system']}"
        if n["layer"] == "staging":
            return f"stg:{n['system']}"
        if n["layer"] == "intermediate":
            return f"int:{n['stage']}"
        if n["layer"] == "mart":
            return "mart:naive" if n["billing_only"] else "mart:governed"
        if n["layer"] == "semantic":
            return "sem:naive" if n["billing_only"] else "sem:governed"
        return "met:naive" if n["billing_only"] else "met:governed"

    members: dict[str, list[dict]] = {}
    for n in g["nodes"]:
        k = group(n)
        if k:
            members.setdefault(k, []).append(n)

    def label(k: str) -> str:
        kind, what = k.split(":")
        count = len(members[k])
        if kind == "src":
            unit = "seed" if what == "Reviewed seeds" else "table"
            return f"{what}<br/>{count} {unit}{'s' if count > 1 else ''}"
        if kind == "stg":
            return f"stg: {what}<br/>{count} model{'s' if count > 1 else ''}"
        if kind == "int":
            return stage_label[what]
        names = ", ".join(sorted(n["name"] for n in members[k]))
        if kind == "mart":
            return names.replace(", ", "<br/>")
        if kind == "sem":
            return f"Semantic models<br/>{names}" if what == "governed" else names
        h = g.get("headline") or {}
        if what == "naive":
            v = f" · {_pct(h['nrr_naive'])}" if h else ""
            return f"{count} billing-only metrics{v}"
        v = f" · NRR {_pct(h['nrr'])}" if h else ""
        return f"{count} governed metrics{v}"

    gedges: set[tuple[str, str]] = set()
    for a, b in g["edges"]:
        ga, gb = group(by_id[a]), group(by_id[b])
        if ga and gb and ga != gb:
            gedges.add((ga, gb))

    def order(k: str) -> tuple:
        kind, what = k.split(":")
        rank = ["src", "stg", "int", "mart", "sem", "met"].index(kind)
        sub = (
            SYSTEM_ORDER.index(what)
            if what in SYSTEM_ORDER
            else ["identity", "components", "revenue", "arr", "governed", "naive"].index(what)
        )
        return (rank, sub)

    keys = sorted(members, key=order)
    lines = ["```mermaid", "flowchart LR"]
    for kind, title in (
        ("src", "Sources"),
        ("stg", "Staging"),
        ("int", "Intermediate"),
        ("mart", "Marts"),
        ("sem", "Semantic layer"),
        ("met", "Metrics"),
    ):
        ks = [k for k in keys if k.startswith(kind + ":")]
        lines.append(f'    subgraph {kind}_layer["{title}"]')
        lines.append("        direction TB")
        lines.extend(f'        {_mid(k)}["{label(k)}"]' for k in ks)
        lines.append("    end")
    for a, b in sorted(gedges, key=lambda e: (order(e[0]), order(e[1]))):
        arrow = "-.->" if b.endswith(":naive") else "-->"
        lines.append(f"    {_mid(a)} {arrow} {_mid(b)}")
    lines.extend(_MERMAID_CLASSES)
    naive = [k for k in keys if k.endswith(":naive")]
    hub = [k for k in keys if k == "int:revenue"]
    rest = [k for k in keys if k not in naive and k not in hub]
    lines.append(f"    class {','.join(_mid(k) for k in rest)} core")
    lines.append(f"    class {','.join(_mid(k) for k in naive)} naive")
    lines.append(f"    class {','.join(_mid(k) for k in hub)} hub")
    lines.append("```")
    return "\n".join(lines)


def _md_policy(n: dict) -> str:
    return ", ".join(f"[{p['label']}](definition.md#{p['anchor']})" for p in n["policy"])


def render_markdown(g: dict) -> str:
    by_id = {n["id"]: n for n in g["nodes"]}
    ids = [n["id"] for n in g["nodes"]]
    stage = {s: [i for i in ids if by_id[i].get("stage") == s] for s in set(STAGES.values())}
    h = g.get("headline") or {}
    nrr = _pct(h["nrr"]) if h else "the governed NRR"
    naive = _pct(h["nrr_naive"]) if h else "the billing-only NRR"
    counts = {
        layer: sum(1 for n in g["nodes"] if n["layer"] == layer and not n["calendar"])
        for layer in LAYERS
    }

    marts = [i for i in ids if by_id[i]["layer"] == "mart" and not by_id[i]["calendar"]]
    semantic = [i for i in ids if by_id[i]["layer"] == "semantic"]
    ratios = [i for i in ids if by_id[i].get("metric_type") == "ratio"]

    def sem_with_metrics() -> str:
        """Marts -> semantic models -> ratio metrics, simple metrics listed in their model."""
        lines = ["```mermaid", "flowchart LR"]
        shown: set[str] = set()
        for a, b in g["edges"]:
            if b in marts and not by_id[a]["calendar"]:
                shown.add(a)
        for i in sorted(shown | set(marts), key=lambda i: (LAYERS.index(by_id[i]["layer"]), i)):
            lines.append(f'    {_mid(i)}["{by_id[i]["name"]}"]')
        simple_of: dict[str, list[str]] = {}
        for a, b in g["edges"]:
            if a in semantic and by_id[b]["kind"] == "metric":
                simple_of.setdefault(a, []).append(by_id[b]["name"])
        for s in semantic:
            names = sorted(simple_of.get(s, []))
            rows = "<br/>".join(", ".join(names[i : i + 3]) for i in range(0, len(names), 3))
            body = f"<br/><small>{rows}</small>" if rows else ""
            lines.append(f'    {_mid(s)}["<b>{by_id[s]["name"]}</b>{body}"]')
        for r in ratios:
            lines.append(f'    {_mid(r)}(["{by_id[r]["name"]}"])')
        owner = {}
        for a, b in g["edges"]:
            if a in semantic:
                owner[b] = a
        redges: set[tuple[str, str]] = set()
        for a, b in g["edges"]:
            if b in ratios and a in owner:
                redges.add((owner[a], b))
        for a, b in g["edges"]:
            if b in marts + semantic and (a in shown or a in marts):
                arrow = "-.->" if by_id[b]["billing_only"] else "-->"
                lines.append(f"    {_mid(a)} {arrow} {_mid(b)}")
        for a, b in sorted(redges):
            arrow = "-.->" if by_id[b]["billing_only"] else "-->"
            lines.append(f"    {_mid(a)} {arrow} {_mid(b)}")
        lines.extend(_MERMAID_CLASSES)
        allnodes = shown | set(marts) | set(semantic) | set(ratios)
        nv = sorted(i for i in allnodes if by_id[i]["billing_only"])
        ctx = sorted(i for i in shown if by_id[i]["layer"] not in ("mart",) and i not in nv)
        core = sorted(i for i in allnodes if i not in nv and i not in ctx)
        lines.append(f"    class {','.join(map(_mid, core))} core")
        lines.append(f"    class {','.join(map(_mid, ctx))} ctx")
        lines.append(f"    class {','.join(map(_mid, nv))} naive")
        lines.append("```")
        return "\n".join(lines)

    out = [
        "<!-- Generated by `choam-nrr lineage --write` from dbt's manifest. Do not edit by hand:",
        "     tests/test_lineage.py fails when this file differs from what the models say. -->",
        "",
        "# Lineage, by question",
        "",
        "The [README](../README.md#where-the-number-comes-from) shows the whole graph in one picture.",
        "This page splits it into the questions people actually ask, one small diagram each. Every",
        "box and arrow comes from dbt's manifest, and a test regenerates this page from a fresh",
        "build, so it can't drift from the models.",
        "",
        f"**To trace one model, use the [interactive lineage]({PAGES_URL}).** Click any node to",
        "light up what feeds it and what it feeds, or narrow the graph to that one lineage. The",
        "side panel shows the node's grain, tests, columns and the rule it implements. It's one",
        "self-contained file ([docs/lineage.html](lineage.html)) that also works offline.",
        "",
        f"In all: {counts['source']} sources and seeds, {counts['staging']} staging models,",
        f"{counts['intermediate']} intermediate models, {counts['mart']} marts,",
        f"{counts['semantic']} semantic models and {counts['metric']} metrics.",
        "In the diagrams, blue boxes are the subject and pale boxes are their direct neighbours.",
        "Dashed boxes and arrows are the billing-only calculation. The two calendar helpers",
        "(`int_month_ends`, `metricflow_time_spine`) feed almost every model and are left out.",
        "",
        "- [1. The whole path, by stage](#1-the-whole-path-by-stage)",
        "- [2. Who the customer is](#2-who-the-customer-is)",
        "- [3. How a dollar becomes revenue](#3-how-a-dollar-becomes-revenue)",
        "- [4. From marts to metrics](#4-from-marts-to-metrics)",
        "- [Every node](#every-node)",
        "",
        "## 1. The whole path, by stage",
        "",
        "Each source system goes through its own staging models. The intermediate models do two",
        "jobs: they work out who the customer is, and they build each kind of revenue. All of that",
        "meets in one model, `int_revenue_lines`. Every governed metric comes out of it, including",
        f"NRR at {nrr}. The billing-only path ({naive}) reads Stripe subscriptions and skips all of it.",
        "",
        _overview(g),
        "",
        "## 2. Who the customer is",
        "",
        "Stripe customers, HubSpot companies and reseller end customers are three views of the",
        "same customers. These models resolve each of them to one **parent account**. They fold",
        "duplicates, follow the parent-company chain, apply reviewed overrides and date",
        "acquisitions. `dim_parent_account` is the result: one row per customer that the governed",
        "metrics roll up to. The rules are in",
        "[Who the customer is](definition.md#who-the-customer-is-the-parent-account) and",
        "[Resellers](definition.md#resellers).",
        "",
        _view(g, [*stage["identity"], "model.dim_parent_account"]),
        "",
        "## 3. How a dollar becomes revenue",
        "",
        "Four kinds of revenue are built separately, then stacked into `int_revenue_lines`:",
        "subscriptions (committed), dunning carries, usage rated from metering, and reseller",
        "statements net of margin. Sales-led manual invoices come straight from Stripe invoice",
        "lines. From there ARR is summed per parent in local currency, then converted at M−12",
        "rates. See [ARR](definition.md#arr), [Dunning](definition.md#dunning) and",
        "[Currency](definition.md#currency).",
        "",
        _view(
            g,
            [
                *stage["components"],
                *stage["revenue"],
                "model.int_parent_arr_local_monthly",
                "model.fct_arr_monthly",
            ],
            hub=("model.int_revenue_lines",),
        ),
        "",
        "## 4. From marts to metrics",
        "",
        "Each mart backs one semantic model. Simple metrics (listed inside each semantic model)",
        "read its measures, and the ratios divide two of them. The dashed path is the",
        "billing-only calculation: `fct_arr_naive_monthly` → `naive_customer_month` → `nrr_naive`",
        f"({naive}). `fct_nrr_bridge` is the walk between the two numbers, one step at a time. See",
        "[The headline](definition.md#the-headline) and",
        "[the bridge](definition.md#the-naive-number-and-the-bridge-between-them).",
        "",
        sem_with_metrics(),
        "",
        "## Every node",
        "",
        "One row per node, in build order. *Reads from* and *feeds* are direct edges only, with",
        "the calendar helpers left out.",
        "",
    ]
    parents: dict[str, list[str]] = {}
    children: dict[str, list[str]] = {}
    for a, b in g["edges"]:
        if by_id[a]["calendar"] or by_id[b]["calendar"]:
            continue
        parents.setdefault(b, []).append(by_id[a]["name"])
        children.setdefault(a, []).append(by_id[b]["name"])

    def cell(names: list[str]) -> str:
        return ", ".join(f"`{x}`" for x in sorted(names)) or "–"

    for layer in LAYERS:
        rows = [n for n in g["nodes"] if n["layer"] == layer]
        rows.sort(
            key=lambda n: (SYSTEM_ORDER.index(n["system"]) if n.get("system") else 99, n["name"])
        )
        out += [f"### {LAYER_LABEL[layer]}", ""]
        out += ["| Node | Kind | Reads from | Feeds | Tests | Rule |", "|---|---|---|---|---|---|"]
        for n in rows:
            kind = n.get("metric_type") or n.get("materialized") or n["kind"]
            if n["kind"] == "source":
                kind = f"source ({n['system']})"
            if n["calendar"]:
                kind += ", calendar"
            if n["billing_only"]:
                kind += ", billing-only"
            out.append(
                f"| [`{n['name']}`]({_rel(n['path'])}) | {kind} | {cell(parents.get(n['id'], []))} "
                f"| {cell(children.get(n['id'], []))} | {len(n['tests']) or '–'} "
                f"| {_md_policy(n) or '–'} |"
            )
        out.append("")
    return "\n".join(out)


def _rel(path: str) -> str:
    return f"../{path}"


# --------------------------------------------------------------------------- html

_TEMPLATE = Path(__file__).with_name("lineage_page.html")


def render_html(g: dict) -> str:
    data = json.dumps({**g, "blob": BLOB, "repo": REPO_URL}, sort_keys=True, separators=(",", ":"))
    data = data.replace("</", "<\\/")
    h = g.get("headline") or {}
    subtitle = (
        f"NRR {_pct(h['nrr'])} governed · {_pct(h['nrr_naive'])} billing-only · {h['month']}"
        if h
        else ""
    )
    page = _TEMPLATE.read_text()
    return (
        page.replace("{{DATA}}", data)
        .replace("{{SUBTITLE}}", html.escape(subtitle))
        .replace("{{EDGES}}", str(len(g["edges"])))
        .replace("{{NODES}}", str(len(g["nodes"])))
    )


# --------------------------------------------------------------------------- cli


def render(root: Path, manifest_path: Path | None = None) -> dict[str, str]:
    manifest = json.loads((manifest_path or find_manifest(root)).read_text())
    truth_path = root / "tests" / "fixtures" / "truth.json"
    truth = json.loads(truth_path.read_text()) if truth_path.exists() else None
    g = load_graph(manifest, truth)
    return {"docs/lineage.md": render_markdown(g), "docs/lineage.html": render_html(g)}


def run(root: Path, manifest_path: Path | None = None, write: bool = False) -> int:
    out = render(root, manifest_path)
    stale = [
        p for p, text in out.items() if not (root / p).exists() or (root / p).read_text() != text
    ]
    if write:
        for p, text in out.items():
            (root / p).write_text(text)
        print("wrote " + ", ".join(out) if stale else "lineage: already current")
        return 0
    if stale:
        print("lineage: stale, run `choam-nrr lineage --write`: " + ", ".join(stale))
        return 1
    print("lineage: current")
    return 0
