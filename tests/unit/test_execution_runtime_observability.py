from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from packages.shared_types import RunRequest, SessionId, WorkspaceId
from services.execution_runtime import LocalExecutionRuntimeService, SQLiteExecutionRuntimeRepository
from services.ops_observability import SQLiteOpsObservabilityService


class TestExecutionRuntimeObservability(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.root = Path(self._tmpdir.name)
        self.repository = SQLiteExecutionRuntimeRepository(self.root / "runtime.sqlite3")
        self.observability = SQLiteOpsObservabilityService(self.root / "observability.sqlite3")
        self.runtime = LocalExecutionRuntimeService(
            repository=self.repository,
            observability=self.observability,
            stream_poll_interval=0.01,
        )

    async def test_runtime_publishes_persisted_events_to_observability(self):
        run_id = await self.runtime.enqueue_run(
            RunRequest(
                workspace_id=WorkspaceId("workspace_alpha"),
                session_id=SessionId("session_alpha"),
                prompt="do work",
            )
        )
        await self.runtime.cancel_run(run_id, reason="not needed")

        health = await self.observability.get_health()
        usage = await self.observability.get_usage_report()

        self.assertEqual(health.status, "ready")
        self.assertEqual(health.details["metric_count"], 4)
        self.assertEqual(usage["items"][0]["runs_total"], 1)
