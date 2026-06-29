from __future__ import annotations

import asyncio
import json
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Iterator, Mapping, Sequence
from uuid import uuid4

from packages.shared_types import (
    FailureRecord,
    HealthCheckResult,
    JSONValue,
    MetricPoint,
    RunEvent,
    RunResult,
    RunStatus,
    TraceSpan,
    utc_now,
)

from .service import OpsObservabilityService

_SENSITIVE_KEYS = frozenset(
    {
        "api_key",
        "authorization",
        "bearer",
        "content",
        "password",
        "prompt",
        "secret",
        "token",
    }
)

_TERMINAL_RUN_STATUSES = {
    RunStatus.CANCELLED.value,
    RunStatus.FAILED.value,
    RunStatus.SUCCEEDED.value,
}


@dataclass(frozen=True, slots=True)
class AuditLogRecord:
    audit_id: str
    created_at: str
    action: str
    result: str
    request_id: str | None = None
    actor: str | None = None
    resource_type: str | None = None
    resource_id: str | None = None
    run_id: str | None = None
    workspace_id: str | None = None
    ip: str | None = None
    user_agent: str | None = None
    payload: Mapping[str, JSONValue] | None = None

    def to_dict(self) -> dict[str, JSONValue]:
        return {
            "audit_id": self.audit_id,
            "created_at": self.created_at,
            "request_id": self.request_id,
            "actor": self.actor,
            "action": self.action,
            "resource_type": self.resource_type,
            "resource_id": self.resource_id,
            "run_id": self.run_id,
            "workspace_id": self.workspace_id,
            "result": self.result,
            "ip": self.ip,
            "user_agent": self.user_agent,
            "payload": dict(self.payload or {}),
        }


