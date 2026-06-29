from __future__ import annotations

from pathlib import Path
import sqlite3
import tempfile
import unittest

from packages.shared_types import (
    EventType,
    MetricPoint,
    RunEvent,
    RunId,
    RunResult,
    RunStatus,
    TraceSpan,
)
from services.ops_observability import SQLiteOpsObservabilityService


class TestSQLiteOpsObservabilityService(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.db_path = Path(self._tmpdir.name) / "observability.sqlite3"
        self.service = SQLiteOpsObservabilityService(self.db_path)

    async def test_records_audit_logs_with_redaction(self):
        record = await self.service.record_audit_log(
            action="runs.create",
            result="accepted",
            request_id="req-123",
            actor="user:alice",
            resource_type="run",
            resource_id="run_alpha",
            run_id="run_alpha",
            workspace_id="ws_alpha",
            payload={"prompt": "secret task", "target_paths": ["apps/api"]},
        )

        records = await self.service.list_audit_logs(run_id="run_alpha")

        self.assertEqual(records, (record,))
        self.assertEqual(
            records[0].payload,
            {"prompt": "[redacted]", "target_paths": ["apps/api"]},
        )

    async def test_derives_metrics_failures_and_usage_from_events(self):
        await self.service.publish_event(
            RunEvent(
                run_id=RunId("run_alpha"),
                event_type=EventType.COMMAND_COMPLETED,
                run_status=RunStatus.RUNNING,
                payload={"workspace_id": "ws_alpha"},
            )
        )
        await self.service.publish_event(
            RunEvent(
                run_id=RunId("run_alpha"),
                event_type=EventType.RUN_FAILED,
                run_status=RunStatus.FAILED,
                message="boom",
                payload={"workspace_id": "ws_alpha"},
            )
        )

        usage = await self.service.get_usage_report(group_by="workspace_id")
        alerts = await self.service.list_alerts()

        self.assertEqual(
            usage["items"],
            [
                {
                    "key": "ws_alpha",
                    "runs_total": 1,
                    "runs_failed": 1,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "command_count": 1,
                    "approval_count": 0,
                }
            ],
        )
        self.assertEqual(alerts[0]["alert_id"], "failure-records-present")

        connection = sqlite3.connect(self.db_path)
        try:
            metric_names = {
                row[0]
                for row in connection.execute("SELECT name FROM metric_points").fetchall()
            }
        finally:
            connection.close()

        self.assertIn("pyclaw_events_total", metric_names)
        self.assertIn("pyclaw_agent_commands_total", metric_names)
        self.assertIn("pyclaw_runs_total", metric_names)

    async def test_records_trace_lifecycle(self):
        span_id = await self.service.start_trace(
            TraceSpan(name="runtime.enqueue_run", attributes={"token": "secret"})
        )
        await self.service.finish_trace(span_id, "ok")

        trace = await self.service.get_trace(span_id)

        self.assertIsNotNone(trace)
        assert trace is not None
        self.assertEqual(trace["spans"][0]["span_id"], span_id)
        self.assertEqual(trace["spans"][0]["status"], "ok")
        self.assertIsNotNone(trace["spans"][0]["duration_ms"])
        self.assertEqual(trace["spans"][0]["attributes"], {"token": "[redacted]"})

    async def test_records_run_results_and_health(self):
        await self.service.record_metric(
            MetricPoint(name="custom.metric", value=3, tags={"kind": "unit"})
        )
        await self.service.record_run_result(
            RunResult(run_id=RunId("run_alpha"), status=RunStatus.SUCCEEDED)
        )

        health = await self.service.get_health()
        usage = await self.service.get_usage_report()

        self.assertEqual(health.status, "ready")
        self.assertEqual(health.details["metric_count"], 2)
        self.assertEqual(usage["items"][0]["runs_total"], 1)
