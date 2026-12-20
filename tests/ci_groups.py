"""How CI splits the suite into groups that run as parallel jobs.

The one source of truth for the split, as in exmergo/dex: ci.yml builds its matrix from
``GROUPS`` (through ``scripts/check_test_groups.py matrix``) rather than listing the groups
itself, and the same script checks afterwards that the groups that ran add up to the whole
suite. Stdlib only, because that script reads this file without installing the package.

A test belongs to a group by its file unless a prefix names the test itself. Prefixes are
relative to the repository root: a path prefix (a file, or the start of a file name) takes
every test in the files it matches, and ``file::test_name`` takes that one test and its
parameters, never a longer name it happens to begin. The longest prefix that matches decides.
The catch-all takes every test no prefix names, so a new test file runs in ``rest`` until
someone moves it.

Every group pays for its own session fixtures (generate, then build through Dex, about 30s
on a runner), so cut a file test by test only when its tests do not share an expensive module
fixture. ``tests/test_drift.py`` cannot be cut: nearly every test uses ``story``, which lands
November and builds it three times. That one group is the long pole. The figures are seconds
of test time on the 2026-12-04 run, Python 3.12, the slower of the two.
"""

from __future__ import annotations

CATCH_ALL = "rest"

GROUPS: dict[str, tuple[str, ...]] = {
    # November lands, maintain check, reconcile, the reviews (232s; one module fixture).
    "drift": ("tests/test_drift.py",),
    # Every question recipe against truth.json (136s).
    "recipes": ("tests/test_recipes.py",),
    # Raw sources byte for byte, the dbt models and the MetricFlow metrics equal truth (89s).
    "build": (
        "tests/test_generator_truth.py",
        "tests/test_load_duckdb.py",
        "tests/test_models.py",
        "tests/test_metrics.py",
    ),
    # Scope evidence, the request trail, lineage, the revenue export, and every file no prefix
    # names (106s before the export joined).
    CATCH_ALL: (),
}


def matches(nodeid: str, prefix: str) -> bool:
    """Whether ``prefix`` names the test ``nodeid`` (relative, ``/``-separated)."""
    if "::" in prefix:
        return nodeid == prefix or nodeid.startswith(prefix + "[")
    return nodeid.partition("::")[0].startswith(prefix)


def group_of(nodeid: str) -> str:
    """The group the test ``nodeid`` runs in."""
    found = [
        (len(prefix), name)
        for name, prefixes in GROUPS.items()
        for prefix in prefixes
        if matches(nodeid, prefix)
    ]
    return max(found)[1] if found else CATCH_ALL
