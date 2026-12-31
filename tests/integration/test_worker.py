"""Real HTTP handlers and separate worker processes; only model responses are stubbed."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest

from apps.api import APIConfig, create_app
from apps.api.platform_api.adapter import create_local_platform_api_from_config
from packages.shared_types import RunStatus, utc_now
from services.agent_core import FakeModelClient, LocalAgentRunnerConfig
from services.execution_runtime import SQLiteExecutionRuntimeRepository


def _child_main():
    from apps.worker.main import serve
    responses = json.loads(Path(sys.argv[1]).read_text())
    with patch("services.agent_core.bootstrap.build_model_client", return_value=FakeModelClient(responses)):
        asyncio.run(serve(once="--once" in sys.argv, poll_interval=0.03, lease_seconds=1))


@pytest.fixture
def setup(tmp_path):
    workspace = tmp_path / "repo"
    workspace.mkdir()
    (workspace / "app.txt").write_text("before\n")
    db = tmp_path / "state" / "runtime.sqlite3"
    config = LocalAgentRunnerConfig(runtime_db_path=str(db))

    def client():
        return TestClient(create_app(platform_api=create_local_platform_api_from_config(config),
                         config=APIConfig(allowed_workspace_roots=(str(workspace),))))

    return workspace, db, client


def submit(client, workspace):
    response = client.post("/runs", json={"workspace_path": str(workspace),
        "prompt": "Update app.txt", "target_paths": ["app.txt"]})
    assert response.status_code == 202, response.text
    return response.json()["run_id"]


@contextmanager
def worker(db, workspace, responses, *, once=True):
    response_path = db.parent / f"responses-{time.time_ns()}.json"
    response_path.write_text(json.dumps(responses))
    log = response_path.with_suffix(".log")
    env = dict(os.environ, PYCLAW_API_DB_PATH=str(db), PYCLAW_API_WORKSPACE_ROOTS=str(workspace))
    with log.open("w") as output:
        process = subprocess.Popen([sys.executable, "-c",
            "from tests.integration.test_worker import _child_main; _child_main()",
            str(response_path), *(["--once"] if once else [])],
            env=env, stdout=output, stderr=subprocess.STDOUT)
        try:
            yield process
            if once:
                assert process.wait(timeout=20) == 0, log.read_text()
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def wait_for(client, run_id, status, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        run = client.get(f"/runs/{run_id}").json()
        if run["status"] == status:
            return run
        time.sleep(0.03)
    raise AssertionError(f"Expected {status}, got {run}")


def patch_responses(*, approval=False):
    steps = ([{"kind": "approval", "description": "Approve change"}] if approval else [])
    steps += [{"kind": "patch", "description": "Update app.txt", "target_files": ["app.txt"]},
              {"kind": "complete", "description": "Done"}]
    return [{"goal": "Update app.txt", "steps": steps},
            {"path": "app.txt", "search": "before\n", "replace": "after\n"}]


def test_web_submission_executes_in_separate_worker_after_api_restart(setup):
    workspace, db, client_factory = setup
    with client_factory() as client:
        run_id = submit(client, workspace)
    with worker(db, workspace, patch_responses()):
        pass
    with client_factory() as client:
        wait_for(client, run_id, "succeeded")
    assert (workspace / "app.txt").read_text() == "after\n"
    repository = SQLiteExecutionRuntimeRepository(db)
    assert asyncio.run(repository.get_target_paths(run_id)) == ("app.txt",)
    assert asyncio.run(repository.get_run(run_id)).attempt == 1


@pytest.mark.parametrize("approved", [True, False])
def test_approval_is_saved_by_api_and_executed_only_by_new_worker(setup, approved):
    workspace, db, client_factory = setup
    with client_factory() as client:
        run_id = submit(client, workspace)
        with worker(db, workspace, patch_responses(approval=True)):
            pass
        wait_for(client, run_id, "waiting_for_approval")
        approval = client.get("/approvals", params={"run_id": run_id}).json()[0]
        response = client.post(f"/approvals/{approval['approval_id']}/decision",
                               json={"decision": "approved" if approved else "rejected"})
        assert response.status_code == 202, response.text
        assert (workspace / "app.txt").read_text() == "before\n"
    with worker(db, workspace, patch_responses()[1:] if approved else []):
        pass
    with client_factory() as client:
        wait_for(client, run_id, "succeeded" if approved else "failed")
    assert (workspace / "app.txt").read_text() == ("after\n" if approved else "before\n")


def test_expired_claim_before_effects_is_recovered_after_restart(setup):
    workspace, db, client_factory = setup
    with client_factory() as client:
        run_id = submit(client, workspace)
    repository = SQLiteExecutionRuntimeRepository(db)
    asyncio.run(repository.claim_run(run_id, "dead-worker", -1))
    with worker(db, workspace, patch_responses()):
        pass
    assert asyncio.run(repository.get_run(run_id)).status == RunStatus.SUCCEEDED
    assert asyncio.run(repository.get_run(run_id)).attempt == 2


def test_two_workers_do_not_execute_same_submission_twice(setup):
    workspace, db, client_factory = setup
    with client_factory() as client:
        run_id = submit(client, workspace)
    with worker(db, workspace, patch_responses()), worker(db, workspace, patch_responses()):
        pass
    repository = SQLiteExecutionRuntimeRepository(db)
    assert asyncio.run(repository.get_run(run_id)).status == RunStatus.SUCCEEDED
    assert asyncio.run(repository.get_run(run_id)).attempt == 1
    assert (workspace / "app.txt").read_text() == "after\n"


def command_responses(seconds):
    return [{"goal": "Run command", "steps": [
        {"kind": "command", "description": "Run verification"},
        {"kind": "complete", "description": "Done"}]},
        {"command_argv": [sys.executable, "-c", f"import time; time.sleep({seconds}); print('done')"], "cwd": "."}]


def wait_command(repository, run_id):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        events = asyncio.run(repository.list_events(run_id))
        if any(event.event_type.value == "command.started" for event in events):
            return
        time.sleep(0.03)
    raise AssertionError([event.to_dict() for event in events])


def test_heartbeat_keeps_long_command_claim_alive(setup):
    workspace, db, client_factory = setup
    with client_factory() as client:
        run_id = submit(client, workspace)
    repository = SQLiteExecutionRuntimeRepository(db)
    with worker(db, workspace, command_responses(2)):
        wait_command(repository, run_id)
        time.sleep(1.2)
        run = asyncio.run(repository.get_run(run_id))
        assert run.status == RunStatus.RUNNING
        assert run.lease_expires_at > utc_now()
        assert not asyncio.run(repository.recover_stale_runs())
    assert asyncio.run(repository.get_run(run_id)).status == RunStatus.SUCCEEDED


def test_api_cancel_stops_active_command(setup):
    workspace, db, client_factory = setup
    with client_factory() as client:
        run_id = submit(client, workspace)
        with worker(db, workspace, command_responses(30)):
            wait_command(SQLiteExecutionRuntimeRepository(db), run_id)
            response = client.post(f"/runs/{run_id}/cancel")
            assert response.status_code == 202, response.text
            wait_for(client, run_id, "cancelled", timeout=5)


def test_crashed_command_requires_recovery_and_is_not_replayed(setup):
    workspace, db, client_factory = setup
    with client_factory() as client:
        run_id = submit(client, workspace)
        with worker(db, workspace, command_responses(1), once=False) as process:
            repository = SQLiteExecutionRuntimeRepository(db)
            wait_command(repository, run_id)
            process.kill()
            process.wait(timeout=5)
        time.sleep(1.2)
        with worker(db, workspace, []):
            pass
        wait_for(client, run_id, "needs_recovery")
        events = asyncio.run(repository.list_events(run_id))
        assert sum(e.event_type.value == "command.started" for e in events) == 1


def test_cancel_survives_dead_owner_and_blocks_other_workspace_runs(setup):
    workspace, db, client_factory = setup
    with client_factory() as client:
        run_id = submit(client, workspace)
        second_id = submit(client, workspace)
        repository = SQLiteExecutionRuntimeRepository(db)
        asyncio.run(repository.claim_run(run_id, "dead-worker", 1))
        assert client.post(f"/runs/{run_id}/cancel").status_code == 202
        assert asyncio.run(repository.claim_run(second_id, "other-worker", 30)) is None
        time.sleep(1.1)
        with worker(db, workspace, patch_responses()):
            pass
        wait_for(client, run_id, "cancelled")
        wait_for(client, second_id, "succeeded")


def test_worker_rechecks_workspace_allowlist(setup, tmp_path):
    workspace, db, client_factory = setup
    allowed = tmp_path / "other"
    allowed.mkdir()
    with client_factory() as client:
        run_id = submit(client, workspace)
        with worker(db, allowed, []):
            pass
        wait_for(client, run_id, "failed")
    assert (workspace / "app.txt").read_text() == "before\n"


def test_approval_and_resume_checkpoint_commit_atomically(setup):
    from packages.shared_types import ApprovalRequest
    from services.agent_core import AgentAction, AgentActionType, LocalAgentCoreService

    workspace, db, client_factory = setup
    with client_factory() as client:
        run_id = submit(client, workspace)
    repository = SQLiteExecutionRuntimeRepository(db)
    run = asyncio.run(repository.claim_run(run_id, "worker", 30))
    action = AgentAction(type=AgentActionType.REQUEST_APPROVAL, reason="Review", action_id="task-review")
    session = LocalAgentCoreService().create_session(
        run_id=run.run_id, workspace_id=run.workspace_id, user_request=run.prompt, pending_action=action)
    asyncio.run(repository.save_agent_session(session))
    request = ApprovalRequest(run_id=run.run_id, task_id=action.action_id, reason="Review")
    with patch.object(repository, "_save_agent_session_in_tx", side_effect=RuntimeError("interrupted")):
        with pytest.raises(RuntimeError, match="interrupted"):
            asyncio.run(repository.create_approval_request(request))
    assert asyncio.run(repository.get_approval(request.approval_id)) is None
    assert asyncio.run(repository.get_run(run_id)).status == RunStatus.RUNNING
    asyncio.run(repository.create_approval_request(request))
    # No coordinator-side save is needed after this commit, even if its process dies.
    restored = SQLiteExecutionRuntimeRepository(db)
    assert asyncio.run(restored.load_agent_session(run_id)).pending_approval_id == request.approval_id
    assert asyncio.run(restored.get_run(run_id)).status == RunStatus.WAITING_FOR_APPROVAL


def test_repeated_functional_failure_stops_for_review_without_changing_tests(setup):
    workspace, db, client_factory = setup
    source = workspace / "app.py"
    source.write_text("VALUE = 0\n")
    tests = workspace / "tests" / "unit"
    tests.mkdir(parents=True)
    test_file = tests / "test_app.py"
    original_test = "def test_requirement():\n    assert False, 'unsatisfied requirement'\n"
    test_file.write_text(original_test)
    responses = [{"goal": "Implement requirement", "steps": [
        {"kind": "patch", "description": "Implement", "target_files": ["app.py"]},
        {"kind": "complete", "description": "Done"}]}]
    responses.extend({"path": "app.py", "search": f"VALUE = {i}\n", "replace": f"VALUE = {i+1}\n"}
                     for i in range(3))
    with client_factory() as client:
        response = client.post("/runs", json={"workspace_path": str(workspace),
            "prompt": "Implement requirement without modifying tests", "target_paths": ["app.py"]})
        assert response.status_code == 202
        run_id = response.json()["run_id"]
        with worker(db, workspace, responses):
            pass
        wait_for(client, run_id, "waiting_for_approval")
        approvals = client.get("/approvals", params={"run_id": run_id}).json()
        assert len(approvals) == 1
        assert "repeatedly" in approvals[0]["reason"].lower()
        events = client.get(f"/runs/{run_id}/events").json()
        assert any("unsatisfied requirement" in e["payload"].get("stdout", "")
                   for e in events if e["event_type"] == "command.failed")
    session = asyncio.run(SQLiteExecutionRuntimeRepository(db).load_agent_session(run_id))
    assert sum(v.kind == "targeted_pytest" and v.exit_code != 0 for v in session.verification_history) == 3
    assert test_file.read_text() == original_test


def test_verified_repair_can_satisfy_later_planned_patch(setup):
    workspace, db, client_factory = setup
    (workspace / "app.py").write_text("def answer():\n    return 0\n")
    tests = workspace / "tests" / "unit"
    tests.mkdir(parents=True)
    test_file = tests / "test_app.py"
    test_file.write_text("from app import answer\ndef test_answer():\n    assert answer() == 42\n")
    command = {"command_argv": [sys.executable, "-m", "pytest", "tests/unit/test_app.py"]}
    responses = [{"goal": "Fix answer", "steps": [
        {"kind": "command", "description": "Observe failure", "target_files": ["app.py"]},
        {"kind": "patch", "description": "Fix answer", "target_files": ["app.py"]},
        {"kind": "complete", "description": "Done"}]}, command,
        {"path": "app.py", "search": "    return 0\n", "replace": "    return 42\n"}, command,
        {"path": "app.py", "search": "    return 42\n", "replace": "    return 42\n"}]
    with client_factory() as client:
        response = client.post("/runs", json={"workspace_path": str(workspace),
            "prompt": "Fix answer without editing tests", "target_paths": ["app.py"]})
        assert response.status_code == 202
        run_id = response.json()["run_id"]
        with worker(db, workspace, responses):
            pass
        wait_for(client, run_id, "succeeded")
        events = client.get(f"/runs/{run_id}/events").json()
        assert sum(e["event_type"] == "patch.applied" for e in events) == 1
        assert any(e["event_type"] == "command.failed" for e in events)


@pytest.mark.parametrize('limit', ['EXECUTION_RUNTIME_COMMAND_TIMEOUT_SECONDS', 'AGENT_CORE_TASK_TIMEOUT_SECONDS'])
def test_worker_timeout_requires_review_without_replaying(setup, monkeypatch, limit):
    workspace, db, client_factory = setup
    monkeypatch.setenv(limit, '0.5')
    with client_factory() as client:
        run_id = submit(client, workspace)
        with worker(db, workspace, command_responses(30)):
            wait_for(client, run_id, 'needs_recovery')
        with worker(db, workspace, []):
            pass
        wait_for(client, run_id, 'needs_recovery')
    repository = SQLiteExecutionRuntimeRepository(db)
    events = asyncio.run(repository.list_events(run_id))
    assert sum(event.event_type.value == 'command.started' for event in events) == 1
    expected = 'command.timeout' if limit.startswith('EXECUTION_RUNTIME') else 'command.cancelled'
    assert any(event.event_type.value == expected for event in events)
    assert 'time' in asyncio.run(repository.get_recovery_status(run_id)).reason.lower()


def test_expired_approval_deadline_is_preserved_after_worker_restart(setup, monkeypatch):
    import sqlite3
    workspace, db, client_factory = setup
    with client_factory() as client:
        run_id = submit(client, workspace)
        with worker(db, workspace, patch_responses(approval=True)):
            pass
        wait_for(client, run_id, 'waiting_for_approval')
        # Advance beyond the durable deadline without a long wall-clock sleep.
        with sqlite3.connect(db) as connection:
            connection.execute('UPDATE run_deadlines SET deadline = ? WHERE run_id = ?', (time.time() - 1, run_id))
        approval = client.get('/approvals', params={'run_id': run_id}).json()[0]
        assert client.post(f"/approvals/{approval['approval_id']}/decision", json={'decision': 'approved'}).status_code == 202
        monkeypatch.setenv('AGENT_CORE_TASK_TIMEOUT_SECONDS', '9999')
        with worker(db, workspace, []):
            pass
        wait_for(client, run_id, 'failed')
    assert (workspace / 'app.txt').read_text() == 'before\n'
