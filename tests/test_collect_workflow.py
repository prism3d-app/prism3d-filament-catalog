"""Exercise the hosted collector's publishing and smoke-test commands without GitHub or network access."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(".github/workflows/collect.yml")


@pytest.mark.parametrize("dry", [False, True])
def test_smoke_run_collects_and_strictly_verifies_the_same_snapshot(tmp_path: Path, dry: bool) -> None:
    steps = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["collect"]["steps"]
    (step,) = [item for item in steps if "STALE_DAYS" in item.get("env", {})]
    uv = tmp_path / "uv"
    uv.write_text('#!/bin/sh\nprintf "%s\\n" "$*"\n', encoding="utf-8")
    uv.chmod(0o755)
    result = subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        env={
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "RUNNER_TEMP": str(tmp_path),
            "DRY_RUN": str(dry).lower(),
            "STALE_DAYS": "0",
            "SHEET_BUDGET": "1",
            "STORE_BUDGET": "0",
        },
        check=True,
        capture_output=True,
        text=True,
    )
    collect = "run catalog-collect --stale-days 0 --sheet-budget 1 --store-budget 0"
    snapshot = tmp_path / "collect-snapshots"
    assert result.stdout.splitlines() == (
        [f"{collect} --save {snapshot}", f"run catalog-verify {snapshot / 'ofdb.json'}", "run catalog-errata --check"]
        if dry
        else [collect]
    )


def test_smoke_run_does_not_query_or_rearm_existing_pull_requests(tmp_path: Path) -> None:
    steps = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["collect"]["steps"]
    (step,) = [item for item in steps if item.get("id") == "open"]
    gh = tmp_path / "gh"
    gh.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    gh.chmod(0o755)
    outputs = tmp_path / "outputs"
    subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        env={
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "DRY_RUN": "true",
            "GITHUB_OUTPUT": str(outputs),
        },
        check=True,
    )
    assert outputs.read_text(encoding="utf-8").splitlines() == ["count=0"]
