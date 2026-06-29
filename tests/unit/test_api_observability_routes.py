from __future__ import annotations

from fastapi.testclient import TestClient

from apps.api import create_app
from packages.shared_types import HealthCheckResult


class _ObservabilityPlatformAPI:
    async def get_health(self) -> HealthCheckResult:
        return HealthCheckResult(service="platform-api", status="ready")

    async def list_audit_logs(self, *, run_id: str | None = None, limit: int = 100):
        return [
            {
                "audit_id": "audit_1",
                "action": "runs.create",
                "result": "accepted",
                "run_id": run_id or "run_alpha",
            }
        ][:limit]

    async def get_usage_report(self, *, group_by: str = "workspace_id", limit: int = 100):
        return {
            "group_by": group_by,
            "items": [
                {
                    "key": "workspace_alpha",
                    "runs_total": 1,
                    "runs_failed": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "command_count": 2,
                    "approval_count": 1,
                }
            ][:limit],
        }

    async def get_trace(self, trace_id: str):
        if trace_id == "trace_missing":
            return None
        return {"trace_id": trace_id, "spans": [{"span_id": "span_1", "status": "ok"}]}

    async def list_alerts(self):
        return [{"alert_id": "queue-depth", "severity": "warning"}]


def test_observability_routes_return_json():
    app = create_app(platform_api=_ObservabilityPlatformAPI())

    with TestClient(app) as client:
        audit_response = client.get("/audit-logs?run_id=run_alpha")
        usage_response = client.get("/usage?group_by=workspace_id")
        trace_response = client.get("/traces/trace_alpha")
        alerts_response = client.get("/alerts")

    assert audit_response.status_code == 200
    assert audit_response.json()[0]["action"] == "runs.create"
    assert usage_response.status_code == 200
    assert usage_response.json()["items"][0]["command_count"] == 2
    assert trace_response.status_code == 200
    assert trace_response.json()["trace_id"] == "trace_alpha"
    assert alerts_response.status_code == 200
    assert alerts_response.json()[0]["alert_id"] == "queue-depth"


def test_trace_route_returns_404_for_missing_trace():
    app = create_app(platform_api=_ObservabilityPlatformAPI())

    with TestClient(app) as client:
        response = client.get("/traces/trace_missing")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
