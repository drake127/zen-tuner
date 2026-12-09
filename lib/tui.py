"""
Ncurses-based TUI presentation layer for Zen Tuner.
Displays a split-screen dashboard with test progress log, live per-core telemetry,
SMU PM table metrics, and overall PBO limit gauges.

All curses calls happen in a single UI thread (input, resize, SMU refresh and rendering); other threads only
append log lines and flag the screen dirty, so no curses call is ever made concurrently or from a signal handler.
"""

import contextlib
import curses
import select
import sys
import threading
import time
import traceback

from lib.logbuffer import LogBuffer
from lib.models import CoreStats, MceEvent, PhysicalCore, SmuSnapshot
from lib.presenter import Presenter, UiState
from lib.smu import RyzenSmuMonitor
from lib.ui import Logger, Tone
from lib.views import (
    BASIC_COLUMNS,
    LIVE_COLUMNS_NARROW,
    LIVE_COLUMNS_WIDE,
    Column,
    CoreRow,
    basic_core_row,
    ccd_index,
    find_column,
    header_line,
    join_cells,
    live_core_row,
)

MIN_WIDTH = 70
MIN_HEIGHT = 15
TICK_S = 0.1

# Tone -> curses foreground colour (None = dark gray on >8-color terminals, white otherwise).
TONE_COLORS: dict[Tone, int | None] = {
    Tone.PASS: curses.COLOR_GREEN,
    Tone.FAIL: curses.COLOR_RED,
    Tone.WARN: curses.COLOR_YELLOW,
    Tone.ACTIVE: curses.COLOR_CYAN,
    Tone.HEADER: curses.COLOR_MAGENTA,
    Tone.DISABLED: None,
    Tone.SILVER: curses.COLOR_WHITE,
}
TONE_PAIRS: dict[Tone, int] = {Tone.DEFAULT: 0, **{tone: idx for idx, tone in enumerate(TONE_COLORS, start=1)}}
BOLD_TONES = (Tone.PASS, Tone.FAIL, Tone.WARN, Tone.ACTIVE)


