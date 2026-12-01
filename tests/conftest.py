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
    """Dogfood on DuckDB: the repository's dbt project copied into a workspace (with a
    .dex/config.yml pointed at its own warehouse), then `choam-nrr build`: the fresh raw sources
    loaded and the project built through `dex transform build --verify`."""
    from choam_nrr.build import build, workspace

    ws = tmp_path_factory.mktemp("ws")
    db = ws / "warehouse" / "analytics.duckdb"
    workspace(REPO, ws, db)
    summary = build(ws, str(db), raw_root=generated)
    return {"workspace": ws, "warehouse": db, "summary": summary}


@pytest.fixture(scope="session")
def checked(built) -> dict:
    """`choam-nrr check` on the built workspace: what every recipe requires before answering."""
    from choam_nrr.lifecycle import check

    assert built["summary"]["success"], built["summary"]
    return check(built["workspace"], str(built["warehouse"]))
