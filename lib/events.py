"""
Event and runner contracts between the orchestrator, stress runners, and presenters.
"""

from dataclasses import dataclass, field
import threading
from typing import Protocol

from lib.models import RunResult, TelemetrySample, TestRequest
from lib.smu import RyzenSmuMonitor


class TestEventListener(Protocol):
    """Callback protocol for receiving real-time events during a test run."""

    def on_output_line(self, line: str) -> None:
        """Called for every non-empty sanitized output line of the stress process."""
        ...

    def on_test_verified(self, step_name: str, completed_iterations: int, target_iterations: int) -> None:
        """Called when a test step (e.g. 'FFT 4.5K', 'BBP') is validated by the stress engine."""
        ...

    def on_telemetry_sample(self, sample: TelemetrySample) -> None:
        """Called for every SMU telemetry sample of the tested core taken under full load."""
        ...


class NullListener:
    """Listener ignoring all events."""

    def on_output_line(self, line: str) -> None:
        pass

    def on_test_verified(self, step_name: str, completed_iterations: int, target_iterations: int) -> None:
        pass

    def on_telemetry_sample(self, sample: TelemetrySample) -> None:
        pass


@dataclass
class RunContext:
    """Environment of a single test run: event sink, cancellation token and optional SMU telemetry source."""
    listener: TestEventListener = field(default_factory=NullListener)
    cancel: threading.Event = field(default_factory=threading.Event)
    smu_monitor: RyzenSmuMonitor | None = None


class RunnerProtocol[P](Protocol):
    """Execution contract between the orchestrator and stress runner engines."""

    @property
    def name(self) -> str:
        ...

    def is_available(self) -> bool:
        ...

    def run_test(self, request: TestRequest[P], context: RunContext | None = None) -> RunResult:
        ...


@dataclass(frozen=True)
class Engine[P]:
    """A stress runner paired with its validated parameters."""
    runner: RunnerProtocol[P]
    parameters: P
    profile: str
