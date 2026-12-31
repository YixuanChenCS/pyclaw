"""Opt-in real-model acceptance through the same API used by the web UI."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest

from apps.api import APIConfig, create_app
from apps.api.platform_api.adapter import create_local_platform_api_from_config
from services.agent_core import LocalAgentRunnerConfig
from services.execution_runtime import SQLiteExecutionRuntimeRepository


pytestmark = pytest.mark.skipif(
    os.environ.get("AGENT_CORE_RUN_LIVE_TESTS") != "1" or not os.environ.get("OPENAI_API_KEY"),
    reason="requires AGENT_CORE_RUN_LIVE_TESTS=1 and OPENAI_API_KEY",
)
ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("scenario", ["feature", "repair", "approval"])
def test_live_worker_modifies_tests_and_repairs(tmp_path, scenario):
    workspace = tmp_path / "repo"
    workspace.mkdir()
    tests = workspace / "tests" / "unit"
    tests.mkdir(parents=True)
    source = workspace / "math_utils.py"
    source.write_text("def add(a, b):\n    return a - b\n" if scenario == "repair"
                      else "def add(a, b):\n    return a + b\n")
    test_file = tests / "test_math_utils.py"
    test_file.write_text(
        "from math_utils import add\n\n"
        "def test_add():\n    assert add(3, 2) == 5\n    assert add(-3, 2) == -1\n"
        + ("\ndef test_multiply():\n    from math_utils import multiply\n"
           "    assert multiply(3, 4) == 12\n    assert multiply(-3, 4) == -12\n"
           if scenario == "feature" else "")
    )
    original_tests = test_file.read_bytes()
    command = [sys.executable, "-m", "pytest", "tests/unit/test_math_utils.py", "-q"]
    baseline = subprocess.run(command, cwd=workspace, capture_output=True, text=True, timeout=30)
    assert (baseline.returncode == 0) == (scenario == "approval")
    db = tmp_path / "runtime.sqlite3"
    platform = create_local_platform_api_from_config(LocalAgentRunnerConfig(runtime_db_path=str(db)))
    prompt = (
        "Modify only math_utils.py. Do not edit or remove any tests. "
        + ("Add multiply(a,b) returning the product and keep add correct. " if scenario == "feature"
           else "FIRST request human approval; only after approval, add the comment # approved live acceptance at the beginning of math_utils.py, leaving functions unchanged. " if scenario == "approval"
           else "FIRST run the existing test command to observe its failure, THEN fix add(a,b). ")
        + f"Test command argv is {json.dumps(command)}. "
        "Run the tests after editing and complete only when they pass."
    )
    with TestClient(create_app(platform_api=platform, config=APIConfig(
            allowed_workspace_roots=(str(workspace),)))) as client:
        response = client.post("/runs", json={"workspace_path": str(workspace),
            "prompt": prompt, "target_paths": ["math_utils.py"]})
        assert response.status_code == 202, response.text
        run_id = response.json()["run_id"]
        env = dict(os.environ, PYCLAW_API_DB_PATH=str(db), PYCLAW_API_WORKSPACE_ROOTS=str(workspace),
                   AGENT_CORE_MODEL=os.environ.get("AGENT_CORE_LIVE_MODEL", "openai/gpt-4o-mini"),
                   PYTHONPATH=str(ROOT), PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", ""))
        def run_worker():
            with (tmp_path / "worker.log").open("a") as log:
                process = subprocess.Popen([sys.executable, "-m", "apps.worker", "--once"],
                                           cwd=tmp_path, env=env, stdout=log, stderr=subprocess.STDOUT)
                try:
                    assert process.wait(timeout=180) == 0
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=5)

        run_worker()
        if scenario == "approval":
            assert client.get(f"/runs/{run_id}").json()["status"] == "waiting_for_approval"
            assert source.read_text() == "def add(a, b):\n    return a + b\n"
            approval = client.get("/approvals", params={"run_id": run_id}).json()[0]
            decision = client.post(f"/approvals/{approval['approval_id']}/decision", json={"decision": "approved"})
            assert decision.status_code == 202
            assert source.read_text() == "def add(a, b):\n    return a + b\n"
            run_worker()
        run = client.get(f"/runs/{run_id}").json()
        events = client.get(f"/runs/{run_id}/events").json()
        (tmp_path / "result.json").write_text(json.dumps({"run": run, "events": events}, indent=2))
        assert run["status"] == "succeeded", run
    assert test_file.read_bytes() == original_tests, "The agent must not weaken the acceptance tests"
    verified = subprocess.run(command, cwd=workspace, capture_output=True, text=True, timeout=30)
    assert verified.returncode == 0, verified.stdout + verified.stderr
    repository = SQLiteExecutionRuntimeRepository(db)
    session = asyncio.run(repository.load_agent_session(run_id))
    assert any(v.exit_code == 0 and v.kind == "targeted_pytest" for v in session.verification_history)
    if scenario == "repair":
        assert any(e["event_type"] == "command.failed" for e in events), "Must observe failure before repair"
    if scenario == "approval":
        assert source.read_text().startswith("# approved live acceptance\n")
