from __future__ import annotations

import json
from pathlib import Path

import pytest

from choam_nrr.generator import generate

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def generated(tmp_path_factory) -> Path:
    """A fresh generator run in an isolated directory."""
    root = tmp_path_factory.mktemp("gen-a")
    generate(root)
    return root


@pytest.fixture(scope="session")
def truth(generated) -> dict:
    return json.loads((generated / "tests" / "fixtures" / "truth.json").read_text())


@pytest.fixture(scope="session")
def built(generated, tmp_path_factory) -> dict:
    """Dogfood on DuckDB: the fresh raw sources loaded into a warehouse, the repository's dbt
    project copied into a workspace (with a .dex/config.yml pointed at that warehouse) and built
    with `choam-nrr build`."""
    from choam_nrr.build import build, workspace
    from choam_nrr.load import load

    ws = tmp_path_factory.mktemp("ws")
    db = ws / "warehouse" / "analytics.duckdb"
    load(generated, str(db))
    workspace(REPO, ws, db)
    summary = build(ws, str(db))
    return {"workspace": ws, "warehouse": db, "summary": summary}
