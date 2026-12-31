from __future__ import annotations

import argparse
import asyncio
import logging
import signal

from apps.api.config import load_api_config_from_env, load_runtime_config_from_env
from services.agent_core import build_local_agent_runner_stack
from services.execution_runtime.workspaces import SQLiteWorkspaceRepoStore
from services.ops_observability import SQLiteOpsObservabilityService
from services.repo_intelligence import LocalRepoIntelligenceService

from .runner import RunWorker


async def serve(*, once: bool = False, poll_interval: float = 0.5, lease_seconds: int = 30) -> None:
    config = load_runtime_config_from_env()
    store = SQLiteWorkspaceRepoStore(config.runtime_db_path)
    intelligence = LocalRepoIntelligenceService()
    stack = build_local_agent_runner_stack(config=config, repo_store=store, repo_intelligence=intelligence)
    stack.execution_runtime.set_observability(
        SQLiteOpsObservabilityService(stack.repository.db_path.parent / "observability.sqlite3")
    )
    worker = RunWorker(stack=stack, workspace_store=store, repo_intelligence=intelligence,
                       allowed_roots=load_api_config_from_env().allowed_workspace_roots,
                       poll_interval=poll_interval, lease_seconds=lease_seconds)
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signum, worker.stop.set)
    logging.info("Worker %s watching %s", worker.worker_id, stack.repository.db_path.resolve())
    await worker.run(once=once)


def main() -> None:
    parser = argparse.ArgumentParser(description="Execute queued web/API coding-agent tasks.")
    parser.add_argument("--once", action="store_true", help="Process at most one eligible run and exit.")
    parser.add_argument("--poll-interval", type=float, default=0.5)
    parser.add_argument("--lease-seconds", type=int, default=30)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(serve(once=args.once, poll_interval=args.poll_interval, lease_seconds=args.lease_seconds))
