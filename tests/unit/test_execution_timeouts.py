"""Timeouts must stop work, preserve side effects, and survive process recreation."""
import asyncio
import os
from pathlib import Path
import sys
import tempfile
import unittest

from packages.shared_types import CommandRequest, RunRequest, RunStatus, Session, Workspace
from packages.shared_types.timeouts import ExecutionTimeout
from services.agent_core.bootstrap import resolve_local_agent_runner_config
from services.agent_core.model_client import LLMProviderModelClient
from services.execution_runtime import LocalExecutionRuntimeService, SQLiteExecutionRuntimeRepository
from services.agent_core import bootstrap

class TestTimeoutConfig(unittest.TestCase):
    def test_defaults_and_file_precedence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.agent_core.yml').write_text('agent_core:\n  model:\n    request_timeout_seconds: 4\n  task_timeout_seconds: 8\nexecution_runtime:\n  command_timeout_seconds: 2\n')
            default = resolve_local_agent_runner_config(env={})
            self.assertEqual((default.command_timeout_seconds, default.model.request_timeout_seconds, default.task_timeout_seconds), (300, 120, 1800))
            config = resolve_local_agent_runner_config(workspace_root=root, env={
                'AGENT_CORE_MODEL_TIMEOUT_SECONDS': '5', 'AGENT_CORE_TASK_TIMEOUT_SECONDS': '9',
                'EXECUTION_RUNTIME_COMMAND_TIMEOUT_SECONDS': '3'})
            self.assertEqual((config.command_timeout_seconds, config.model.request_timeout_seconds, config.task_timeout_seconds), (2, 4, 8))
            from apps.cli.app import resolve_local_cli_runner_config
            cli = resolve_local_cli_runner_config([
                '--command-timeout-seconds', '12', '--model-timeout-seconds', '14',
                '--task-timeout-seconds', '18', 'agent-plan', '--workspace', str(root),
                '--prompt', 'plan'], env={})
            self.assertEqual((cli.command_timeout_seconds, cli.model.request_timeout_seconds, cli.task_timeout_seconds), (12, 14, 18))

    def test_reject_invalid_limits(self):
        for key in ('AGENT_CORE_MODEL_TIMEOUT_SECONDS', 'AGENT_CORE_TASK_TIMEOUT_SECONDS', 'EXECUTION_RUNTIME_COMMAND_TIMEOUT_SECONDS'):
            for value in ('0', '-1', 'nan', 'inf', 'abc'):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    resolve_local_agent_runner_config(env={key: value})


