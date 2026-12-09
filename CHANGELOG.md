# Changelog

Notable changes to Zen Tuner, for users and packagers. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [1.0.1](https://github.com/drake127/zen-tuner/releases/tag/v1.0.1) - 2026-12-09

### Added
- `--version` CLI flag reporting the version from `CHANGELOG.md`, verified in Debian package CI.
- `CHANGELOG.md` as the single source of truth for project version, Debian changelog, and GitHub Release notes.

### Changed
- Debian changelog is generated directly from `CHANGELOG.md` instead of a static template.
- Added `Latest Release` badge to `README.md` and replaced hardcoded `0.1.0` tag example.

## [1.0.0](https://github.com/drake127/zen-tuner/releases/tag/v1.0.0) - 2026-12-09

Initial release.

### Added
- Per-core CPU stability testing orchestrator supporting Prime95 (`mprime`) and `y-cruncher` with SMT cycling (`off`, `on`, `cycle`) and engine alternation (`--runner cycle`).
- Real-time `SCHED_RR` scheduling for controller and stress workers, with automatic fallback notice when unprivileged.
- Live split-screen ncurses dashboard with scrollable log buffer and AMD Ryzen SMU PM table telemetry (verified Zen 1–3 layouts, Curve Optimizer offsets on Zen 3, PBO limits, C-states).
- Clock stretching detection comparing SMU target vs. effective clocks under full load (`C0 >= 95%`, `>= 2500 MHz`).
- Kernel hardware error (`/dev/kmsg` MCE) monitoring with timestamp and CPU attribution.
- FHS installation via `Makefile` and distribution packaging for Debian (`amd64`) and Gentoo (`~amd64`).
