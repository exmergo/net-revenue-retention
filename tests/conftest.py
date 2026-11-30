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
