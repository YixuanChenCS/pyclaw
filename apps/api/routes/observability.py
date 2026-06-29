from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse

from apps.api.auth import require_permission
from packages.shared_types import ErrorCode

from apps.api.errors import api_http_exception, error_response_doc
from apps.api.platform_api import PlatformAPI
from apps.api.routes._shared import (
    forbidden_response,
    get_platform_api,
    route_responses,
    unauthorized_response,
    validation_error_response,
)


def build_router() -> APIRouter:
    router = APIRouter()

    @router.get(
        "/audit-logs",
        tags=["observability"],
        summary="List audit logs",
        dependencies=[Depends(require_permission("observability:read"))],
        responses=route_responses(
            unauthorized_response(),
            forbidden_response("observability:read"),
            validation_error_response(),
        ),
    )
    async def list_audit_logs(
        run_id: str | None = None,
        limit: int = Query(default=100, ge=1, le=500),
        current_platform_api: PlatformAPI = Depends(get_platform_api),
    ) -> JSONResponse:
        records = await current_platform_api.list_audit_logs(run_id=run_id, limit=limit)
        return JSONResponse(status_code=status.HTTP_200_OK, content=list(records))

    @router.get(
        "/usage",
        tags=["observability"],
        summary="Get usage report",
        dependencies=[Depends(require_permission("observability:read"))],
        responses=route_responses(
            unauthorized_response(),
            forbidden_response("observability:read"),
            validation_error_response(),
        ),
    )
    async def get_usage_report(
        group_by: str = Query(default="workspace_id", pattern="^(actor|workspace_id|model)$"),
        limit: int = Query(default=100, ge=1, le=500),
        current_platform_api: PlatformAPI = Depends(get_platform_api),
    ) -> JSONResponse:
        report = await current_platform_api.get_usage_report(group_by=group_by, limit=limit)
        return JSONResponse(status_code=status.HTTP_200_OK, content=report)

    @router.get(
        "/traces/{trace_id}",
        tags=["observability"],
        summary="Get a trace",
        dependencies=[Depends(require_permission("observability:read"))],
        responses=route_responses(
            unauthorized_response(),
            forbidden_response("observability:read"),
            (
                status.HTTP_404_NOT_FOUND,
                error_response_doc(
                    description="The requested trace does not exist.",
                    code=ErrorCode.NOT_FOUND.value,
                    message="trace not found: trace_missing",
                ),
            ),
        ),
    )
    async def get_trace(
        trace_id: str,
        current_platform_api: PlatformAPI = Depends(get_platform_api),
    ) -> JSONResponse:
        trace = await current_platform_api.get_trace(trace_id)
        if trace is None:
            raise api_http_exception(
                status_code=status.HTTP_404_NOT_FOUND,
                code=ErrorCode.NOT_FOUND.value,
                message=f"trace not found: {trace_id}",
            )
        return JSONResponse(status_code=status.HTTP_200_OK, content=trace)

    @router.get(
        "/alerts",
        tags=["observability"],
        summary="List active alerts",
        dependencies=[Depends(require_permission("observability:read"))],
        responses=route_responses(
            unauthorized_response(),
            forbidden_response("observability:read"),
        ),
    )
    async def list_alerts(
        current_platform_api: PlatformAPI = Depends(get_platform_api),
    ) -> JSONResponse:
        alerts = await current_platform_api.list_alerts()
        return JSONResponse(status_code=status.HTTP_200_OK, content=list(alerts))

    return router


__all__ = ["build_router"]
