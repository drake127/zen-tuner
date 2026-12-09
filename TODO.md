# TODO — Odložené položky z review projektu

Tento seznam obsahuje zbylé odložené položky z review kódu (drobné okrajové případy a korekce `README.md`).

## 1. Drobné chyby a okrajové případy

- [ ] **1.9 Fallback `detect_cpu_instruction_sets` (`lib/cpu.py`)**: Pokud se nepodaří přečíst `/proc/cpuinfo`, fallback na `x86_64` nastaví `{"sse", "avx", "avx2"}`. Na podporovaných Ryzen a Intel Haswell+ CPU je AVX2 přítomné, ale pro obecné x86-64 CPU (pokud README slibuje „any x86-64 CPU“) by bezpečnější baseline bylo pouze `{"sse"}`.
- [ ] **1.11 Oříznutá nápověda scrollu v TUI (`lib/tui.py`)**: Na terminálech šířky 70–130 sloupců má log panel úzký titulek, takže `" ↑ N lines | End=follow ─"` se uřízne (`title[:width - 2]`). Zkrátit nebo upřednostnit pravou nápovědu před nadpisem panelu.
- [ ] **1.12 Zaokrouhlení `Drop: -50M` se statusem `PASS` (`lib/views.py` vs `lib/models.py`)**: Při mediánu `49.9 MHz` se vypíše `-50M`, ale `49.9 < STRETCH_THRESHOLD_MHZ` (`50.0`), takže jádro zůstane `PASS`. Sladit zaokrouhlování nebo porovnání.
- [ ] **1.13 Duplicitní / aliasované algoritmy v `y-cruncher` (`runners/y_cruncher.py`)**: `--yc-algorithms BBP,BBP` nebo `NTT63,N63` / `VSTv3,VT3` se nededuplikují, ale zvyšují `algorithm_count`. Pokud `y-cruncher` duplicity sloučí, rozbije se počítání iterací; přidat normalizaci aliasů a deduplikaci (nebo zamítnout duplicity).

## 4. Nesrovnalosti v `README.md`

- [ ] **Výchozí `--log-dir` (`README.md`, `zen_tuner.py`)**: Dokumentace i `--help` uvádějí `./logs`, ale kód ukládá do `<adresář_skriptu>/logs` (sjednotit chování nebo dokumentaci).
- [ ] **Zobrazení taktů bez `ryzen_smu` (`README.md`)**: „Without `ryzen_smu` the clock columns show `--`“ platí jen pro závěrečnou souhrnnou tabulku; živé TUI přepne na `BASIC_COLUMNS` (`Core, Status, Pass, Fail`) a sloupce s takty vůbec nezobrazuje.
- [ ] **Chybějící `C1 %` v popisu telemetrie (`README.md`)**: Zmiňuje jen `C0 %` a `C6 %`, ale aplikace zobrazuje `C0 %`, `C1 %` i `C6 %`.
- [ ] **Vzájemná výlučnost `--prime-fft` a `--prime-min-fft`/`--prime-max-fft` (`README.md`)**: Místo „replaces `--prime-fft`“ uvést, že kombinace obou vyvolá chybu (jsou vzájemně výlučné).
- [ ] **Přesnější popis exit kódů (`README.md`)**: Kód `1` platí i pro chyby při startu (topologie, log, chybějící binárka), `2` pro neplatné argumenty, `130` i pro druhý `SIGTERM`.
- [ ] **Limit výstupu při selhání (`README.md`)**: „complete engine output of that run“ je ve skutečnosti omezeno na posledních `5000` řádků (`OUTPUT_HISTORY_LINES`).
- [ ] **Podpora SMU „Zen 1–3“ (`README.md`)**: Upřesnit, které konkrétní verze PM tabulek jsou skutečně podporované (2-CCD Vermeer `0x380804`/`0x380805`, 2-CCD Matisse `0x240803`, Zen 1/Zen+ `0x000100`/`0x000101`), protože ostatní varianty (1-CCD Vermeer/Matisse, APU, Zen 4/5) jsou bez ověřených offsetů vypnuté.
