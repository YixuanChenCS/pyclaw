"""Service-based CLI with lazy compatibility exports."""

from importlib import import_module

from packages._python_compat import require_supported_python

require_supported_python(component="Pyclaw CLI")

__all__ = [
    "CLIApplication",
    "build_cli_parser",
    "create_cli_application",
    "create_local_cli_application_from_config",
    "create_local_cli_application_from_env",
    "resolve_local_cli_runner_config",
    "main",
]


def __getattr__(name: str):
    if name in __all__:
        value = getattr(import_module(".app", __name__), name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
