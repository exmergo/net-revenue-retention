"""Command-line entry point for the CHOAM AI net revenue retention showcase."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from choam_nrr import __version__


def _generate(args) -> int:
    from choam_nrr.generator import generate

    truth = generate(args.root, seed=args.seed)
    if args.drift:
        from choam_nrr.generator.drift import apply_drift

        manifest = apply_drift(args.root, args.drift, seed=args.seed)
        print(json.dumps(manifest, indent=2))
        return 0
    head = truth["series"][truth["meta"]["headline_month"]]
    summary = {
        "headline_month": truth["meta"]["headline_month"],
        "nrr": head["nrr"],
        "nrr_committed": head["nrr_committed"],
        "grr": head["grr"],
        "nrr_naive": head["nrr_naive"],
        "arr_reported_currency": head["arr_reported_currency"],
        "parents": len(truth["parents"]),
        "row_counts": truth["meta"]["row_counts"],
    }
    print(json.dumps(summary, indent=2))
    return 0


def _load(args) -> int:
    from choam_nrr.load import load, warehouse_path

    counts = load(args.root, args.warehouse)
    print(
        json.dumps(
            {
                "warehouse": str(warehouse_path(Path(args.root).resolve(), args.warehouse)),
                "schema": "raw",
                "tables": counts,
            },
            indent=2,
        )
    )
    return 0


def _build(args) -> int:
    from choam_nrr.build import build

    summary = build(args.root, args.warehouse, load_raw=not args.skip_load)
    print(json.dumps(summary, indent=2))
    return 0 if summary["success"] else 1


def _check(args) -> int:
    from choam_nrr.lifecycle import check

    record = check(args.root, args.warehouse)
    print(json.dumps(record, indent=2))
    return 0 if record["success"] else 1


def _drift(args) -> int:
    from choam_nrr.drift import render_summary, run

    record = run(
        args.root,
        args.month,
        tree=args.out,
        warehouse=args.warehouse,
        resolve_decisions=args.resolve,
    )
    if args.format == "json":
        print(json.dumps(record["summary"], indent=2))
    else:
        print(render_summary(record["summary"]))
    return 0 if record["summary"]["held"] else 1


def _questions(args) -> int:
    from choam_nrr.recipes import RECIPES

    width = max(map(len, RECIPES))
    for name, summary in RECIPES.items():
        print(f"{name.ljust(width)}  {summary}")
    return 0


def _question(args) -> int:
    from choam_nrr.dex import DexError
    from choam_nrr.recipes import RecipeError, answer, render

    try:
        envelope = answer(
            args.root,
            args.recipe,
            name=" ".join(args.name) or None,
            month=args.month,
            limit=args.limit,
            warehouse=args.warehouse,
            withhold_names=args.withhold_names,
        )
    except (RecipeError, DexError) as exc:
        print(f"choam-nrr question {args.recipe}: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(envelope, indent=2, default=str))
    else:
        print(render(envelope))
    return 0


def _scope(args) -> int:
    from choam_nrr.scope.session import scope

    summary = scope(args.root, args.warehouse, args.out, args.docs)
    print(json.dumps(summary, indent=2))
    failed = [f for f, status in summary["envelopes"].items() if status != "ok"]
    return 1 if failed or summary["refused_statements"] else 0


def _lineage(args) -> int:
    from choam_nrr.lineage import run

    return run(Path(args.root).resolve(), args.manifest, write=args.write)


def _trail(args) -> int:
    from choam_nrr.trail import INDEX, render, trace

    record = trace(args.root)
    index = Path(args.root).resolve() / INDEX
    rendered = render(record)
    if args.write:
        index.write_text(rendered)
    stale = not index.exists() or index.read_text() != rendered
    summary = {
        "complete": record["complete"],
        "problems": record["problems"],
        "requests": len(record["requests"]),
        "plans_applied": sum(p["applied"] for p in record["plans"].values()),
        "files": len(record["files"]),
        "metrics": len(record["metrics"]),
        "index": str(INDEX),
        "index_current": not stale,
    }
    if args.format == "json":
        summary["trail"] = record
    print(json.dumps(summary, indent=2))
    return 0 if record["complete"] and not stale else 1


def _export(args) -> int:
    from choam_nrr.dex import DexError
    from choam_nrr.export import ExportError, export_cost_to_serve

    try:
        summary = export_cost_to_serve(
            args.root, args.out, warehouse=args.warehouse, allow_dirty=args.allow_dirty
        )
    except (ExportError, DexError) as exc:
        print(f"choam-nrr export {args.target}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="choam-nrr", description=__doc__)
    parser.add_argument("--version", action="version", version=f"choam-nrr {__version__}")
    sub = parser.add_subparsers(dest="command")
    gen = sub.add_parser("generate", help="write raw/, seeds/ and tests/fixtures/truth.json")
    gen.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    gen.add_argument("--seed", type=int, default=None, help="override the fixed seed")
    gen.add_argument(
        "--drift",
        metavar="MONTH",
        default=None,
        help="then append MONTH with its planted drift (2026-11); use a --root outside the repo",
    )
    gen.set_defaults(func=_generate)
    ld = sub.add_parser("load", help="load raw/ into the DuckDB warehouse, schema raw")
    ld.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    ld.add_argument(
        "--warehouse",
        default=None,
        help="DuckDB file (default: $CHOAM_NRR_WAREHOUSE or warehouse/analytics.duckdb)",
    )
    ld.set_defaults(func=_load)
    bd = sub.add_parser(
        "build",
        help="load raw/, then dbt build the governed models and tests via `dex transform build "
        "--verify`",
    )
    bd.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    bd.add_argument("--warehouse", default=None, help="DuckDB file (default: as for load)")
    bd.add_argument("--skip-load", action="store_true", help="build the warehouse as loaded")
    bd.set_defaults(func=_build)
    ck = sub.add_parser(
        "check",
        help="hold the build to Dex: maintain verify, every metric answers, drift vs snapshot",
    )
    ck.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    ck.add_argument("--warehouse", default=None, help="DuckDB file (default: as for load)")
    ck.set_defaults(func=_check)
    dr = sub.add_parser(
        "drift",
        help="land a drift month (generate --drift) over a copy of the warehouse and hold "
        "`dex maintain check` and `reconcile` to the committed baseline",
    )
    dr.add_argument("--month", default="2026-11", help="the drift month (default: 2026-11)")
    dr.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    dr.add_argument("--warehouse", default=None, help="baseline DuckDB file (default: as for load)")
    dr.add_argument(
        "--out", default=None, help="where the month lands (default: .data/drift-<month>)"
    )
    dr.add_argument(
        "--resolve",
        action="store_true",
        help="then build the month as landed and again after finance's review of the decided "
        "findings (#13): every month closed before it must read exactly as before",
    )
    dr.add_argument(
        "--format", choices=("table", "json"), default="table", help="table view or JSON summary"
    )
    dr.set_defaults(func=_drift)
    qs = sub.add_parser("questions", help="list the question recipes")
    qs.set_defaults(func=_questions)
    qn = sub.add_parser("question", help="answer a question recipe from governed metrics")
    qn.add_argument("recipe", help="one of `choam-nrr questions`")
    qn.add_argument("name", nargs="*", help="account: a parent account name or id")
    qn.add_argument("--month", default=None, help="YYYY-MM (default: latest complete month)")
    qn.add_argument("--limit", type=int, default=10, help="accounts: leaderboard length")
    qn.add_argument(
        "--format", choices=("table", "json"), default="table", help="table view or JSON envelope"
    )
    qn.add_argument(
        "--withhold-names",
        action="store_true",
        help="print parent ids instead of names (for evidence committed to the repo)",
    )
    qn.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    qn.add_argument("--warehouse", default=None, help="DuckDB file (default: as for load)")
    qn.set_defaults(func=_question)
    sc = sub.add_parser(
        "scope", help="replay the Phase 2 Dex session into .dex/review/ and docs/data-quality.md"
    )
    sc.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    sc.add_argument("--warehouse", default=None, help="DuckDB file (default: as for load)")
    sc.add_argument("--out", default=None, help="evidence directory (default: .dex/review)")
    sc.add_argument("--docs", default=None, help="doc to splice (default: docs/data-quality.md)")
    sc.set_defaults(func=_scope)
    tr = sub.add_parser(
        "trail",
        help="check that every model, test and metric traces to an applied Dex plan, a request, "
        "an issue, a PR and evidence; --write regenerates docs/requests/README.md",
    )
    tr.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    tr.add_argument("--write", action="store_true", help="rewrite docs/requests/README.md")
    tr.add_argument(
        "--format", choices=("summary", "json"), default="summary", help="summary or full trail"
    )
    tr.set_defaults(func=_trail)
    ex = sub.add_parser(
        "export",
        help="write the governed revenue another repository reads (cost-to-serve: monthly billed "
        "revenue per parent, the workspace map and the naive Stripe basis)",
    )
    ex.add_argument("target", choices=("cost-to-serve",), help="what to export")
    ex.add_argument("--out", type=Path, required=True, help="directory to write the CSV files to")
    ex.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    ex.add_argument("--warehouse", default=None, help="DuckDB file (default: as for load)")
    ex.add_argument(
        "--allow-dirty",
        action="store_true",
        help="export from a tree with uncommitted changes (the rows still name HEAD)",
    )
    ex.set_defaults(func=_export)
    ln = sub.add_parser(
        "lineage",
        help="check that docs/lineage.md and docs/lineage.html match the dbt manifest; "
        "--write regenerates them",
    )
    ln.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    ln.add_argument(
        "--manifest", type=Path, default=None, help="dbt manifest (default: the last build's)"
    )
    ln.add_argument("--write", action="store_true", help="rewrite docs/lineage.md and .html")
    ln.set_defaults(func=_lineage)
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    if getattr(args, "seed", None) is None and args.command == "generate":
        from choam_nrr.generator import config

        args.seed = config.SEED
    try:
        return args.func(args)
    except FileNotFoundError as exc:
        print(f"choam-nrr: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
