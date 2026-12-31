"""Run with an isolated wheel installation, from outside the source checkout.

Example: /tmp/pyclaw-wheel/bin/python /path/to/repo/scripts/smoke_installed_package.py
This checks actual installed resources and entrypoints without calling an LLM.
"""

from __future__ import annotations

from importlib import metadata, resources, util
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main() -> None:
    checkout = Path(__file__).resolve().parents[1]
    assert not Path.cwd().is_relative_to(checkout), "Run this check outside the checkout"
    assert util.find_spec("pyclaw") is None, "The retired package must not be importable"

    import apps.cli.app
    import packages
    from services.repo_intelligence.repomap import RepoMap

    assert util.find_spec("apps.dashboard") is None, "The unused dashboard skeleton must not ship"
    assert not Path(apps.cli.app.__file__).resolve().is_relative_to(checkout)
    assert packages.__version__ == metadata.version("pyclaw")
    assert not metadata.metadata("pyclaw").get_all("Provides-Extra"), "Retired extras must not ship"
    entry = next(
        ep for ep in metadata.distribution("pyclaw").entry_points
        if ep.group == "console_scripts" and ep.name == "pyclaw"
    )
    assert entry.load() is apps.cli.app.main

    query_root = resources.files("services.repo_intelligence").joinpath("queries")
    for directory in ("tree-sitter-languages", "tree-sitter-language-pack"):
        query_dir = query_root.joinpath(directory)
        assert any(path.name.endswith(".scm") for path in query_dir.iterdir())

    class Model:
        def token_count(self, text):
            return max(1, len(text) // 4)

    class IO:
        def read_text(self, filename):
            return Path(filename).read_text(encoding="utf-8")

        def tool_output(self, *args):
            pass

        def tool_warning(self, message):
            raise AssertionError(message)

        def tool_error(self, message):
            raise AssertionError(message)

    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "calculator.py"
        source.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        repo_map = RepoMap(root=directory, main_model=Model(), io=IO())
        try:
            tags = list(repo_map.get_tags(str(source), source.name))
            assert any(tag.name == "add" and tag.kind == "def" for tag in tags)
            rendered = repo_map.get_repo_map([], [str(source)])
            assert rendered and "add" in rendered and "calculator.py" in rendered
        finally:
            repo_map.close()

    bin_dir = Path(sys.executable).parent
    console = bin_dir / ("pyclaw.exe" if os.name == "nt" else "pyclaw")
    env = {**os.environ, "LITELLM_LOCAL_MODEL_COST_MAP": "True"}
    server = subprocess.run(
        [sys.executable, "-m", "uvicorn", "--version"],
        env=env, text=True, capture_output=True, timeout=30,
    )
    assert server.returncode == 0, server.stderr
    with tempfile.TemporaryDirectory() as directory:
        api_env = {
            **env,
            "PYCLAW_API_WORKSPACE_ROOTS": directory,
            "PYCLAW_API_DB_PATH": str(Path(directory) / "runtime.sqlite3"),
        }
        api = subprocess.run(
            [sys.executable, "-c", "from apps.api.main import app; assert app.title == 'Pyclaw API'"],
            cwd=directory, env=api_env, text=True, capture_output=True, timeout=30,
        )
        assert api.returncode == 0, api.stderr

    for command in ([str(console)], [sys.executable, "-m", "apps.cli"]):
        help_result = subprocess.run(
            [*command, "--help"], env=env, text=True, capture_output=True, timeout=30,
        )
        assert help_result.returncode == 0, help_result.stderr
        assert "agent-patch" in help_result.stdout
        assert "RuntimeWarning" not in help_result.stderr
        version_result = subprocess.run(
            [*command, "--version"], env=env, text=True, capture_output=True, timeout=30,
        )
        assert version_result.returncode == 0, version_result.stderr
        assert metadata.version("pyclaw") in version_result.stdout

    print("Installed wheel OK: CLI, API bootstrap, uvicorn, version metadata, query resources and RepoMap")


if __name__ == "__main__":
    main()
