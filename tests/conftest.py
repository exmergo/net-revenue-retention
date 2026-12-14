from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from choam_nrr.generator import generate
from tests import ci_groups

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


# --- CI groups (tests/ci_groups.py) ---------------------------------------------------------


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("ci groups")
    group.addoption(
        "--ci-group",
        choices=sorted(ci_groups.GROUPS),
        help="run only the tests tests/ci_groups.py assigns to this group",
    )
    group.addoption(
        "--ci-group-report",
        metavar="PATH",
        help="write what was collected, selected and run as JSON, for "
        "scripts/check_test_groups.py to prove the groups cover the suite",
    )


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    config.stash[_COLLECTED] = [item.nodeid for item in items]
    group = config.getoption("--ci-group")
    if group is None:
        return
    keep, drop = [], []
    for item in items:
        path = item.path.relative_to(config.rootpath).as_posix()
        _, sep, rest = item.nodeid.partition("::")
        (keep if ci_groups.group_of(path + sep + rest) == group else drop).append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
    items[:] = keep
    config.stash[_SELECTED] = [item.nodeid for item in keep]


def pytest_runtest_logfinish(nodeid: str) -> None:
    _RAN.append(nodeid)


def pytest_sessionfinish(session: pytest.Session) -> None:
    config = session.config
    report = config.getoption("--ci-group-report")
    if not report:
        return
    collected = config.stash.get(_COLLECTED, [])
    Path(report).write_text(
        json.dumps(
            {
                "group": config.getoption("--ci-group"),
                "python": "{}.{}".format(*sys.version_info[:2]),
                "collected": collected,
                "selected": config.stash.get(_SELECTED, collected),
                "ran": _RAN,
            }
        ),
        encoding="utf-8",
    )


_COLLECTED = pytest.StashKey[list[str]]()
_SELECTED = pytest.StashKey[list[str]]()
_RAN: list[str] = []
