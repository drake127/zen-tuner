# TODO — Odložené položky z review projektu

Tento seznam obsahuje zbylé odložené položky z review kódu (drobné okrajové případy a korekce `README.md`).

## 1. Drobné chyby a okrajové případy

- [ ] **1.9 Fallback `detect_cpu_instruction_sets` (`lib/cpu.py`)**: Pokud se nepodaří přečíst `/proc/cpuinfo`, fallback na `x86_64` nastaví `{"sse", "avx", "avx2"}`. Na podporovaných Ryzen a Intel Haswell+ CPU je AVX2 přítomné, ale pro obecné x86-64 CPU (pokud README slibuje „any x86-64 CPU“) by bezpečnější baseline bylo pouze `{"sse"}`.
- [ ] **1.11 Oříznutá nápověda scrollu v TUI (`lib/tui.py`)**: Na terminálech šířky 70–130 sloupců má log panel úzký titulek, takže `" ↑ N lines | End=follow ─"` se uřízne (`title[:width - 2]`). Zkrátit nebo upřednostnit pravou nápovědu před nadpisem panelu.
- [ ] **1.12 Zaokrouhlení `Drop: -50M` se statusem `PASS` (`lib/views.py` vs `lib/models.py`)**: Při mediánu `49.9 MHz` se vypíše `-50M`, ale `49.9 < STRETCH_THRESHOLD_MHZ` (`50.0`), takže jádro zůstane `PASS`. Sladit zaokrouhlování nebo porovnání.
- [ ] **1.13 Duplicitní / aliasované algoritmy v `y-cruncher` (`runners/y_cruncher.py`)**: `--yc-algorithms BBP,BBP` nebo `NTT63,N63` / `VSTv3,VT3` se nededuplikují, ale zvyšují `algorithm_count`. Pokud `y-cruncher` duplicity sloučí, rozbije se počítání iterací; přidat normalizaci aliasů a deduplikaci (nebo zamítnout duplicity).
