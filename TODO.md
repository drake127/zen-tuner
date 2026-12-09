# TODO — Odložené položky z review projektu

Tento seznam obsahuje odložené opravy, architektonická vylepšení, úklid testů a korekce dokumentace z review kódu.

## 1. Drobné chyby a okrajové případy

- [ ] **1.9 Fallback `detect_cpu_instruction_sets` (`lib/cpu.py`)**: Pokud se nepodaří přečíst `/proc/cpuinfo`, fallback na `x86_64` nastaví `{"sse", "avx", "avx2"}`. Na podporovaných Ryzen a Intel Haswell+ CPU je AVX2 přítomné, ale pro obecné x86-64 CPU (pokud README slibuje „any x86-64 CPU“) by bezpečnější baseline bylo pouze `{"sse"}`.
- [ ] **1.11 Oříznutá nápověda scrollu v TUI (`lib/tui.py`)**: Na terminálech šířky 70–130 sloupců má log panel úzký titulek, takže `" ↑ N lines | End=follow ─"` se uřízne (`title[:width - 2]`). Zkrátit nebo upřednostnit pravou nápovědu před nadpisem panelu.
- [ ] **1.12 Zaokrouhlení `Drop: -50M` se statusem `PASS` (`lib/views.py` vs `lib/models.py`)**: Při mediánu `49.9 MHz` se vypíše `-50M`, ale `49.9 < STRETCH_THRESHOLD_MHZ` (`50.0`), takže jádro zůstane `PASS`. Sladit zaokrouhlování nebo porovnání.
- [ ] **1.13 Duplicitní / aliasované algoritmy v `y-cruncher` (`runners/y_cruncher.py`)**: `--yc-algorithms BBP,BBP` nebo `NTT63,N63` / `VSTv3,VT3` se nededuplikují, ale zvyšují `algorithm_count`. Pokud `y-cruncher` duplicity sloučí, rozbije se počítání iterací; přidat normalizaci aliasů a deduplikaci (nebo zamítnout duplicity).

## 2. Architektura, mikroarchitektura a závislosti

- [ ] **Odstranit cyklickou závislost `lib` ↔ `runners`**: `runners/*` importuje `lib.*`, ale `lib/orchestrator.py` importuje `Engine` a `RunContext` z `runners/base.py`. Přesunout kontrakty (`Engine` / protokol runneru / `RunContext`) do `lib` nebo dát orchestrátor nad oba balíčky a v `RunContext` předávat jen obecný telemetry sampler místo `RyzenSmuMonitor`.
- [ ] **Vyřešit packaging v `pyproject.toml` a cesty k assetům/logům**: `[project.scripts]` definuje `zen-tuner = "zen_tuner:main"`, ale chybí `[build-system]`, balíčky `lib/` a `runners/` mají kolizní top-level jména, `REPO_ROOT` v `runners/base.py` i výchozí `log_dir` v `zen_tuner.py` jsou vztažené k `__file__` a `tools/*.py` hackují `sys.path` (výjimka `E402`). Zabalit pod `zen_tuner/` nebo odstranit `[project.scripts]`.
- [ ] **Rozdělit zodpovědnosti `Presenter` (`lib/presenter.py`)**: Oddělit sdílený stav sezení od formátování zpráv, zápisu do logu, přímého čtení `smu_monitor.co_offsets_by_core()` a tisku souhrnu na `stdout`; odstranit dočasnou vazbu `attach_stats()` a duplicitní `close()` mezi `on_session_end()` a `zen_tuner.py`.
- [ ] **Sjednotit ANSI stylování (`lib/ui.py`, `lib/views.py`, `lib/presenter.py`)**: `lib/views.py` tvrdí, že nedělá terminálové I/O, ale vlastní `ANSI_TONES` / `_ansi()`, zatímco `ConsolePresenter._emit()` skládá ANSI kódy ručně zvlášť.
- [ ] **Opravit „falešnou“ neměnnost datových modelů (`lib/models.py`)**: `PhysicalCore.logical_cpus` převést na `tuple[int, ...]`, zvážit neměnné kolekce i v `SmuSnapshot` / `CoreStats` (místo mutovatelných `dict`/`list` uvnitř `frozen=True` tříd).
- [ ] **Typová bezpečnost `parameters` (`lib/models.py`, `runners/base.py`)**: Nahradit `parameters: Any` generickým typem `StressRunner[P]` / `Engine[P]` / `TestRequest[P]`.
- [ ] **Odstranit hardcodovaný `CYCLE_RUNNERS` (`zen_tuner.py`)**: Odvodit cyklené enginy z `RUNNER_CLASSES` místo duplicitní n-tice `("prime95", "y-cruncher")`.
- [ ] **Odstranit mrtvý kód používaný jen v testech**: `column_offset()` (`lib/views.py`) a `current_stretch_mhz` (`lib/presenter.py`), pokud nemají produkční využití.
- [ ] **Omezit výpis `result.output` v souhrnu na `stdout` (`lib/views.py`)**: Až `5000` řádků výstupu při selhání odscrolluje celou souhrnnou tabulku z obrazovky; v terminálu ukázat jen ocas výstupu a odkázat na session log / `work_dir`.
- [ ] **Opravit `mypy` chyby v `tests/` (57 chyb)**: Srovnat test doubles a typy v `tests/`, aby `mypy .` procházelo čistě i lokálně bez omezování jen na produkční soubory.

## 3. Úklid a doplnění testů