class SQLiteOpsObservabilityService(OpsObservabilityService):
    """SQLite-backed observability store for local development and tests."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @property
    def db_path(self) -> Path:
        return self._db_path

    async def publish_event(self, event: RunEvent) -> None:
        await asyncio.to_thread(self._publish_event_sync, event)

    async def record_metric(self, metric: MetricPoint) -> None:
        await asyncio.to_thread(self._record_metric_sync, metric)

    async def record_failure(self, failure: FailureRecord) -> None:
        await asyncio.to_thread(self._record_failure_sync, failure)

    async def start_trace(self, span: TraceSpan) -> str:
        return await asyncio.to_thread(self._start_trace_sync, span)

    async def finish_trace(self, trace_id: str, status: str) -> None:
        await asyncio.to_thread(self._finish_trace_sync, trace_id, status)

    async def record_run_result(self, result: RunResult) -> None:
        await asyncio.to_thread(self._record_run_result_sync, result)

    async def get_health(self) -> HealthCheckResult:
        return await asyncio.to_thread(self._get_health_sync)

    async def record_audit_log(
        self,
        *,
        action: str,
        result: str,
        request_id: str | None = None,
        actor: str | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
        run_id: str | None = None,
        workspace_id: str | None = None,
        ip: str | None = None,
        user_agent: str | None = None,
        payload: Mapping[str, JSONValue] | None = None,
    ) -> AuditLogRecord:
        return await asyncio.to_thread(
            self._record_audit_log_sync,
            action,
            result,
            request_id,
            actor,
            resource_type,
            resource_id,
            run_id,
            workspace_id,
            ip,
            user_agent,
            dict(payload or {}),
        )

    async def list_audit_logs(
        self,
        *,
        run_id: str | None = None,
        limit: int = 100,
    ) -> tuple[AuditLogRecord, ...]:
        return await asyncio.to_thread(self._list_audit_logs_sync, run_id, limit)

    async def get_trace(self, trace_id: str) -> dict[str, JSONValue] | None:
        return await asyncio.to_thread(self._get_trace_sync, trace_id)

    async def get_usage_report(
        self,
        *,
        group_by: str = "workspace_id",
        limit: int = 100,
    ) -> dict[str, JSONValue]:
        return await asyncio.to_thread(self._get_usage_report_sync, group_by, limit)

    async def list_alerts(self) -> tuple[dict[str, JSONValue], ...]:
        return await asyncio.to_thread(self._list_alerts_sync)

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    audit_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    request_id TEXT,
                    actor TEXT,
                    action TEXT NOT NULL,
                    resource_type TEXT,
                    resource_id TEXT,
                    run_id TEXT,
                    workspace_id TEXT,
                    result TEXT NOT NULL,
                    ip TEXT,
                    user_agent TEXT,
                    payload_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_audit_logs_created_at ON audit_logs(created_at);
                CREATE INDEX IF NOT EXISTS idx_audit_logs_run_id ON audit_logs(run_id);

                CREATE TABLE IF NOT EXISTS metric_points (
                    metric_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    value REAL NOT NULL,
                    recorded_at TEXT NOT NULL,
                    tags_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_metric_points_name ON metric_points(name);

                CREATE TABLE IF NOT EXISTS trace_spans (
                    span_id TEXT PRIMARY KEY,
                    trace_id TEXT NOT NULL,
                    parent_span_id TEXT,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    duration_ms REAL,
                    attributes_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_trace_spans_trace_id ON trace_spans(trace_id);

                CREATE TABLE IF NOT EXISTS failure_records (
                    failure_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    run_id TEXT,
                    event_id TEXT,
                    message TEXT NOT NULL,
                    details_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS usage_rollups (
                    bucket_start TEXT NOT NULL,
                    bucket_size TEXT NOT NULL,
                    actor TEXT NOT NULL DEFAULT '',
                    workspace_id TEXT NOT NULL DEFAULT '',
                    model TEXT NOT NULL DEFAULT '',
                    runs_total INTEGER NOT NULL DEFAULT 0,
                    runs_failed INTEGER NOT NULL DEFAULT 0,
                    input_tokens INTEGER NOT NULL DEFAULT 0,
                    output_tokens INTEGER NOT NULL DEFAULT 0,
                    command_count INTEGER NOT NULL DEFAULT 0,
                    approval_count INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (bucket_start, bucket_size, actor, workspace_id, model)
                );
                """
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self._db_path)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def _publish_event_sync(self, event: RunEvent) -> None:
        event_type = str(event.event_type.value if hasattr(event.event_type, "value") else event.event_type)
        run_status = (
            None
            if event.run_status is None
            else str(event.run_status.value if hasattr(event.run_status, "value") else event.run_status)
        )
        tags = {"event_type": event_type}
        if run_status is not None:
            tags["status"] = run_status

        with self._connect() as connection:
            self._insert_metric(connection, "pyclaw_events_total", 1.0, tags, event.created_at)
            if event_type.startswith("command."):
                self._insert_metric(connection, "pyclaw_agent_commands_total", 1.0, tags, event.created_at)
                self._increment_usage(
                    connection,
                    recorded_at=event.created_at,
                    command_count=1,
                    workspace_id=_string_payload(event.payload, "workspace_id"),
                )
            if event_type.startswith("approval."):
                self._insert_metric(connection, "pyclaw_agent_approvals_total", 1.0, tags, event.created_at)
                self._increment_usage(
                    connection,
                    recorded_at=event.created_at,
                    approval_count=1,
                    workspace_id=_string_payload(event.payload, "workspace_id"),
                )
            if event_type in {"run.completed", "run.failed", "run.cancelled"}:
                status_value = run_status or event_type.removeprefix("run.")
                self._insert_metric(
                    connection,
                    "pyclaw_runs_total",
                    1.0,
                    {"status": status_value},
                    event.created_at,
                )
                self._increment_usage(
                    connection,
                    recorded_at=event.created_at,
                    runs_total=1,
                    runs_failed=1 if status_value == "failed" else 0,
                    workspace_id=_string_payload(event.payload, "workspace_id"),
                )
            if event_type == "run.failed":
                self._record_failure_row(
                    connection,
                    FailureRecord(
                        message=event.message or "Run failed.",
                        run_id=event.run_id,
                        event_id=event.event_id,
                        created_at=event.created_at,
                        details={"event_type": event_type, "payload": _redact_mapping(event.payload)},
                    ),
                )

    def _record_metric_sync(self, metric: MetricPoint) -> None:
        with self._connect() as connection:
            self._insert_metric(connection, metric.name, metric.value, dict(metric.tags), metric.recorded_at)

    def _record_failure_sync(self, failure: FailureRecord) -> None:
        with self._connect() as connection:
            self._record_failure_row(connection, failure)

    def _start_trace_sync(self, span: TraceSpan) -> str:
        trace_id = span.trace_id or uuid4().hex
        span_id = uuid4().hex
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO trace_spans (
                    span_id, trace_id, parent_span_id, name, status, started_at, attributes_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    span_id,
                    trace_id,
                    span.parent_span_id,
                    span.name,
                    "running",
                    _serialize_datetime(span.started_at),
                    _json_dumps(_redact_mapping(span.attributes)),
                ),
            )
        return span_id

    def _finish_trace_sync(self, trace_id: str, status: str) -> None:
        finished_at = utc_now()
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT span_id, started_at
                FROM trace_spans
                WHERE span_id = ? OR trace_id = ?
                ORDER BY started_at DESC
                LIMIT 1
                """,
                (trace_id, trace_id),
            ).fetchone()
            if row is None:
                return
            duration_ms = (_parse_datetime(_serialize_datetime(finished_at)) - _parse_datetime(row["started_at"])).total_seconds() * 1000
            connection.execute(
                """
                UPDATE trace_spans
                SET status = ?, finished_at = ?, duration_ms = ?
                WHERE span_id = ?
                """,
                (status, _serialize_datetime(finished_at), round(duration_ms, 3), row["span_id"]),
            )

    def _record_run_result_sync(self, result: RunResult) -> None:
        status_value = str(result.status.value if hasattr(result.status, "value") else result.status)
        recorded_at = result.finished_at or utc_now()
        with self._connect() as connection:
            self._insert_metric(
                connection,
                "pyclaw_runs_total",
                1.0,
                {"status": status_value},
                recorded_at,
            )
            self._increment_usage(
                connection,
                recorded_at=recorded_at,
                runs_total=1,
                runs_failed=1 if status_value == RunStatus.FAILED.value else 0,
            )

    def _get_health_sync(self) -> HealthCheckResult:
        try:
            with self._connect() as connection:
                connection.execute("SELECT 1").fetchone()
                audit_count = connection.execute("SELECT COUNT(*) AS count FROM audit_logs").fetchone()
                metric_count = connection.execute("SELECT COUNT(*) AS count FROM metric_points").fetchone()
                trace_count = connection.execute("SELECT COUNT(*) AS count FROM trace_spans").fetchone()
        except Exception as exc:
            return HealthCheckResult(
                service="ops-observability",
                status="not_ready",
                details={"db": "not_ready", "error": str(exc)},
            )
        return HealthCheckResult(
            service="ops-observability",
            status="ready",
            details={
                "db": "ready",
                "audit_log_count": int(audit_count["count"]),
                "metric_count": int(metric_count["count"]),
                "trace_span_count": int(trace_count["count"]),
            },
        )

    def _record_audit_log_sync(
        self,
        action: str,
        result: str,
        request_id: str | None,
        actor: str | None,
        resource_type: str | None,
        resource_id: str | None,
        run_id: str | None,
        workspace_id: str | None,
        ip: str | None,
        user_agent: str | None,
        payload: Mapping[str, JSONValue],
    ) -> AuditLogRecord:
        record = AuditLogRecord(
            audit_id=uuid4().hex,
            created_at=_serialize_datetime(utc_now()),
            request_id=request_id,
            actor=actor,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            run_id=run_id,
            workspace_id=workspace_id,
            result=result,
            ip=ip,
            user_agent=user_agent,
            payload=_redact_mapping(payload),
        )
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO audit_logs (
                    audit_id, created_at, request_id, actor, action, resource_type,
                    resource_id, run_id, workspace_id, result, ip, user_agent, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.audit_id,
                    record.created_at,
                    record.request_id,
                    record.actor,
                    record.action,
                    record.resource_type,
                    record.resource_id,
                    record.run_id,
                    record.workspace_id,
                    record.result,
                    record.ip,
                    record.user_agent,
                    _json_dumps(record.payload or {}),
                ),
            )
        return record

    def _list_audit_logs_sync(self, run_id: str | None, limit: int) -> tuple[AuditLogRecord, ...]:
        limit = min(max(limit, 1), 500)
        query = "SELECT * FROM audit_logs"
        params: list[object] = []
        if run_id is not None:
            query += " WHERE run_id = ?"
            params.append(run_id)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self._connect() as connection:
            rows = connection.execute(query, tuple(params)).fetchall()
        return tuple(_audit_record_from_row(row) for row in rows)

    def _get_trace_sync(self, trace_id: str) -> dict[str, JSONValue] | None:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT *
                FROM trace_spans
                WHERE trace_id = ? OR span_id = ?
                ORDER BY started_at ASC
                """,
                (trace_id, trace_id),
            ).fetchall()
        if not rows:
            return None
        root_trace_id = str(rows[0]["trace_id"])
        return {
            "trace_id": root_trace_id,
            "spans": [
                {
                    "span_id": row["span_id"],
                    "trace_id": row["trace_id"],
                    "parent_span_id": row["parent_span_id"],
                    "name": row["name"],
                    "status": row["status"],
                    "started_at": row["started_at"],
                    "finished_at": row["finished_at"],
                    "duration_ms": row["duration_ms"],
                    "attributes": _json_loads(row["attributes_json"]),
                }
                for row in rows
            ],
        }

    def _get_usage_report_sync(self, group_by: str, limit: int) -> dict[str, JSONValue]:
        if group_by not in {"actor", "workspace_id", "model"}:
            group_by = "workspace_id"
        limit = min(max(limit, 1), 500)
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT
                    {group_by} AS key,
                    SUM(runs_total) AS runs_total,
                    SUM(runs_failed) AS runs_failed,
                    SUM(input_tokens) AS input_tokens,
                    SUM(output_tokens) AS output_tokens,
                    SUM(command_count) AS command_count,
                    SUM(approval_count) AS approval_count
                FROM usage_rollups
                GROUP BY {group_by}
                ORDER BY runs_total DESC, command_count DESC, approval_count DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return {
            "group_by": group_by,
            "items": [
                {
                    "key": row["key"] or "unknown",
                    "runs_total": int(row["runs_total"] or 0),
                    "runs_failed": int(row["runs_failed"] or 0),
                    "input_tokens": int(row["input_tokens"] or 0),
                    "output_tokens": int(row["output_tokens"] or 0),
                    "command_count": int(row["command_count"] or 0),
                    "approval_count": int(row["approval_count"] or 0),
                }
                for row in rows
            ],
        }

    def _list_alerts_sync(self) -> tuple[dict[str, JSONValue], ...]:
        with self._connect() as connection:
            failure_row = connection.execute("SELECT COUNT(*) AS count FROM failure_records").fetchone()
            running_trace_row = connection.execute(
                "SELECT COUNT(*) AS count FROM trace_spans WHERE status = 'running'"
            ).fetchone()
        alerts: list[dict[str, JSONValue]] = []
        if int(failure_row["count"]) > 0:
            alerts.append(
                {
                    "alert_id": "failure-records-present",
                    "severity": "warning",
                    "message": "Failures have been recorded.",
                    "count": int(failure_row["count"]),
                }
            )
        if int(running_trace_row["count"]) > 0:
            alerts.append(
                {
                    "alert_id": "running-traces-present",
                    "severity": "info",
                    "message": "Trace spans are still running.",
                    "count": int(running_trace_row["count"]),
                }
            )
        return tuple(alerts)

    def _insert_metric(
        self,
        connection: sqlite3.Connection,
        name: str,
        value: float,
        tags: Mapping[str, str],
        recorded_at: datetime,
    ) -> None:
        connection.execute(
            """
            INSERT INTO metric_points (metric_id, name, value, recorded_at, tags_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (uuid4().hex, name, value, _serialize_datetime(recorded_at), _json_dumps(tags)),
        )

    def _record_failure_row(self, connection: sqlite3.Connection, failure: FailureRecord) -> None:
        connection.execute(
            """
            INSERT INTO failure_records (failure_id, created_at, run_id, event_id, message, details_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                uuid4().hex,
                _serialize_datetime(failure.created_at),
                None if failure.run_id is None else str(failure.run_id),
                None if failure.event_id is None else str(failure.event_id),
                failure.message,
                _json_dumps(_redact_mapping(failure.details)),
            ),
        )

    def _increment_usage(
        self,
        connection: sqlite3.Connection,
        *,
        recorded_at: datetime,
        actor: str | None = None,
        workspace_id: str | None = None,
        model: str | None = None,
        runs_total: int = 0,
        runs_failed: int = 0,
        input_tokens: int = 0,
        output_tokens: int = 0,
        command_count: int = 0,
        approval_count: int = 0,
    ) -> None:
        bucket_start = _serialize_datetime(recorded_at.replace(minute=0, second=0, microsecond=0))
        connection.execute(
            """
            INSERT INTO usage_rollups (
                bucket_start, bucket_size, actor, workspace_id, model,
                runs_total, runs_failed, input_tokens, output_tokens, command_count, approval_count
            ) VALUES (?, 'hour', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(bucket_start, bucket_size, actor, workspace_id, model)
            DO UPDATE SET
                runs_total = runs_total + excluded.runs_total,
                runs_failed = runs_failed + excluded.runs_failed,
                input_tokens = input_tokens + excluded.input_tokens,
                output_tokens = output_tokens + excluded.output_tokens,
                command_count = command_count + excluded.command_count,
                approval_count = approval_count + excluded.approval_count
            """,
            (
                bucket_start,
                actor or "",
                workspace_id or "",
                model or "",
                runs_total,
                runs_failed,
                input_tokens,
                output_tokens,
                command_count,
                approval_count,
            ),
        )


