from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import AsyncMock, patch

import pytest

from apps.cli.app import main


@pytest.mark.parametrize("module", ["apps.cli", "apps.cli.app"])
def test_module_entrypoints_show_service_commands_without_runpy_warning(module):
    result = subprocess.run(
        [sys.executable, "-W", "error::RuntimeWarning", "-m", module, "--help"],
        cwd=Path(__file__).resolve().parents[2],
        env={**os.environ, "LITELLM_LOCAL_MODEL_COST_MAP": "True"},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    for command in ("agent-plan", "agent-run", "agent-patch"):
        assert command in result.stdout


@pytest.mark.parametrize("exit_code", [0, 1, 2, 3])
def test_console_entrypoint_preserves_runner_exit_code(exit_code):
    argv = ["agent-run", "--workspace", ".", "--prompt", "Inspect this repo"]
    with patch("apps.cli.app._main", new_callable=AsyncMock, return_value=exit_code) as runner:
        assert main(argv) == exit_code
    runner.assert_awaited_once_with(argv)
