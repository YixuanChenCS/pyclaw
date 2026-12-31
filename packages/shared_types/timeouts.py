"""Shared execution timeout contract."""
import math


class ExecutionTimeout(TimeoutError):
    """Execution stopped at a configured time boundary; do not retry automatically."""


def positive_seconds(value, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a positive finite number")
    try:
        result = float(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{name} must be a positive finite number") from exc
    if not math.isfinite(result) or result <= 0:
        raise ValueError(f"{name} must be a positive finite number")
    return result
