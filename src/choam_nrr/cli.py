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

    summary = build(args.root, args.warehouse)
    print(json.dumps(summary, indent=2))
    return 0 if summary["success"] else 1


def _scope(args) -> int:
    from choam_nrr.scope.session import scope

    summary = scope(args.root, args.warehouse, args.out, args.docs)
    print(json.dumps(summary, indent=2))
    failed = [f for f, status in summary["envelopes"].items() if status != "ok"]
    return 1 if failed or summary["refused_statements"] else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="choam-nrr", description=__doc__)
    parser.add_argument("--version", action="version", version=f"choam-nrr {__version__}")
    sub = parser.add_subparsers(dest="command")
    gen = sub.add_parser("generate", help="write raw/, seeds/ and tests/fixtures/truth.json")
    gen.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    gen.add_argument("--seed", type=int, default=None, help="override the fixed seed")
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
        "build", help="dbt build the governed models and data tests into the warehouse"
    )
    bd.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    bd.add_argument("--warehouse", default=None, help="DuckDB file (default: as for load)")
    bd.set_defaults(func=_build)
    sc = sub.add_parser(
        "scope", help="replay the Phase 2 Dex session into .dex/review/ and docs/data-quality.md"
    )
    sc.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    sc.add_argument("--warehouse", default=None, help="DuckDB file (default: as for load)")
    sc.add_argument("--out", default=None, help="evidence directory (default: .dex/review)")
    sc.add_argument("--docs", default=None, help="doc to splice (default: docs/data-quality.md)")
    sc.set_defaults(func=_scope)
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
