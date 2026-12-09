"""
Unit tests for CursesPresenter rendering and input handling against a fake curses screen.
"""

import curses
import threading
from typing import Any, cast

import pytest

from conftest import make_metrics, make_result, make_sample, make_snapshot
from lib.models import CoreSmuMetrics, CoreStats, FailedRun, PhysicalCore, RunStatus
from lib.presenter import SessionInfo
from lib.tui import CursesPresenter
from lib.ui import Logger, Tone
from lib.views import BASIC_COLUMNS, find_column


class FakeScreen:
    """Records addstr calls into a character grid; getch returns scripted keys."""

    def __init__(self, height: int = 40, width: int = 160, keys: list[int] | None = None):
        self.height, self.width = height, width
        self.keys = list(keys or [])
        self.calls: list[tuple[int, int, str, int]] = []
        self.grid = [[" "] * width for _ in range(height)]
        self.rendered = threading.Event()

    def getmaxyx(self):
        return self.height, self.width

    def keypad(self, _flag):
        pass

    def nodelay(self, _flag):
        pass

    def addstr(self, y, x, text, attr=0):
        self.calls.append((y, x, text, attr))
        for i, ch in enumerate(text):
            self.grid[y][x + i] = ch

    def getch(self):
        return self.keys.pop(0) if self.keys else -1

    def erase(self):
        self.grid = [[" "] * self.width for _ in range(self.height)]

    clear = erase

    def refresh(self):
        self.rendered.set()

    def text(self) -> str:
        return "\n".join("".join(row) for row in self.grid)


def set_screen(presenter: CursesPresenter, screen: FakeScreen) -> FakeScreen:
    presenter._stdscr = cast(Any, screen)
    return screen


def slot(core_idx, slot_idx, ccd_idx=0, enabled=True, **overrides) -> CoreSmuMetrics:
    return make_metrics(core_idx=core_idx, slot_idx=slot_idx, ccd_idx=ccd_idx, is_enabled=enabled, **overrides)


@pytest.fixture
def cores() -> list[PhysicalCore]:
    return [
        PhysicalCore(0, 0, 0, (0, 12), pref_rank=1),
        PhysicalCore(1, 1, 0, (1, 13), pref_rank=2),
        PhysicalCore(2, 8, 1, (2, 14)),
    ]


@pytest.fixture
def presenter(cores):
    p = CursesPresenter(cores)
    p.on_session_start(SessionInfo(profile="Smallest FFTs", hyperthreading_mode="cycle", target_iterations=2,
                                   total_cycles=3))
    set_screen(p, FakeScreen())
    yield p
    p._stdscr = None


def screen_of(presenter: CursesPresenter) -> FakeScreen:
    return cast(FakeScreen, presenter._stdscr)


def test_render_with_smu(presenter, cores):
    presenter.last_smu_snapshot = make_snapshot([slot(0, 0), slot(None, 1, enabled=False), slot(1, 2), slot(2, 8, ccd_idx=1)])
    presenter.stats[1] = CoreStats(passes=3)
    presenter.on_cycle_start(2, "prime95")
    presenter.on_core_start(2, cores[0], "Phase 2/3: 1T (CPU 12)")
    presenter.on_telemetry_sample(make_sample(4850.0, 4650.0))
    presenter._render()
    screen = screen_of(presenter).text()

    assert "Zen Tuner  [Smallest FFTs]" in screen
    assert "Cycle 2/3 [Phase 2/3: T1 (1T)]" in screen
    assert "Testing: Core 0 (Phase 2/3: 1T (CPU 12))" in screen
    assert "PPT: 75.00/142W (53%)" in screen
    assert "VDDG IOD: 0.8973V" in screen
    for text in ("Core Status   Pass   Drop   CO", "C6%", "── CCD 0", "── CCD 1", "DISABLED", "ACTIVE", "-25", "15.25W",
                 "-200M", "Starting Cycle 2 of 3 [prime95]"):
        assert text in screen


def test_render_without_smu(presenter):
    presenter.stats[0] = CoreStats(failed_runs=(FailedRun(1, "prime95", make_result(RunStatus.ERROR)),))
    presenter._render()
    screen = screen_of(presenter).text()
    assert "ryzen_smu telemetry not available" in screen
    assert "Physical Cores" in screen
    assert "Core Status   Pass Fail" in screen
    assert "FAIL(1)" in screen