def _audit_record_from_row(row: sqlite3.Row) -> AuditLogRecord:
    return AuditLogRecord(
        audit_id=row["audit_id"],
        created_at=row["created_at"],
        request_id=row["request_id"],
        actor=row["actor"],
        action=row["action"],
        resource_type=row["resource_type"],
        resource_id=row["resource_id"],
        run_id=row["run_id"],
        workspace_id=row["workspace_id"],
        result=row["result"],
        ip=row["ip"],
        user_agent=row["user_agent"],
        payload=_json_loads(row["payload_json"]),
    )


def _json_dumps(value: Mapping[str, object]) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _json_loads(value: str) -> dict[str, JSONValue]:
    loaded = json.loads(value)
    return loaded if isinstance(loaded, dict) else {}


def _redact_mapping(value: Mapping[str, object]) -> dict[str, JSONValue]:
    redacted: dict[str, JSONValue] = {}
    for key, item in value.items():
        normalized = str(key).lower()
        if any(sensitive in normalized for sensitive in _SENSITIVE_KEYS):
            redacted[str(key)] = "[redacted]"
        elif isinstance(item, Mapping):
            redacted[str(key)] = _redact_mapping(item)
        elif isinstance(item, (str, int, float, bool)) or item is None:
            redacted[str(key)] = item
        elif isinstance(item, Sequence) and not isinstance(item, (str, bytes, bytearray)):
            redacted[str(key)] = [_redact_value(entry) for entry in item]
        else:
            redacted[str(key)] = str(item)
    return redacted


def _redact_value(value: object) -> JSONValue:
    if isinstance(value, Mapping):
        return _redact_mapping(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [_redact_value(item) for item in value]
    return str(value)


def _string_payload(payload: Mapping[str, JSONValue], key: str) -> str | None:
    value = payload.get(key)
    return value if isinstance(value, str) else None


def _serialize_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.isoformat().replace("+00:00", "Z")


def _parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


__all__ = ["AuditLogRecord", "SQLiteOpsObservabilityService"]
