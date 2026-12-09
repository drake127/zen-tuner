"""
Pluggable stress runner engine registry.
"""

from typing import Any

from .base import StressRunner
from .prime95 import Prime95Runner
from .y_cruncher import YCruncherRunner

RUNNER_CLASSES: dict[str, type[StressRunner[Any]]] = {cls.name: cls for cls in (Prime95Runner, YCruncherRunner)}


def get_runner(name: str, **kwargs: Any) -> StressRunner[Any]:
    """Instantiates a stress runner by its identifier name."""
    try:
        return RUNNER_CLASSES[name.lower()](**kwargs)
    except KeyError:
        raise ValueError(f"Unknown runner '{name}'. Available: {list(RUNNER_CLASSES)}") from None
