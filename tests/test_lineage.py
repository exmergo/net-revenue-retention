"""The deep-dive lineage (docs/lineage.md, docs/lineage.html) is dbt's manifest, current.

A fresh build's manifest regenerates both files byte for byte, so a model, test or metric
change that is not followed by `choam-nrr lineage --write` fails here. The hand-written parts of
the generator (which rule each node implements, which stage each intermediate model is in) must
name real nodes, and every node and edge of the manifest must be drawn.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from choam_nrr import lineage

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def manifest(built) -> dict:
    assert built["summary"]["success"], built["summary"]
    return json.loads(lineage.find_manifest(built["workspace"]).read_text())


@pytest.fixture(scope="module")
def graph(manifest) -> dict:
    truth = json.loads((REPO / "tests" / "fixtures" / "truth.json").read_text())
    return lineage.load_graph(manifest, truth)


def test_committed_files_are_current(built):
    out = lineage.render(REPO, lineage.find_manifest(built["workspace"]))
    for path, text in out.items():
        assert (REPO / path).read_text() == text, (
            f"{path} is stale: run `uv run --frozen choam-nrr lineage --write` after a build"
        )


def test_every_manifest_node_and_edge_is_drawn(manifest, graph):
    ids = {n["id"] for n in graph["nodes"]}
    expected = {lineage._id(u) for u in manifest["sources"]}
    expected |= {
        lineage._id(u)
        for u, n in manifest["nodes"].items()
        if n["resource_type"] in ("model", "seed")
    }
    expected |= {lineage._id(u) for u in manifest["semantic_models"]}
    expected |= {lineage._id(u) for u in manifest["metrics"]}
    assert ids == expected

    edges = {tuple(e) for e in graph["edges"]}
    for kind in ("nodes", "semantic_models", "metrics"):
        for u, n in manifest[kind].items():
            if kind == "nodes" and n["resource_type"] not in ("model", "seed"):
                continue
            for p in (n.get("depends_on") or {}).get("nodes", []):
                assert (lineage._id(p), lineage._id(u)) in edges


def test_tests_are_attached(manifest, graph):
    tests = [n for n in manifest["nodes"].values() if n["resource_type"] == "test"]
    attached = {t["name"] for n in graph["nodes"] for t in n["tests"]}
    assert attached == {t["name"] for t in tests}


def test_hand_written_knowledge_names_real_nodes(graph):
    ids = {n["id"] for n in graph["nodes"]}
    assert set(lineage.POLICY) <= ids
    assert set(lineage.STAGES) <= ids
    assert set(lineage.CALENDAR) <= ids
    intermediate = {
        n["id"] for n in graph["nodes"] if n["layer"] == "intermediate" and not n["calendar"]
    }
    assert intermediate == set(lineage.STAGES), "every intermediate model needs a stage"
    anchors = set(
        re.findall(r"^## (.+)$", (REPO / "docs" / "definition.md").read_text(), re.MULTILINE)
    )
    slugs = {re.sub(r"[^a-z0-9 -]", "", a.lower()).replace(" ", "-") for a in anchors}
    for _label, anchor in lineage._D.values():
        assert anchor in slugs, f"docs/definition.md has no section #{anchor}"


def test_billing_only_path(graph):
    naive = {n["name"] for n in graph["nodes"] if n["billing_only"]}
    assert naive == {
        "fct_arr_naive_monthly",
        "naive_customer_month",
        "arr_naive",
        "naive_base_arr",
        "naive_retained_arr",
        "nrr_naive",
    }


def test_page_is_self_contained():
    page = (REPO / "docs" / "lineage.html").read_text()
    assert not re.search(r"<(script|link|img)[^>]+(src|href)=", page), "no external resources"
    for url in re.findall(r"https?://[^\s\"'<>)]+", page):
        assert url.startswith(
            (
                "https://github.com/exmergo/",
                "https://exmergo.github.io/",
                "http://www.w3.org/2000/svg",
            )
        ), url
    data = page.split('<script id="lineage" type="application/json">')[1].split("</script>")[0]
    assert len(json.loads(data)["nodes"]) > 0
