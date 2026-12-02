"""Phases 6+7 (#7): the request trail is complete, and the issue templates are admissible.

- Every model, data test, macro and metric traces to an applied Dex plan, a request doc, an
  issue, a pull request and evidence in `.dex/review/`, and is byte-equal to what its last plan
  applied (`choam-nrr trail`); the committed `docs/requests/README.md` is that trail, current.
- The Build and Scope Request issue forms produce bodies in the request document shape Dex
  Enterprise admits from an issue. The Build Request's `expect` values hold exactly against the
  governed metric, queried through Dex on a fresh DuckDB build, as Build's acceptance compares.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from choam_nrr import trail

REPO = Path(__file__).resolve().parents[1]
TEMPLATES = REPO / ".github" / "ISSUE_TEMPLATE"


def form(name: str) -> dict:
    return yaml.safe_load((TEMPLATES / name).read_text())


def request_from(name: str) -> dict:
    """The YAML document Dex Enterprise would read from an issue opened with this form."""
    return yaml.safe_load(trail.issue_body(form(name)))


@pytest.fixture(scope="module")
def record() -> dict:
    return trail.trace(REPO)


def test_the_trail_is_complete(record):
    assert record["complete"], "\n".join(record["problems"])


def test_every_model_test_and_metric_is_covered(record):
    paths = {f["path"] for f in record["files"]}
    for sql in (REPO / "models").rglob("*.sql"):
        assert str(sql.relative_to(REPO)) in paths
    for sql in (REPO / "data_tests").glob("*.sql"):
        assert str(sql.relative_to(REPO)) in paths
    assert {m["metric"] for m in record["metrics"]} == {
        m["name"] for m in yaml.safe_load((REPO / "models" / "semantic.yml").read_text())["metrics"]
    }
    assert all(m["plan"] and m["request"] for m in record["metrics"])
    for f in record["files"]:
        assert f["plans"] and "?" not in f["requests"], f


def test_every_request_names_its_issue_pr_and_evidence(record):
    numbers = [r["number"] for r in record["requests"]]
    assert numbers == sorted(numbers) and len(set(numbers)) == len(numbers)
    for r in record["requests"]:
        assert r["issue"] and r["pr"], r
        assert r["plans"] == [] or r["evidence"] > 0, r


def test_the_index_is_current(record):
    assert (REPO / trail.INDEX).read_text() == trail.render(record), (
        "docs/requests/README.md is stale: run `uv run --frozen choam-nrr trail --write`"
    )


@pytest.fixture
def copy(tmp_path) -> Path:
    for name in ("models", "data_tests", "macros", "seeds", "docs", ".dex"):
        shutil.copytree(REPO / name, tmp_path / name)
    for name in ("dbt_project.yml",):
        shutil.copy2(REPO / name, tmp_path / name)
    assert trail.trace(tmp_path)["complete"]
    return tmp_path


def test_a_hand_edit_breaks_the_trail(copy):
    model = copy / "models" / "marts" / "fct_nrr_account_month.sql"
    model.write_text(model.read_text() + "\n-- tweaked by hand\n")
    problems = trail.trace(copy)["problems"]
    assert problems == [
        "models/marts/fct_nrr_account_month.sql differs from what its last plan p188c041c06 applied"
    ]


def test_a_model_no_plan_wrote_breaks_the_trail(copy):
    (copy / "models" / "marts" / "fct_shadow.sql").write_text("select 1 as x\n")
    assert trail.trace(copy)["problems"] == [
        "models/marts/fct_shadow.sql was written by no applied Dex plan"
    ]


def test_uncited_or_missing_evidence_breaks_the_trail(copy):
    (copy / ".dex" / "review" / "999-orphan.json").write_text("{}\n")
    (copy / ".dex" / "review" / "44-br6-mart-quality-plan.json").unlink()
    problems = trail.trace(copy)["problems"]
    assert ".dex/review/999-orphan.json is cited by no request doc" in problems
    assert "docs/requests/007-mart-data-quality.md: evidence 44-*.json is missing" in problems


def test_a_request_without_its_pr_breaks_the_trail(copy):
    doc = copy / "docs" / "requests" / "006-nrr.md"
    doc.write_text(doc.read_text().replace("| PR | #11 |\n", ""))
    assert trail.trace(copy)["problems"] == ["docs/requests/006-nrr.md: no `PR` row"]


def test_the_cli_reports_the_trail(tmp_path):
    proc = subprocess.run(
        [sys.executable, "-m", "choam_nrr.cli", "trail", "--root", str(REPO)],
        capture_output=True,
        text=True,
        check=False,
    )
    summary = json.loads(proc.stdout)
    assert proc.returncode == 0, summary
    assert summary["complete"] and summary["index_current"]
    assert summary["metrics"] == 34 and summary["requests"] >= 13


# --- issue templates ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["build-request.yml", "scope-request.yml"])
def test_the_request_forms_render_admissible_documents(name):
    spec = form(name)
    inputs = [i for i in spec["body"] if i["type"] != "markdown"]
    # One input: anything else GitHub writes into the body would break the YAML document.
    assert [i["type"] for i in inputs] == ["textarea"]
    assert "render" not in inputs[0]["attributes"]
    body = trail.issue_body(spec)
    assert body.startswith(f"### {inputs[0]['attributes']['label']}\n\n")
    assert trail.admissible(yaml.safe_load(body)) == []


def test_the_build_request_examples_are_admissible():
    text = "\n".join(i["attributes"]["value"] for i in form("build-request.yml")["body"])
    examples = re.findall(r"```yaml\n(.*?)```", text, re.DOTALL)
    kinds = [yaml.safe_load(e)["kind"] for e in examples]
    assert kinds == ["model", "data_quality"]
    for example in examples:
        assert trail.admissible(yaml.safe_load(example)) == []


def test_the_example_requests_name_real_models_and_metrics(record):
    models = {Path(f["path"]).stem for f in record["files"] if f["path"].endswith(".sql")}
    text = "\n".join(i["attributes"]["value"] for i in form("build-request.yml")["body"])
    for example in re.findall(r"```yaml\n(.*?)```", text, re.DOTALL):
        doc = yaml.safe_load(example)
        assert set(doc.get("models", [doc.get("model")])) <= models
    assert request_from("build-request.yml")["metric"] in {m["metric"] for m in record["metrics"]}


@pytest.mark.parametrize(
    ("document", "problem"),
    [
        (
            {"schema_version": 2, "kind": "model", "model": "m", "description": "d"},
            "grain: a list of 1 to 16 names",
        ),
        (
            {"schema_version": 2, "kind": "semantic_metric", "metric": "nrr", "description": "d",
             "policies": ["constant currency"]},
            "`policies` is not a request field (put policies in the description)",
        ),
        (
            {"schema_version": 2, "kind": "semantic_metric", "metric": "nrr", "description": "d",
             "prior_run_id": "run-1"},
            "prior_run_id: an issue body cannot name the run it follows",
        ),
        (
            {"schema_version": 2, "kind": "metric", "metric": "nrr", "description": "d"},
            "kind: 'metric' is none of scope, semantic_metric, model, data_quality",
        ),
        (
            {"schema_version": 2, "kind": "semantic_metric", "metric": "nrr", "description": "d",
             "expect": {"group_by": ["metric_time__month"], "values": [{"key": "k", "value": "1"}]}},
            "expect.values: k has no number",
        ),
        (
            {"schema_version": 1, "kind": "data_quality", "models": ["m"], "rules": ["r"]},
            "schema_version: a Build Request is version 2",
        ),
        ({"kind": "scope", "goal": " "}, "goal: non-empty text"),
    ],
)  # fmt: skip
def test_admission_shape_refuses(document, problem):
    assert problem in trail.admissible(document)


def test_the_other_forms_are_valid():
    bug = form("bug.yml")
    assert bug["labels"] == ["bug"] and all(i.get("id") for i in bug["body"][1:])
    config = form("config.yml")
    assert config["blank_issues_enabled"] is False
    for link in config["contact_links"]:
        path = link["url"].split("/blob/main/", 1)
        if len(path) == 2:
            assert (REPO / path[1]).exists(), link["url"]


# --- dogfood on DuckDB: the stated expectation holds, exactly, through Dex ----------------------


def test_the_build_request_expectation_holds_through_dex(checked, built, truth):
    """What Build's acceptance does with `expect`: query the metric at the stated grouping and
    compare each stated key's value exactly."""
    assert checked["success"], checked["problems"]
    request = request_from("build-request.yml")
    expect = request["expect"]
    proc = subprocess.run(
        [
            str(Path(sys.executable).with_name("dex")),
            "explore",
            "semantic",
            "query",
            request["metric"],
            "--group-by",
            ",".join(expect["group_by"]),
        ],
        cwd=built["workspace"],
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    envelope = json.loads(proc.stdout)
    assert envelope["status"] == "ok", envelope
    data = envelope["data"]
    seen = {row[0]: row[1] for row in data["cells"]}
    for stated in expect["values"]:
        assert seen[stated["key"]] == stated["value"], stated
        month = stated["key"][:7]
        assert truth["series"][month][request["metric"]] == stated["value"]