- [ ] **Odstranit nebo nahradit zbytečné / tautologické testy**:
  - `tests/test_models.py`: `test_physical_core_frozen`, `test_mce_event_frozen`, `test_core_stats_failures_count_failed_runs`, `test_run_result_passed_follows_status`, `test_test_request_defaults`.
  - `tests/test_cpu.py`: `test_detection_is_cached` (testuje jen `@functools.cache`; navíc `test_detect_from_mock_cpuinfo` znečišťuje globální cache cestami v `tmp_path`).
  - `tests/test_smu.py`: testy porovnávající jen hardcodované konstanty (`test_get_smu_table_offsets_exact`, `test_co_opcode_only_on_zen3`).
  - `tests/test_orchestrator.py`: duplicita `cycles=-1` v `test_negative_cycles_rejected_and_empty_selection_exits_cleanly` (už je v `test_invalid_arguments`).
  - `tests/test_runners.py`: zastaralý check `assert "--time " not in res.stdout` v `test_cli_help_lists_options` a 4× zbytečné spouštění celého Python subprocessu jen pro `argparse` validaci.
- [ ] **Opravit zbývající křehké / falešně zelené testy**:
  - `tests/test_runners.py`: v `test_cancel_interrupts_run` a `test_error_takes_precedence_over_cancel_during_shutdown` nahradit časování (`threading.Timer(0.3)` / `time.sleep(0.05)`) synchronizací na `listener.lines`.
  - `tests/test_monitors.py`: `test_kernel_clock_is_monotonic_raw` reálně neověřuje `CLOCK_MONOTONIC_RAW`.
  - `tests/test_monitors.py`: v `poll_now()` injektovat hodiny místo přepisování privátního `mon._last_sample_time`.
  - `tests/test_orchestrator.py`: testovat `test_telemetry_accumulates`, atribuci, signály apod. přes veřejné API (`orch.run()`) místo privátních metod (`_accumulate_stats`, `_record_run_start`, `_on_kernel_event`, `_handle_stop_signal`).
  - `tests/test_smu.py`: místo monkeypatchování `_send_smu_command` / `_read_co_offset` simulovat mailbox soubory v `tmp_path`.
  - `tests/test_tui.py`: testovat veřejnější smlouvu místo sahání na `_stdscr`, `_dirty`, `_log_visible`, `_attr`, `_render()` a přesné souřadnice `(3, 6, ...)`.
  - `tests/test_views.py`: netestovat přesné bajtové ANSI sekvence `"\033[1m\033[33m*\033[0m"`.
- [ ] **Doplnit chybějící testy**:
  - `zen_tuner.py:main()`: exit kódy `0` / `1` / `130`, fallback `CursesPresenter` → `ConsolePresenter` při `curses.error`, `--runner cycle`, `--log-dir`.
  - Happy-path `_send_smu_command` (celý MP1 mailbox handshake přes sysfs soubory).
  - `YCruncherRunner.write_config` s `memory_mb=None` (1T vs 2T) a `_prepare()` u `Prime95Runner` i `YCruncherRunner` (skutečné CLI parametry pro `mprime` a `y-cruncher`).
  - `KernelErrorMonitor`: přetečení ring bufferu (`errno.EPIPE`) a pokračovací řádky `/dev/kmsg` začínající mezerou.
  - `CursesPresenter`: životní cyklus `start()` / `close()` a `_ui_iterations()`.

## 4. Nesrovnalosti v `README.md`

- [ ] **Výchozí `--log-dir` (`README.md`, `zen_tuner.py`)**: Dokumentace i `--help` uvádějí `./logs`, ale kód ukládá do `<adresář_skriptu>/logs` (sjednotit chování nebo dokumentaci).
- [ ] **Zobrazení taktů bez `ryzen_smu` (`README.md`)**: „Without `ryzen_smu` the clock columns show `--`“ platí jen pro závěrečnou souhrnnou tabulku; živé TUI přepne na `BASIC_COLUMNS` (`Core, Status, Pass, Fail`) a sloupce s takty vůbec nezobrazuje.
- [ ] **Chybějící `C1 %` v popisu telemetrie (`README.md`)**: Zmiňuje jen `C0 %` a `C6 %`, ale aplikace zobrazuje `C0 %`, `C1 %` i `C6 %`.
- [ ] **Vzájemná výlučnost `--prime-fft` a `--prime-min-fft`/`--prime-max-fft` (`README.md`)**: Místo „replaces `--prime-fft`“ uvést, že kombinace obou vyvolá chybu (jsou vzájemně výlučné).
- [ ] **Přesnější popis exit kódů (`README.md`)**: Kód `1` platí i pro chyby při startu (topologie, log, chybějící binárka), `2` pro neplatné argumenty, `130` i pro druhý `SIGTERM`.
- [ ] **Limit výstupu při selhání (`README.md`)**: „complete engine output of that run“ je ve skutečnosti omezeno na posledních `5000` řádků (`OUTPUT_HISTORY_LINES`).
- [ ] **Podpora SMU „Zen 1–3“ (`README.md`)**: Upřesnit, které konkrétní verze PM tabulek jsou skutečně podporované (2-CCD Vermeer `0x380804`/`0x380805`, 2-CCD Matisse `0x240803`, Zen 1/Zen+ `0x000100`/`0x000101`), protože ostatní varianty (1-CCD Vermeer/Matisse, APU, Zen 4/5) jsou bez ověřených offsetů vypnuté.
