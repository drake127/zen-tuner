#!/usr/bin/env python3
"""
Diagnostic utility: Live monitor of SMU-reported clock stretching of a physical core (requires ryzen_smu).
"""

import argparse
import os
import sys
import time

# Ensure repository root is on sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib.models import STRETCH_THRESHOLD_MHZ
from lib.monitors import CoreTelemetryMonitor
from lib.smu import RyzenSmuMonitor
from lib.topology import TopologyError, discover_topology
from lib.ui import RESET, YELLOW


def main() -> None:
    parser = argparse.ArgumentParser(description="Live monitor of SMU-reported clock stretching of a physical core.")
    parser.add_argument("--core", type=int, default=0, help="Physical core index to monitor (default: 0)")
    parser.add_argument("--interval", type=float, default=1.0, help="Sampling interval in seconds (default: 1.0)")
    parser.add_argument("--duration", type=float, default=10.0, help="Total monitoring duration in seconds (default: 10)")
    parser.add_argument(
        "--threshold",
        type=float,
        default=STRETCH_THRESHOLD_MHZ,
        help=f"Stretch alert threshold in MHz (default: {STRETCH_THRESHOLD_MHZ})",
    )
    args = parser.parse_args()

    if args.interval <= 0:
        parser.error("--interval must be positive")
    if args.duration <= 0:
        parser.error("--duration must be positive")

    try:
        cores = discover_topology()
    except TopologyError as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        sys.exit(1)

    if args.core < 0 or (cores and args.core >= len(cores)):
        parser.error(f"--core must be in range 0-{len(cores) - 1}" if cores else "--core must not be negative")

    with RyzenSmuMonitor(core_count=len(cores) or None, min_interval=min(0.25, args.interval)) as smu:
        if not smu.is_available():
            print("[ERROR] ryzen_smu telemetry is not available; clock stretching cannot be measured.", file=sys.stderr)
            sys.exit(1)

        print(f"Monitoring Core {args.core} for {args.duration:.1f}s (interval {args.interval}s, "
              f"threshold {args.threshold} MHz). Samples are taken only under full load (C0 >= 95%).")
        mon = CoreTelemetryMonitor(smu, args.core, sample_interval=args.interval)
        start = time.monotonic()
        try:
            while time.monotonic() - start < args.duration:
                sample = mon.poll()
                if sample and sample.stretch_mhz >= args.threshold:
                    print(
                        f"[{YELLOW}ALERT{RESET}] Core {args.core}: Target {sample.target_mhz:.0f} MHz vs "
                        f"Effective {sample.effective_mhz:.0f} MHz (Drop: -{sample.stretch_mhz:.0f} MHz)"
                    )
                time.sleep(args.interval / 4.0)
        except KeyboardInterrupt:
            print(f"\n{YELLOW}Stopped.{RESET}")

    summary = mon.summary
    print("\nSummary:")
    print(f"Samples under load: {len(mon.samples)}")
    if summary:
        print(f"Median drop: {summary.stretch_mhz:.0f} MHz | Max drop: {summary.max_stretch_mhz:.0f} MHz | "
              f"Stretching detected: {summary.stretch_mhz >= args.threshold}")


if __name__ == "__main__":
    main()