def test_status_and_star_overlays(presenter, monkeypatch):
    monkeypatch.setattr(presenter, "_attr", lambda tone, bold=False: {Tone.PASS: 100, Tone.WARN: 200}.get(tone, 0))
    presenter.stats[0] = CoreStats(passes=1)
    presenter._draw_cores_pane(top=0, left=0, height=20, width=50, state=presenter.ui_state())
    calls = screen_of(presenter).calls
    status_x, status_col = find_column(BASIC_COLUMNS, "Status")
    # Status is drawn in its own tone at the Status column; the gold star keeps the star tone
    assert (3, 1 + status_x, status_col.fmt("PASS"), 100) in calls
    assert (3, 1, "*", 200) in calls


def test_terminal_too_small(presenter):
    screen = set_screen(presenter, FakeScreen(height=10, width=60))
    presenter._render()
    assert "Terminal window too small" in screen.text()


def test_emit_logs_and_marks_dirty(tmp_path, cores):
    with Logger(str(tmp_path / "session.log")) as logger:
        presenter = CursesPresenter(cores, logger=logger)
        presenter._dirty = False
        presenter.on_output_line("\033[32mWorker starting\033[0m")
    assert presenter._dirty
    assert presenter.log.view(1)[0] == [("Worker starting", Tone.DEFAULT)]
    assert (tmp_path / "session.log").read_text() == "Worker starting\n"


def test_scroll_keys(presenter):
    for i in range(50):
        presenter.log.append(f"line {i}")
    presenter._log_visible = 10
    set_screen(presenter, FakeScreen(keys=[curses.KEY_UP, curses.KEY_PPAGE]))
    assert presenter._handle_input() == (False, True)
    assert presenter.log.view(10)[1] == 13

    set_screen(presenter, FakeScreen(keys=[curses.KEY_END]))
    assert presenter._handle_input() == (False, True)
    assert presenter.log.view(10)[1] == 0

    set_screen(presenter, FakeScreen(keys=[curses.KEY_HOME]))
    assert presenter._handle_input() == (False, True)
    assert presenter.log.view(10)[1] == 40

    set_screen(presenter, FakeScreen(keys=[]))
    assert presenter._handle_input() == (False, False)


def test_log_pane_scroll_hint(presenter):
    for i in range(50):
        presenter.log.append(f"line {i}")
    presenter.log.scroll(5, 10)
    presenter._draw_log_pane(top=0, left=0, height=12, width=60)
    screen = screen_of(presenter).text()
    assert "↑ 5 lines | End=follow" in screen
    assert "line 44" in screen and "line 45" not in screen


def test_resize_key_requests_clear(presenter, monkeypatch):
    monkeypatch.setattr(curses, "update_lines_cols", lambda: None)
    set_screen(presenter, FakeScreen(keys=[curses.KEY_RESIZE]))
    assert presenter._handle_input() == (True, True)


def test_stdin_eof_sleeps_instead_of_spinning(presenter, monkeypatch):
    sleeps = []
    monkeypatch.setattr("lib.tui.select.select", lambda r, w, x, t: (r, [], []))

    def fake_sleep(dt):
        sleeps.append(dt)
        presenter._running = False

    monkeypatch.setattr("lib.tui.time.sleep", fake_sleep)
    presenter._running = True
    presenter._ui_iterations()
    assert len(sleeps) == 1


def test_ui_loop_restores_terminal_on_crash(presenter, monkeypatch, capsys):
    restored = []
    monkeypatch.setattr(presenter, "_restore_terminal", lambda: restored.append(True))
    monkeypatch.setattr(presenter, "_ui_iterations", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    presenter._running = True
    presenter._ui_loop()
    assert not presenter._running
    assert restored == [True]
    assert "RuntimeError: boom" in capsys.readouterr().err


def test_start_and_close_lifecycle(cores, monkeypatch):
    screen = FakeScreen()
    ended = []
    for attr in ("noecho", "cbreak", "nocbreak", "echo", "curs_set", "mousemask", "mouseinterval"):
        monkeypatch.setattr(curses, attr, lambda *_a: None)
    monkeypatch.setattr(curses, "initscr", lambda: screen)
    monkeypatch.setattr(curses, "has_colors", lambda: False)
    monkeypatch.setattr(curses, "endwin", lambda: ended.append(True))
    monkeypatch.setattr("lib.tui.select.select", lambda _r, _w, _x, _t: ([], [], []))

    presenter = CursesPresenter(cores, refresh_interval=0.1)
    presenter.start()
    assert screen.rendered.wait(5.0)
    presenter.close()
    assert ended == [True]
    assert "Zen Tuner" in screen.text()


def test_close_without_start_is_noop(cores):
    presenter = CursesPresenter(cores)
    presenter.close()
    presenter.close()
