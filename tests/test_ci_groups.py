"""tests/ci_groups.py: every prefix names a real file, once, and the split assigns as written."""

from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

from tests import ci_groups

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "check_test_groups.py"


def test_no_prefix_sits_in_two_groups():
    counts = Counter(p for prefixes in ci_groups.GROUPS.values() for p in prefixes)
    assert [p for p, n in counts.items() if n > 1] == []


def test_every_prefix_names_a_test_file():
    files = {p.relative_to(REPO).as_posix() for p in (REPO / "tests").glob("test_*.py")}
    for prefixes in ci_groups.GROUPS.values():
        for prefix in prefixes:
            path = prefix.partition("::")[0]
            assert any(f.startswith(path) for f in files), prefix


def test_the_catch_all_is_a_group_and_takes_unnamed_files():
    assert ci_groups.CATCH_ALL in ci_groups.GROUPS
    assert ci_groups.group_of("tests/test_brand_new.py::test_x") == ci_groups.CATCH_ALL
    assert ci_groups.group_of("tests/test_drift.py::test_x[a]") == "drift"


def test_a_test_prefix_takes_its_parameters_but_not_a_longer_name():
    prefix = "tests/test_recipes.py::test_headline"
    assert ci_groups.matches("tests/test_recipes.py::test_headline[2026-10]", prefix)
    assert not ci_groups.matches("tests/test_recipes.py::test_headline_tells_the_story", prefix)


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False
    )


def test_matrix_lists_every_group():
    assert json.loads(run("matrix").stdout) == list(ci_groups.GROUPS)


def report(path: Path, group: str, collected: list[str], selected: list[str], ran=None) -> None:
    path.write_text(
        json.dumps(
            {
                "group": group,
                "python": "3.12",
                "collected": collected,
                "selected": selected,
                "ran": selected if ran is None else ran,
            }
        )
    )


def test_verify_passes_a_whole_split_and_fails_a_lost_test(tmp_path):
    names = list(ci_groups.GROUPS)
    whole = [f"t::{g}" for g in names]
    for g in names:
        report(tmp_path / f"{g}.json", g, whole, [f"t::{g}"])
    assert run("verify", str(tmp_path)).returncode == 0

    report(tmp_path / f"{names[0]}.json", names[0], whole, [f"t::{names[0]}"], ran=[])
    failed = run("verify", str(tmp_path))
    assert failed.returncode == 1
    assert "did not run" in failed.stderr

    (tmp_path / f"{names[-1]}.json").unlink()
    assert "reported 0 times" in run("verify", str(tmp_path)).stderr
