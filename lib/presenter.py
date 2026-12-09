"""
Presentation layer base: turns orchestration and runner events into tone-annotated log messages.
Concrete presenters only decide where messages go (plain console, curses dashboard); the base presenter
itself writes messages only to the session log file and prints just the final summary.
"""

from dataclasses import dataclass, replace
import sys
import threading
import time
from typing import Self

from lib.models import (
    STRETCH_THRESHOLD_MHZ,
    CoreStats,
    MceEvent,
    PhysicalCore,
    RunResult,
    RunStatus,
    TelemetrySample,
    TelemetrySummary,
)
from lib.smu import RyzenSmuMonitor
from lib.ui import RESET, Logger, get_iso_timestamp, strip_ansi
from lib.views import ANSI_TONES, Tone, ccd_label, describe_mce, render_summary


@dataclass(frozen=True)
class SessionInfo:
    """Static description of the test session, announced by the orchestrator."""
    profile: str = ""
    hyperthreading_mode: str = "on"
    target_iterations: int = 1
    total_cycles: int = 1  # 0 = until stopped


@dataclass(frozen=True)
class UiState:
    """Atomic snapshot of session, active run, and per-core statistics for rendering."""
    session: SessionInfo
    cycle_num: int
    current_core: PhysicalCore | None
    ht_label: str
    core_start_time: float
    current_stretch_mhz: float | None
    stats: dict[int, CoreStats]


