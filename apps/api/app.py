from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from apps.api.errors import register_error_handlers
from apps.api.operability import install_operability
from apps.api.platform_api.base import PlatformAPI
from apps.api.routes import build_api_router
from apps.api.schemas import APIConfig


_OPENAPI_TAGS = [
    {"name": "health", "description": "Platform and dependency readiness checks."},
    {"name": "runs", "description": "Run creation, listing, state inspection, and cancellation."},
    {"name": "events", "description": "Run event replay and live event streaming."},
    {"name": "approvals", "description": "Human approval inspection and approval decisions."},
    {"name": "artifacts", "description": "Run artifact listing and artifact retrieval."},
    {"name": "deployments", "description": "Deployment trigger requests for completed runs."},
    {"name": "observability", "description": "Audit logs, traces, alerts, and usage reports."},
]

_API_DESCRIPTION = (
    "Thin HTTP control plane for Pyclaw runs, approvals, artifacts, and deployments. "
    "POST /runs enqueues durable work. Run python -m apps.worker separately to claim and execute tasks."
)


def create_app(
    *,
    platform_api: PlatformAPI,
    config: APIConfig | None = None,
    title: str = "Pyclaw API",
) -> FastAPI:
    """Create a thin FastAPI application shell over the platform API."""

    api_config = config or APIConfig()
    app = FastAPI(
        title=title,
        description=_API_DESCRIPTION,
        openapi_tags=_OPENAPI_TAGS,
    )
    app.state.platform_api = platform_api
    app.state.api_config = api_config

    if api_config.cors_allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(api_config.cors_allowed_origins),
            allow_credentials=api_config.api_token is not None,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    register_error_handlers(app)
    install_operability(app, config=api_config)
    app.include_router(build_api_router())
    return app


__all__ = ["create_app"]
