from __future__ import annotations

import asyncio
import fcntl
import hashlib
import logging
from pathlib import Path
from uuid import uuid4

from packages.shared_types import RepoContextRequest, RunResult, RunStatus, utc_now
from services.agent_core.models import AgentActionType
from services.execution_runtime.state_machine import TERMINAL_RUN_STATUSES


class RunWorker:
    """One active run per process; SQLite leases coordinate multiple consumers."""

    def __init__(self, *, stack, workspace_store, repo_intelligence, allowed_roots,
                 poll_interval: float = 0.5, lease_seconds: int = 30) -> None:
        if poll_interval <= 0 or lease_seconds < 1:
            raise ValueError("poll_interval must be positive and lease_seconds must be >= 1")
        self.stack = stack
        self.repository = stack.repository
        self.runtime = stack.execution_runtime
        self.store = workspace_store
        self.intelligence = repo_intelligence
        self.allowed_roots = tuple(Path(root).resolve(strict=True) for root in allowed_roots)
        self.poll_interval = poll_interval
        self.lease_seconds = lease_seconds
        self.worker_id = "worker_" + uuid4().hex
        self.runtime.worker_id = self.worker_id
        self.stop = asyncio.Event()

    async def run(self, *, once: bool = False) -> None:
        while not self.stop.is_set():
            await self.repository.recover_stale_runs()
            await self.repository.queue_decided_approvals()
            run = await self.runtime.claim_next_run(self.worker_id, self.lease_seconds)
            if run is not None:
                await self._supervise(run)
            if once:
                return
            if run is None:
                try:
                    await asyncio.wait_for(self.stop.wait(), self.poll_interval)
                except asyncio.TimeoutError:
                    pass

    async def _supervise(self, run) -> None:
        task = asyncio.create_task(self.runtime.run_with_deadline(
            str(run.run_id), lambda: self._execute(run)))
        interval = min(self.poll_interval, self.lease_seconds / 3)
        try:
            while not task.done():
                done, _ = await asyncio.wait({task}, timeout=interval)
                if done:
                    break
                current = await self.repository.get_run(run.run_id)
                if current.status == RunStatus.WAITING_FOR_APPROVAL:
                    # Allow the coordinator to finish saving its pending-approval checkpoint.
                    continue
                if current.status in TERMINAL_RUN_STATUSES:
                    task.cancel()
                    break
                if current.status == RunStatus.CANCELLING:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                    current = await self.repository.get_run(run.run_id)
                    if current.status == RunStatus.CANCELLING:
                        await self.runtime.finalize_run(str(run.run_id), RunResult(
                            run_id=run.run_id, status=RunStatus.CANCELLED))
                    return
                if await self.repository.heartbeat_run(run.run_id, self.worker_id, self.lease_seconds) is None:
                    task.cancel()
                    break
            await asyncio.gather(task, return_exceptions=False)
        except asyncio.CancelledError:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        except Exception as exc:
            logging.exception("Run %s stopped", run.run_id)
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            current = await self.repository.get_run(run.run_id)
            if (current.status == RunStatus.RUNNING and current.worker_id == self.worker_id
                    and current.lease_expires_at and current.lease_expires_at > utc_now()):
                await self.runtime.finalize_run(str(run.run_id), RunResult(
                    run_id=run.run_id, status=RunStatus.FAILED, error_message=str(exc)))
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            current = await self.repository.get_run(run.run_id)
            if (current.status == RunStatus.CANCELLING and current.worker_id == self.worker_id
                    and current.lease_expires_at and current.lease_expires_at > utc_now()):
                await self.runtime.finalize_run(str(run.run_id), RunResult(
                    run_id=run.run_id, status=RunStatus.CANCELLED))

    async def _execute(self, run) -> None:
        workspace = await self.store.get_workspace(run.workspace_id)
        if workspace is None:
            raise ValueError(f"No persisted workspace for {run.workspace_id}; resubmit the task.")
        root = Path(workspace.root_path).resolve(strict=True)
        if not any(root.is_relative_to(allowed) for allowed in self.allowed_roots):
            raise ValueError(f"Workspace is outside configured roots: {root}")
        # A local OS lock also fences a paused process whose SQLite lease has expired.
        lock_dir = self.repository.db_path.parent / "workspace-locks"
        lock_dir.mkdir(exist_ok=True)
        lock_path = lock_dir / (hashlib.sha256(str(root).encode()).hexdigest() + ".lock")
        with lock_path.open("a") as lock:
            while True:
                await self.runtime.assert_worker_ownership(str(run.run_id))
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    await asyncio.sleep(self.poll_interval)
            try:
                await self._drive(run, workspace)
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    async def _drive(self, run, workspace) -> None:
        inspected = await self.intelligence.inspect_workspace(workspace)
        if Path(inspected.root_path).resolve() != Path(workspace.root_path).resolve():
            raise ValueError("Workspace repository root changed; resubmit the task.")
        targets = await self.repository.get_target_paths(str(run.run_id))

        async def context(paths):
            return await self.intelligence.build_context(RepoContextRequest(
                workspace_id=run.workspace_id, run_id=run.run_id,
                prompt=run.prompt, target_paths=tuple(paths)))

        session = await self.repository.load_agent_session(run.run_id)
        if session is None:
            session = self.stack.agent_core.create_session(
                run_id=run.run_id, workspace_id=run.workspace_id,
                user_request=run.prompt, repo_context=await context(targets))
            await self.repository.save_agent_session(session)
        if session.current_plan is None:
            await self.stack.agent_core.create_plan(session)
            session = await self.repository.load_agent_session(run.run_id)
        await self.runtime.assert_worker_ownership(str(run.run_id))
        if session.pending_approval_id:
            approval = await self.repository.get_approval(session.pending_approval_id)
            if approval is None or approval.approved is None:
                raise ValueError("Claimed run has no saved approval decision")
            outcome = await self.stack.coordinator.resume_after_approval(
                str(run.run_id), approved=approval.approved, reviewer=approval.reviewer,
                comment=approval.comment, decision_recorded=True)
        elif session.pending_action and session.pending_action.type == AgentActionType.ASK_CONTEXT:
            outcome = await self.stack.coordinator.resume_after_context(
                str(run.run_id), await context(session.pending_action.requested_context or targets))
        else:
            outcome = await self.stack.coordinator.run(session)
        while outcome.status == "context_requested":
            outcome = await self.stack.coordinator.resume_after_context(
                str(run.run_id), await context(outcome.requested_context or targets))
        current = await self.repository.get_run(run.run_id)
        if current.status == RunStatus.RUNNING:
            await self.runtime.assert_worker_ownership(str(run.run_id))
            if outcome.status in {"completed", "summarized", "failed"}:
                await self.runtime.finalize_run(str(run.run_id), RunResult(
                    run_id=run.run_id,
                    status=RunStatus.FAILED if outcome.status == "failed" else RunStatus.SUCCEEDED,
                    error_message=(outcome.session.failure_history[-1].message
                                   if outcome.session.failure_history else None)))
        logging.info("Run %s: %s", run.run_id, outcome.status)
