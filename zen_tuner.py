#!/usr/bin/env python3
# PYTHON_ARGCOMPLETE_OK

"""
Zen Tuner: Advanced per-core stability tester and AMD Curve Optimizer tuner.
Main CLI entry point coordinating topology discovery, stress engines, SMU, and presentation.
"""

import argparse
import curses
import datetime
import os
from pathlib import Path
import re
import sys
from typing import Any

from lib.events import Engine
from lib.orchestrator import HYPERTHREADING_MODES, ZenTunerOrchestrator
from lib.presenter import ConsolePresenter
from lib.smu import RyzenSmuMonitor
from lib.topology import TopologyError, discover_topology, parse_core_selection
from lib.tui import CursesPresenter
from lib.ui import Logger
from runners import RUNNER_CLASSES, get_runner


def get_version() -> str:
    """Reads the latest released version from CHANGELOG.md next to zen_tuner.py."""
    try:
        text = (Path(__file__).resolve().parent / "CHANGELOG.md").read_text(encoding="utf-8")
    except OSError:
        return "unknown"
    match = re.search(r"^##\s+\[(\d+\.\d+\.\d+[^\]]*)\]", text, re.MULTILINE)
    return match.group(1) if match else "unknown"


def default_log_dir() -> str:
    """Returns logs/ next to zen_tuner.py in a checkout, or /var/log/zen-tuner (root) / XDG state dir."""
    app_dir = Path(__file__).resolve().parent
    if os.access(app_dir, os.W_OK) and not str(app_dir).startswith("/usr/"):
        return str(app_dir / "logs")
    if os.geteuid() == 0:
        return "/var/log/zen-tuner"
    state_home = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(state_home, "zen-tuner", "logs")


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1: {value}")
    return number


def non_negative_int(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError(f"must not be negative: {value}")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Zen Tuner - Per-core CPU stability tester and Curve Optimizer tuner.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {get_version()}")
    parser.add_argument("--cores", type=str, default="all", help="Cores to test (e.g. 'all', '0-11', '0,2,4') (default: 'all')")
    parser.add_argument(
        "--test-iterations",
        type=positive_int,
        default=1,
        help="Number of complete test iterations per core (default: 1)",
    )
    parser.add_argument("--cycles", type=non_negative_int, default=0, help="Number of cycles (0 for infinite) (default: 0)")
    parser.add_argument(
        "--hyperthreading",
        type=str,
        default="on",
        choices=HYPERTHREADING_MODES,
        help="Hyperthreading mode: 'off' (1T), 'on' (2T SMT), 'cycle' (alternate T0->T1->T0+T1) (default: 'on')",
    )
    parser.add_argument(
        "--stop-on-error",
        action="store_true",
        default=False,
        help="Stop testing immediately on first error (default: False)",
    )
    parser.add_argument(
        "--log-dir",
        type=str,
        default=None,
        help=(
            "Directory for session log files "
            "(default: logs/ in checkout, /var/log/zen-tuner or XDG state dir when installed)"
        ),
    )
    parser.add_argument(
        "--runner",
        type=str.lower,
        default="prime95",
        choices=[*RUNNER_CLASSES, "cycle"],
        help="Stress test engine: 'prime95', 'y-cruncher', or 'cycle' (alternates each cycle) (default: 'prime95')",
    )
    for runner_cls in RUNNER_CLASSES.values():
        runner_cls.add_cli_arguments(parser)
    return parser


def main() -> int:
    """Main CLI entry point for the Zen Tuner multi-core orchestrator."""
    parser = build_parser()
    try:
        import argcomplete
        argcomplete.autocomplete(parser)
    except ImportError:
        pass
    args = parser.parse_args()

    try:
        all_cores = discover_topology()
    except TopologyError as e:
        parser.exit(1, f"[ERROR] {e}\n")
    if not all_cores:
        parser.exit(1, "[ERROR] Failed to discover CPU topology from /sys/devices/system/cpu!\n")

    try:
        selected_cores = parse_core_selection(args.cores, all_cores)
        runner_names = tuple(RUNNER_CLASSES) if args.runner == "cycle" else (args.runner,)
        engines: list[Engine[Any]] = []
        for name in runner_names:
            runner = get_runner(name)
            parameters, profile = runner.parse_parameters(args)
            engines.append(Engine(runner, parameters, profile))
    except ValueError as e:
        parser.error(str(e))

    for engine in engines:
        if not engine.runner.is_available():
            parser.exit(1, f"[ERROR] Stress engine '{engine.runner.name}' binary is not available\n")

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    log_dir = args.log_dir or default_log_dir()
    log_file = os.path.join(log_dir, f"zen_tuner_{ts}.log")

    try:
        logger = Logger(log_file)
    except OSError as e:
        parser.exit(1, f"[ERROR] Cannot open log file '{log_file}': {e}\n")

    with logger, RyzenSmuMonitor(core_count=len(all_cores)) as smu_monitor:
        interactive = sys.stdout.isatty() and sys.stdin.isatty()
        presenter: ConsolePresenter | CursesPresenter = (
            CursesPresenter(all_cores, logger=logger, smu_monitor=smu_monitor)
            if interactive
            else ConsolePresenter(all_cores, logger=logger)
        )
        try:
            presenter.start()
        except curses.error as e:
            print(f"[!] Failed to initialize terminal dashboard ({e}); falling back to plain output.", file=sys.stderr)
            presenter = ConsolePresenter(all_cores, logger=logger)
            presenter.start()
        try:
            orchestrator = ZenTunerOrchestrator(engines, all_cores, presenter=presenter, smu_monitor=smu_monitor)
            try:
                stats = orchestrator.run(
                    selected_cores=selected_cores,
                    target_iterations=args.test_iterations,
                    hyperthreading_mode=args.hyperthreading,
                    cycles=args.cycles,
                    continue_on_error=not args.stop_on_error,
                )
            except KeyboardInterrupt:
                # Second Ctrl+C: the summary has already been printed while unwinding.
                return 130
        finally:
            presenter.close()

    return 0 if all(s.failures == 0 for s in stats.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
