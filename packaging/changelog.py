#!/usr/bin/env python3
"""
Reads the project version from pyproject.toml and formats CHANGELOG.md for Debian packaging and release notes.
"""

import argparse
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import format_datetime
from pathlib import Path
import re
import sys
import textwrap
import tomllib

HEADING_RE = re.compile(r"^##\s+\[([^\]]+)\](?:\([^)]*\))?(?:\s*-\s*(\d{4}-\d{2}-\d{2}))?\s*$")


@dataclass(frozen=True)
class ReleaseEntry:
    """Single released section parsed from CHANGELOG.md."""
    version: str
    date: str | None
    body: str


def read_project_version(pyproject_path: Path) -> str:
    """Reads [project].version from pyproject.toml."""
    with open(pyproject_path, "rb") as f:
        return str(tomllib.load(f)["project"]["version"])


def parse_changelog(text: str) -> tuple[list[ReleaseEntry], str | None]:
    """Extracts released version entries and any Unreleased section body from Keep a Changelog text."""
    entries: list[ReleaseEntry] = []
    unreleased: str | None = None
    current_version: str | None = None
    current_date: str | None = None
    lines: list[str] = []

    def flush() -> None:
        nonlocal unreleased
        if current_version is None:
            return
        body = "\n".join(lines).strip()
        if current_version.lower() == "unreleased":
            unreleased = body or None
        else:
            entries.append(ReleaseEntry(current_version, current_date, body))

    for line in text.splitlines():
        match = HEADING_RE.match(line)
        if match:
            flush()
            current_version, current_date = match.group(1).strip(), match.group(2)
            lines = []
        elif current_version is not None:
            lines.append(line)
    flush()
    return entries, unreleased


def read_maintainer(control_path: Path) -> str:
    """Reads the Maintainer field from a Debian control file."""
    for line in control_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("Maintainer:"):
            return line.partition(":")[2].strip()
    raise ValueError(f"Maintainer field not found in {control_path}")


def format_rfc2822_date(iso_date: str | None, fallback_rfc2822: str | None = None) -> str:
    """Formats YYYY-MM-DD as an RFC 2822 timestamp suitable for deb-changelog(5)."""
    if iso_date:
        dt = datetime.strptime(iso_date, "%Y-%m-%d").replace(hour=12, tzinfo=UTC)
        return format_datetime(dt)
    if fallback_rfc2822:
        return fallback_rfc2822
    return format_datetime(datetime.now(UTC))


def markdown_to_deb_bullets(body: str) -> list[str]:
    """Converts Markdown headings, prose paragraphs, and bullets into deb-changelog(5) bullet lines."""
    items: list[str] = []
    current: list[str] = []

    def flush() -> None:
        if current:
            items.append(" ".join(current))
            current.clear()

    for raw in body.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("###"):
            flush()
        elif stripped.startswith(("- ", "* ")):
            flush()
            current.append(stripped[2:].strip())
        else:
            current.append(stripped)
    flush()

    return [
        textwrap.fill(item, width=78, initial_indent="  * ", subsequent_indent="    ")
        for item in (items or ["Release update."])
    ]


def render_debian_changelog(
    entries: list[ReleaseEntry],
    package: str,
    maintainer: str,
    fallback_date: str | None = None,
) -> str:
    """Renders parsed changelog entries in deb-changelog(5) format."""
    stanzas: list[str] = []
    for entry in entries:
        bullets = "\n".join(markdown_to_deb_bullets(entry.body))
        stamp = format_rfc2822_date(entry.date, fallback_date)
        stanzas.append(
            f"{package} ({entry.version}-1) unstable; urgency=medium\n\n"
            f"{bullets}\n\n"
            f" -- {maintainer}  {stamp}"
        )
    return "\n\n".join(stanzas) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read project version from pyproject.toml and format CHANGELOG.md for Debian and releases."
    )
    parser.add_argument("--pyproject", type=Path, default=Path("pyproject.toml"))
    parser.add_argument("--changelog", type=Path, default=Path("CHANGELOG.md"))
    parser.add_argument("--control", type=Path, default=Path("packaging/debian/control"))
    parser.add_argument("--package", default="zen-tuner")
    parser.add_argument("--date", default=None, help="Fallback RFC 2822 date when an entry omits YYYY-MM-DD")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--version", action="store_true", help="Print project version from pyproject.toml")
    mode.add_argument("--debian", action="store_true", help="Print full Debian changelog")
    mode.add_argument("--notes", nargs="?", const="", metavar="VERSION", help="Print Markdown notes for VERSION")
    args = parser.parse_args(argv)

    project_version = read_project_version(args.pyproject)
    if args.version:
        print(project_version)
        return 0

    entries, unreleased = parse_changelog(args.changelog.read_text(encoding="utf-8"))
    if args.debian:
        if not entries or entries[0].version != project_version:
            entries = [ReleaseEntry(project_version, None, unreleased or f"Release {project_version}."), *entries]
        maintainer = read_maintainer(args.control)
        sys.stdout.write(render_debian_changelog(entries, args.package, maintainer, args.date))
        return 0

    target = args.notes or project_version
    for entry in entries:
        if entry.version == target:
            print(entry.body)
            return 0
    print(f"Version '{target}' not found in {args.changelog}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