class TestExecutionTimeouts(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.workspace = Workspace(root_path=str(self.root))
        workspace = self.workspace
        class Store:
            async def get_workspace(self, workspace_id):
                return workspace
        self.repository = SQLiteExecutionRuntimeRepository(self.root / 'runtime.db')
        self.runtime = LocalExecutionRuntimeService(repository=self.repository, repo_store=Store(),
            command_timeout_seconds=.1, task_timeout_seconds=.3)
        self.run_id = await self.runtime.enqueue_run(RunRequest(workspace_id=workspace.workspace_id,
            session_id=Session(workspace_id=workspace.workspace_id).session_id, prompt='timeout test'))
        await self.runtime.claim_next_run('test-worker', 30)

    async def asyncTearDown(self):
        self.temp.cleanup()

    async def test_model_request_cancels_provider_and_fails_without_effects(self):
        stopped = asyncio.Event()
        class Provider:
            async def complete(self, *args, **kwargs):
                try:
                    await asyncio.sleep(10)
                finally:
                    stopped.set()
        client = LLMProviderModelClient(provider=Provider(), model='fake', request_timeout_seconds=.02)
        with self.assertRaisesRegex(ExecutionTimeout, 'Model request'):
            await self.runtime.run_with_deadline(self.run_id, lambda: client.complete_json('hello'))
        self.assertTrue(stopped.is_set())
        self.assertEqual((await self.repository.get_run(self.run_id)).status, RunStatus.FAILED)

    async def test_default_command_timeout_preserves_output_and_requires_review(self):
        result = await self.runtime.execute_command(CommandRequest(run_id=self.run_id, task_id='cmd',
            argv=(sys.executable, '-c', "import time; print('started', flush=True); time.sleep(10)")))
        self.assertTrue(result.timed_out)
        self.assertIn('started', result.stdout)
        self.assertEqual((await self.repository.get_run(self.run_id)).status, RunStatus.NEEDS_RECOVERY)
        self.assertIn('Command timed out', (await self.repository.get_recovery_status(self.run_id)).reason)
        await self.repository.recover_stale_runs()
        self.assertIsNone(await self.repository.claim_next_run('another', 30))

    async def test_total_deadline_stops_command_before_its_own_timeout(self):
        self.runtime.command_timeout_seconds = 10
        marker = self.root / 'must-not-exist'
        async def operation():
            await self.runtime.execute_command(CommandRequest(run_id=self.run_id, task_id='cmd',
                argv=(sys.executable, '-c', f"import time; from pathlib import Path; time.sleep(1); Path({str(marker)!r}).touch()")))
        with self.assertRaisesRegex(ExecutionTimeout, 'total time'):
            await self.runtime.run_with_deadline(self.run_id, operation)
        self.assertEqual((await self.repository.get_run(self.run_id)).status, RunStatus.NEEDS_RECOVERY)
        await asyncio.sleep(1)
        self.assertFalse(marker.exists())
        events = await self.repository.list_events(self.run_id)
        self.assertIn('command.cancelled', [event.event_type for event in events])

    async def test_recreated_runtime_cannot_reset_expired_deadline(self):
        deadline = await self.repository.get_or_create_deadline(self.run_id, .02)
        await asyncio.sleep(.03)
        repository = SQLiteExecutionRuntimeRepository(self.repository.db_path)
        self.assertEqual(await repository.get_or_create_deadline(self.run_id, 999), deadline)
        runtime = LocalExecutionRuntimeService(repository=repository, task_timeout_seconds=999)
        called = False
        async def operation():
            nonlocal called
            called = True
        with self.assertRaises(ExecutionTimeout):
            await runtime.run_with_deadline(self.run_id, operation)
        self.assertFalse(called)
        self.assertEqual((await repository.get_run(self.run_id)).status, RunStatus.FAILED)

    @unittest.skipUnless(os.name == 'posix', 'POSIX process group containment')
    async def test_timeout_kills_descendant_holding_output_pipe(self):
        marker = self.root / 'child-marker'
        child = f"import time; from pathlib import Path; time.sleep(1); Path({str(marker)!r}).touch()"
        parent = f"import subprocess,sys; subprocess.Popen([sys.executable, '-c', {child!r}])"
        result = await self.runtime.execute_command(CommandRequest(run_id=self.run_id, task_id='cmd',
            argv=(sys.executable, '-c', parent)))
        self.assertTrue(result.timed_out)
        await asyncio.sleep(1)
        self.assertFalse(marker.exists())

    async def test_cli_total_timeout_returns_recovery_exit_code(self):
        from unittest.mock import patch
        from apps.cli.app import create_local_cli_application_from_config
        from services.agent_core import FakeModelClient, LocalAgentRunnerConfig
        responses = [
            {'goal': 'verify', 'steps': [{'kind': 'command', 'description': 'verify'}, {'kind': 'complete', 'description': 'done'}]},
            {'command_argv': [sys.executable, '-c', 'import time; time.sleep(30)'], 'cwd': '.'},
        ]
        config = LocalAgentRunnerConfig(runtime_db_path=str(self.root / 'cli.db'), task_timeout_seconds=.5)
        with patch.object(bootstrap,'build_model_client',return_value=FakeModelClient(responses)):
            cli = create_local_cli_application_from_config(config)
        code = await cli.run(['agent-run', '--workspace', str(self.root), '--prompt', 'verify'])
        self.assertEqual(code, 3)
        runs = await SQLiteExecutionRuntimeRepository(self.root / 'cli.db').list_runs()
        self.assertEqual(runs[0].status, RunStatus.NEEDS_RECOVERY)

    async def test_model_timeout_after_patch_retains_rollback(self):
        from packages.shared_types import PatchProposal, RecoveryState
        source = self.root / 'app.txt'
        source.write_text('before\n')
        async def operation():
            await self.runtime.apply_patch(self.run_id, PatchProposal(
                run_id=self.run_id, task_id='patch', target_paths=('app.txt',),
                unified_diff='--- a/app.txt\n+++ b/app.txt\n@@ -1 +1 @@\n-before\n+after\n'))
            raise ExecutionTimeout('Model request timed out after 120s')
        with self.assertRaises(ExecutionTimeout):
            await self.runtime.run_with_deadline(self.run_id, operation)
        recovery = await self.repository.get_recovery_status(self.run_id)
        self.assertEqual(recovery.recovery_state, RecoveryState.ROLLBACK_AVAILABLE)
        self.assertEqual(recovery.rollback_task_id, 'patch')
        self.assertEqual(source.read_text(), 'after\n')
        await self.runtime.rollback_task(self.run_id, 'patch')
        self.assertEqual(source.read_text(), 'before\n')

    async def test_timeout_during_patch_before_completion_event_requires_recovery(self):
        from packages.shared_types import EventType, RunEvent, RecoveryState
        source = self.root / 'app.txt'
        await self.repository.save_patch_snapshot(run_id=self.run_id, task_id='patch',
            relative_path='app.txt', existed_before=True, content='before\n')
        await self.repository.append_event_with_sequence(self.run_id, RunEvent(
            run_id=self.run_id, task_id='patch', event_type=EventType.AGENT_MESSAGE,
            payload={'kind': 'patch.started'}))
        source.write_text('partially written\n')
        await self.runtime.record_timeout(self.run_id, 'Task total time limit exceeded')
        self.assertEqual((await self.repository.get_run(self.run_id)).status, RunStatus.NEEDS_RECOVERY)
        self.assertEqual((await self.repository.get_recovery_status(self.run_id)).recovery_state,
                         RecoveryState.ROLLBACK_AVAILABLE)
        await self.runtime.rollback_task(self.run_id, 'patch')
        self.assertEqual(source.read_text(), 'before\n')