class CursesPresenter(Presenter):
    """Full-screen ncurses dashboard for real-time stress testing supervision."""

    def __init__(
        self,
        all_cores: list[PhysicalCore],
        logger: Logger | None = None,
        smu_monitor: RyzenSmuMonitor | None = None,
        refresh_interval: float = 1.0,
    ):
        super().__init__(all_cores, logger=logger)
        self.smu_monitor = smu_monitor
        self.refresh_interval = max(0.1, refresh_interval)
        self.log = LogBuffer()
        self.last_smu_snapshot: SmuSnapshot | None = None
        self._stdscr: curses.window | None = None
        self._ui_thread: threading.Thread | None = None
        self._running = False
        self._dirty = True
        self._log_visible = 1

    # Lifecycle

    def start(self) -> None:
        """Initializes curses and starts the UI thread."""
        self._stdscr = curses.initscr()
        try:
            curses.noecho()
            curses.cbreak()
            self._stdscr.keypad(True)
            self._stdscr.nodelay(True)
            with contextlib.suppress(curses.error):
                curses.curs_set(0)
            self._init_colors()
            with contextlib.suppress(curses.error):
                curses.mousemask(curses.BUTTON4_PRESSED | curses.BUTTON5_PRESSED)
                curses.mouseinterval(0)
        except Exception:
            self._restore_terminal()
            raise

        self._running = True
        self._ui_thread = threading.Thread(target=self._ui_loop, name="zen-tuner-ui", daemon=True)
        self._ui_thread.start()

    def close(self) -> None:
        """Stops the UI thread and restores the terminal. Safe to call repeatedly."""
        self._running = False
        if self._ui_thread is not None:
            self._ui_thread.join()
            self._ui_thread = None
        self._restore_terminal()

    def on_session_end(
        self,
        cores: list[PhysicalCore],
        stats: dict[int, CoreStats],
        mce_events: list[MceEvent],
        co_offsets: dict[int, int] | None = None,
    ) -> None:
        self.close()
        super().on_session_end(cores, stats, mce_events, co_offsets)

    def _restore_terminal(self) -> None:
        if self._stdscr is None:
            return
        try:
            self._stdscr.keypad(False)
            curses.nocbreak()
            curses.echo()
            with contextlib.suppress(curses.error):
                curses.curs_set(1)
        finally:
            curses.endwin()
            self._stdscr = None

    @staticmethod
    def _init_colors() -> None:
        if not curses.has_colors():
            return
        curses.start_color()
        try:
            curses.use_default_colors()
            bg = -1
        except curses.error:
            bg = curses.COLOR_BLACK
        gray = 8 if curses.COLORS > 8 else curses.COLOR_WHITE
        for tone, color in TONE_COLORS.items():
            with contextlib.suppress(curses.error):
                curses.init_pair(TONE_PAIRS[tone], gray if color is None else color, bg)

    # Presenter output

    def _emit(self, text: str, tone: Tone = Tone.DEFAULT) -> None:
        super()._emit(text, tone)
        self.log.append(text, tone)
        self._dirty = True

    # UI thread

    def _ui_loop(self) -> None:
        try:
            self._ui_iterations()
        except Exception:
            # Restore the terminal immediately so the run can continue visibly without a frozen dashboard.
            self._running = False
            with contextlib.suppress(Exception):
                self._restore_terminal()
            print(f"[ERROR] Dashboard stopped after an internal error:\n{traceback.format_exc()}", file=sys.stderr)

    def _ui_iterations(self) -> None:
        next_smu_read = 0.0
        while self._running:
            ready = False
            try:
                ready = bool(select.select([sys.stdin], [], [], TICK_S)[0])
            except (OSError, ValueError):
                time.sleep(TICK_S)

            clear, got_key = self._handle_input()
            if ready and not got_key:
                # Stdin at EOF stays select-ready without yielding keys; throttle to avoid busy-spinning.
                time.sleep(TICK_S)
            now = time.monotonic()
            if now >= next_smu_read:
                next_smu_read = now + self.refresh_interval
                if self.smu_monitor is not None and self.smu_monitor.is_available():
                    self.last_smu_snapshot = self.smu_monitor.read_snapshot()
                self._dirty = True
            if self._dirty or clear:
                self._dirty = False
                self._render(clear)

    def _apply_scroll_key(self, key: int) -> bool:
        """Applies a scroll/navigation key to the log buffer. Returns True if the key was handled."""
        vis = self._log_visible
        if key == curses.KEY_HOME:
            self.log.scroll_to_oldest(vis)
            return True
        if key == curses.KEY_END:
            self.log.follow()
            return True
        delta = {curses.KEY_UP: 3, curses.KEY_DOWN: -3, curses.KEY_PPAGE: vis, curses.KEY_NPAGE: -vis}.get(key)
        if delta is None and key == curses.KEY_MOUSE:
            with contextlib.suppress(curses.error):
                bstate = curses.getmouse()[4]
                delta = 3 if bstate & curses.BUTTON4_PRESSED else (-3 if bstate & curses.BUTTON5_PRESSED else None)
        if delta is None:
            return False
        self.log.scroll(delta, vis)
        return True

    def _handle_input(self) -> tuple[bool, bool]:
        """Processes all pending keys. Returns (clear, got_key); clear means the screen must be fully cleared."""
        scr = self._stdscr
        if scr is None:
            return False, False
        clear = False
        got_key = False
        while True:
            try:
                key = scr.getch()
            except curses.error:
                break
            if key == -1:
                break
            got_key = True
            if key == curses.KEY_RESIZE:
                curses.update_lines_cols()
                clear = True
                self._dirty = True
            elif self._apply_scroll_key(key):
                self._dirty = True
        return clear, got_key

    # Rendering

    def _attr(self, tone: Tone, bold: bool = False) -> int:
        try:
            attr = curses.color_pair(TONE_PAIRS[tone])
        except curses.error:
            attr = 0
        return attr | curses.A_BOLD if bold else attr

    def _put(self, y: int, x: int, text: str, attr: int = 0) -> None:
        """Writes text clipped to the screen; the bottom-right cell is never written to avoid a curses error."""
        scr = self._stdscr
        if scr is None:
            return
        max_y, max_x = scr.getmaxyx()
        if not (0 <= y < max_y and 0 <= x < max_x):
            return
        avail = max_x - x - (1 if y == max_y - 1 else 0)
        if avail <= 0:
            return
        with contextlib.suppress(curses.error):
            scr.addstr(y, x, text[:avail], attr)

    def _render(self, clear: bool = False) -> None:
        scr = self._stdscr
        if scr is None:
            return
        if clear:
            scr.clear()
        else:
            scr.erase()

        max_y, max_x = scr.getmaxyx()
        if max_y < MIN_HEIGHT or max_x < MIN_WIDTH:
            self._put(0, 0, f"Terminal window too small! Minimum size: {MIN_WIDTH}x{MIN_HEIGHT}.", curses.A_BOLD)
            scr.refresh()
            return

        state = self.ui_state()
        top = self._draw_header(max_x, state)
        self._draw_footer(max_y, max_x)
        mid_height = max_y - top - 2

        # Telemetry pane on the right has a fixed width; the log pane on the left takes the rest
        if max_x >= 120:
            cores_width = 80
        elif max_x >= 95:
            cores_width = 61
        else:
            cores_width = max(35, max_x - 30)
        split_x = max(25, max_x - cores_width)

        self._draw_log_pane(top, 0, mid_height, split_x)
        self._draw_cores_pane(top, split_x, mid_height, max_x - split_x, state)
        scr.refresh()

    def _centered(self, y: int, max_x: int, text: str, attr: int) -> None:
        self._put(y, max(0, (max_x - len(text)) // 2), text, attr)

    def _rule_line(self, y: int, x: int, width: int, title: str, attr: int, suffix: str = "") -> None:
        """Draws a single-line horizontal rule filled with '─' between title and optional suffix."""
        avail = max(0, width)
        fill = max(0, avail - len(title) - len(suffix))
        self._put(y, x, (title + "─" * fill + suffix)[:avail], attr)

    def _draw_borders(self, top: int, height: int, *cols: int) -> None:
        """Draws vertical pane borders across height rows at the given column positions."""
        for r in range(height):
            for x in cols:
                self._put(top + r, x, "│", curses.A_DIM)

    def _draw_header(self, max_x: int, state: UiState) -> int:
        """Draws title, progress and SMU package bars. Returns the first row below the header."""
        session = state.session
        title = f"Zen Tuner  [{session.profile}]" if session.profile else "Zen Tuner"
        if len(title) >= max_x - 4:
            title = "Zen Tuner"
        self._centered(0, max_x, title, curses.A_BOLD | curses.A_REVERSE)

        total = session.total_cycles or "∞"
        cycle_info = f"Cycle {state.cycle_num}/{total}"
        if session.hyperthreading_mode == "cycle":
            phase = (state.cycle_num - 1) % 3 + 1
            desc = {1: "T0 (1T)", 2: "T1 (1T)", 3: "Both (2T)"}[phase]
            cycle_info += f" [Phase {phase}/3: {desc}]" if max_x >= 100 else f" [P{phase}/3: {desc}]"

        core = state.current_core
        elapsed = time.monotonic() - state.core_start_time if core else 0.0
        passes = sum(s.passes for s in state.stats.values())
        fails = sum(s.failures for s in state.stats.values())
        progress = (
            f"{cycle_info}  │  Testing: Core {core.core_idx if core else '-'} ({state.ht_label if core else 'Idle'})  │  "
            f"Time: {elapsed:.0f}s (Iter target: {session.target_iterations})  │  Passes: {passes} | Fails: {fails}"
        )
        self._centered(1, max_x, progress, curses.A_BOLD)

        snap = self.last_smu_snapshot
        if snap is None:
            self._centered(2, max_x, "SMU: ryzen_smu telemetry not available (voltage/clock columns disabled)",
                           curses.A_DIM)
            self._put(3, 0, "═" * max_x, curses.A_DIM)
            return 4

        pkg = snap.package

        def pct(value: float, limit: float) -> float:
            return value / limit * 100.0 if limit > 0 else 0.0

        smu_line = (
            f"SMU Pkg: {pkg.socket_power_w:.2f}W ({pkg.package_temp_c:.1f}°C) │ "
            f"PPT: {pkg.ppt_w:.2f}/{pkg.ppt_limit_w:.0f}W ({pct(pkg.ppt_w, pkg.ppt_limit_w):.0f}%) │ "
            f"TDC: {pkg.tdc_a:.0f}/{pkg.tdc_limit_a:.0f}A ({pct(pkg.tdc_a, pkg.tdc_limit_a):.0f}%) │ "
            f"EDC: {pkg.edc_a:.0f}/{pkg.edc_limit_a:.0f}A ({pct(pkg.edc_a, pkg.edc_limit_a):.0f}%)"
        )
        self._centered(2, max_x, smu_line, self._attr(Tone.ACTIVE))

        def volt(value: float | None) -> str:
            return f"{value:.4f}V" if value else "--"

        volt_line = (
            f"Voltages: SoC: {volt(pkg.soc_voltage_v)} │ VDDP: {volt(pkg.vddp_voltage_v)} │ "
            f"VDDG CCD: {volt(pkg.vddg_ccd_voltage_v)} │ VDDG IOD: {volt(pkg.vddg_iod_voltage_v)}"
        )
        self._centered(3, max_x, volt_line, self._attr(Tone.HEADER))
        self._put(4, 0, "═" * max_x, curses.A_DIM)
        return 5

    def _draw_log_pane(self, top: int, left: int, height: int, width: int) -> None:
        visible = max(1, height - 2)
        self._log_visible = visible
        lines, offset = self.log.view(visible)

        suffix = f" ↑ {offset} lines | End=follow ─" if offset else ""
        rule_attr = curses.A_BOLD if offset else curses.A_DIM
        self._rule_line(top, left + 1, width - 2, "─ Progress & Validation Log ", rule_attr, suffix)

        for row, (text, tone) in enumerate(lines):
            self._put(top + 1 + row, left + 1, text[: width - 3], self._attr(tone, bold=tone in BOLD_TONES))

        self._draw_borders(top, height, left, left + width - 1)

    def _draw_cores_pane(self, top: int, left: int, height: int, width: int, state: UiState) -> None:
        snap = self.last_smu_snapshot
        self._rule_line(top, left, width - 1, "─ Core Telemetry " if snap else "─ Physical Cores ", curses.A_DIM)

        active_idx = state.current_core.core_idx if state.current_core else None
        if snap is not None and snap.slots:
            columns = LIVE_COLUMNS_WIDE if len(header_line(LIVE_COLUMNS_WIDE)) <= width - 2 else LIVE_COLUMNS_NARROW
            entries = [
                (
                    sm.ccd_idx,
                    live_core_row(
                        sm,
                        self.core_by_idx.get(sm.core_idx) if sm.core_idx is not None else None,
                        state.stats.get(sm.core_idx) if sm.core_idx is not None else None,
                        sm.core_idx is not None and sm.core_idx == active_idx,
                        state.current_stretch_mhz,
                    ),
                )
                for sm in snap.slots
            ]
        else:
            columns = BASIC_COLUMNS
            entries = [
                (ccd_index(c), basic_core_row(c, state.stats[c.core_idx], c.core_idx == active_idx))
                for c in self.all_cores
            ]

        self._put(top + 1, left + 1, header_line(columns)[: width - 2], curses.A_BOLD)

        y = top + 2
        bottom = top + height
        current_ccd = None
        for ccd, row in entries:
            if ccd != current_ccd:
                if y >= bottom:
                    break
                current_ccd = ccd
                self._rule_line(y, left + 1, width - 2, f"── CCD {ccd} ", self._attr(Tone.HEADER, bold=True))
                y += 1
            if y >= bottom:
                break
            self._draw_core_row(y, left, width, columns, row)
            y += 1

        self._draw_borders(top, height, left + width - 1)

    def _draw_core_row(self, y: int, left: int, width: int, columns: tuple[Column, ...], row: CoreRow) -> None:
        avail = width - 2
        text = join_cells(columns, row.cells)[:avail]
        x = left + 1
        if row.is_disabled:
            self._put(y, x, text, self._attr(Tone.DISABLED) | curses.A_DIM)
            return

        if row.is_active:
            self._put(y, x, text, self._attr(Tone.ACTIVE, bold=True) | curses.A_REVERSE)
        else:
            self._put(y, x, text, self._attr(Tone.DEFAULT))
            status_x, status_col = find_column(columns, "Status")
            status_text = status_col.fmt(row.cells["Status"])[: max(0, avail - status_x)]
            self._put(y, x + status_x, status_text, self._attr(row.status_tone, bold=row.status_tone != Tone.DEFAULT))

        if row.rank_tone is not None:
            star_attr = self._attr(row.rank_tone, bold=True) | (curses.A_REVERSE if row.is_active else 0)
            self._put(y, x, "*", star_attr)

    def _draw_footer(self, max_y: int, max_x: int) -> None:
        self._put(max_y - 2, 0, "═" * max_x, curses.A_DIM)
        log_path = self.logger.log_path if self.logger else "N/A"
        hint = " [Ctrl+C] Stop & Summary  [↑↓/PgUp/PgDn/Home] Scroll log  [End] Follow   Log: " + log_path
        self._put(max_y - 1, 0, hint[: max_x - 1], curses.A_DIM)
