from __future__ import annotations

import sqlite3

from fastapi.testclient import TestClient

from apps.api import APIConfig, create_app
from apps.api.platform_api.adapter import create_local_platform_api_from_config
from services.agent_core import LocalAgentRunnerConfig


def test_factory_wires_persistence_and_observability(tmp_path):
    """The canonical factory must build a usable API with the requested DB."""
    db_path = tmp_path / "state" / "runtime.sqlite3"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "app.py").write_text("print('hello')\n")
    platform = create_local_platform_api_from_config(
        LocalAgentRunnerConfig(runtime_db_path=str(db_path)),
    )
    app = create_app(
        platform_api=platform,
        config=APIConfig(allowed_workspace_roots=(str(workspace),)),
    )
    with TestClient(app) as client:
        response = client.post("/runs", json={
            "workspace_path": str(workspace),
            "prompt": "Inspect app.py",
            "target_paths": ["app.py"],
        })
        assert response.status_code == 202, response.text
        run_id = response.json()["run_id"]
        run = client.get(f"/runs/{run_id}")
        assert run.status_code == 200
        assert run.json()["status"] == "queued"
        events = client.get(f"/runs/{run_id}/events")
        assert events.status_code == 200
        assert "run.queued" in events.text

    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1
    assert (db_path.parent / "observability.sqlite3").is_file()