class Presenter:
    """
    Event sink for the orchestrator and runners (implements lib.events.TestEventListener).
    on_hardware_error may be called from the kernel monitor thread; all other events come from the main thread.
    """

    def __init__(
        self,
        all_cores: list[PhysicalCore],
        logger: Logger | None = None,
        smu_monitor: RyzenSmuMonitor | None = None,
    ):
        self.all_cores = all_cores
        self.core_by_idx = {c.core_idx: c for c in all_cores}
        self.logger = logger
        self.smu_monitor = smu_monitor
        self.session = SessionInfo()
        self.stats: dict[int, CoreStats] = {c.core_idx: CoreStats() for c in all_cores}
        self.cycle_num = 1
        self.current_core: PhysicalCore | None = None
        self.current_samples: list[TelemetrySample] = []
        self.ht_label = ""
        self.core_start_time = 0.0
        self._state_lock = threading.Lock()

    def __enter__(self) -> Self:
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def start(self) -> None:
        """Acquires the output device; the base presenter has none."""

    def close(self) -> None:
        """Releases the output device; must be idempotent."""

    def attach_stats(self, stats: dict[int, CoreStats]) -> None:
        """Binds the statistics owned by the orchestrator for display."""
        with self._state_lock:
            self.stats = stats

    @property
    def current_stretch_mhz(self) -> float | None:
        """Median clock drop of the run in progress, or None before the first loaded sample."""
        with self._state_lock:
            samples = list(self.current_samples)
        summary = TelemetrySummary.from_samples(samples)
        return summary.stretch_mhz if summary else None

    def ui_state(self) -> UiState:
        """Returns a consistent snapshot of session, active run, and per-core stats."""
        with self._state_lock:
            samples = list(self.current_samples)
            state = UiState(
                self.session, self.cycle_num, self.current_core, self.ht_label, self.core_start_time, None,
                dict(self.stats),
            )
        summary = TelemetrySummary.from_samples(samples)
        return replace(state, current_stretch_mhz=summary.stretch_mhz) if summary else state

    def _emit(self, text: str, tone: Tone = Tone.DEFAULT) -> None:
        if self.logger:
            self.logger.write(text)

    def _event(self, tag: str, text: str, tone: Tone) -> None:
        self._emit(f"[{get_iso_timestamp()}] [{tag}] {text}", tone)

    # Runner events (TestEventListener)

    def on_output_line(self, line: str) -> None:
        self._emit(line)

    def on_test_verified(self, step_name: str, completed_iterations: int, target_iterations: int) -> None:
        self._event(
            "VERIFIED", f"{step_name} passed (iterations completed: {completed_iterations}/{target_iterations})", Tone.PASS
        )

    def on_telemetry_sample(self, sample: TelemetrySample) -> None:
        with self._state_lock:
            self.current_samples.append(sample)
        if sample.stretch_mhz >= STRETCH_THRESHOLD_MHZ:
            drop_pct = sample.stretch_mhz / sample.target_mhz * 100.0
            self._event(
                "STRETCH",
                f"Tgt {sample.target_mhz:.0f} vs Eff {sample.effective_mhz:.0f} "
                f"(-{sample.stretch_mhz:.0f} MHz / -{drop_pct:.1f}%)",
                Tone.WARN,
            )

    # Orchestrator events

    def on_session_start(self, session: SessionInfo) -> None:
        with self._state_lock:
            self.session = session

    def on_hardware_error(self, event: MceEvent) -> None:
        self._event("MCE", f"!!! HARDWARE ERROR {describe_mce(event)}: {event.message}", Tone.FAIL)

    def on_notice(self, text: str) -> None:
        self._emit(f"[!] {text}", Tone.WARN)

    def on_cycle_start(self, cycle_num: int, runner_name: str) -> None:
        with self._state_lock:
            self.cycle_num = cycle_num
            total_cycles = self.session.total_cycles
        total = f" of {total_cycles}" if total_cycles > 0 else ""
        self._emit(f"▶ Starting Cycle {cycle_num}{total} [{runner_name}]", Tone.HEADER)

    def on_core_start(self, cycle_num: int, core: PhysicalCore, ht_label: str) -> None:
        with self._state_lock:
            self.current_samples = []
            self.ht_label = ht_label
            self.core_start_time = time.monotonic()
            self.current_core = core
        self._emit(
            f"┌── [{get_iso_timestamp()}] [Cycle {cycle_num}] Testing Core {core.core_idx} ({ccd_label(core)}) - {ht_label}",
            Tone.ACTIVE,
        )

    def on_core_skip(self, cycle_num: int, core: PhysicalCore, reason: str) -> None:
        self._emit(
            f"├── [{get_iso_timestamp()}] [Cycle {cycle_num}] Skipping Core {core.core_idx} ({ccd_label(core)}) - {reason}",
            Tone.WARN,
        )

    def on_core_result(self, core: PhysicalCore, result: RunResult) -> None:
        with self._state_lock:
            self.current_core = None
            target_iterations = self.session.target_iterations
        prefix = f"└── [{get_iso_timestamp()}] Core {core.core_idx}"
        if result.status == RunStatus.INTERRUPTED:
            self._emit(f"{prefix} INTERRUPTED (Cancelled by user)", Tone.WARN)
        elif result.passed:
            self._emit(
                f"{prefix} PASS ({result.completed_iterations}/{target_iterations} iterations, "
                f"{result.elapsed_seconds:.1f}s)",
                Tone.PASS,
            )
        else:
            self._emit(f"{prefix} FAIL ({result.status}): {result.error_message}", Tone.FAIL)

    def on_session_end(self, cores: list[PhysicalCore], stats: dict[int, CoreStats], mce_events: list[MceEvent]) -> None:
        """Releases the output device and prints the summary to stdout and the log file."""
        self.close()
        co_offsets = self.smu_monitor.co_offsets_by_core() if self.smu_monitor and self.smu_monitor.is_available() else {}
        colored = sys.stdout.isatty()
        for line in ["", *render_summary(cores, stats, co_offsets, mce_events), ""]:
            if self.logger:
                self.logger.write(line)
            print(line if colored else strip_ansi(line))


class ConsolePresenter(Presenter):
    """Line-oriented presenter for non-interactive output (pipes, redirected stdout)."""

    def __init__(
        self,
        all_cores: list[PhysicalCore],
        logger: Logger | None = None,
        smu_monitor: RyzenSmuMonitor | None = None,
    ):
        super().__init__(all_cores, logger=logger, smu_monitor=smu_monitor)
        self._print_lock = threading.Lock()

    def _emit(self, text: str, tone: Tone = Tone.DEFAULT) -> None:
        super()._emit(text, tone)
        if sys.stdout.isatty() and ANSI_TONES[tone]:
            text = f"{ANSI_TONES[tone]}{text}{RESET}"
        with self._print_lock:
            print(text, flush=True)
