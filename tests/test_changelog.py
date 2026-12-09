"""
Unit tests for CHANGELOG.md parsing, Debian changelog generation, and CLI release notes extraction.
"""

import importlib.util
from pathlib import Path
import re

import pytest


import zen_tuner


def _load_changelog_module():
    path = Path(__file__).resolve().parent.parent / "packaging" / "changelog.py"
    spec = importlib.util.spec_from_file_location("packaging_changelog", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


chg = _load_changelog_module()


def test_parse_changelog_skips_unreleased():
    md = (
        "# Changelog\n\n"
        "## [Unreleased]\n\n"
        "### Added\n"
        "- Work in progress.\n\n"
        "## [1.0.1](https://example.invalid/v1.0.1) - 2026-12-09\n\n"
        "### Fixed\n"
        "- Fixed bug A.\n\n"
        "## [1.0.0] - 2026-12-01\n\n"
        "Initial release.\n"
    )
    entries = chg.parse_changelog(md)
    assert [(e.version, e.date) for e in entries] == [("1.0.1", "2026-12-09"), ("1.0.0", "2026-12-01")]
    assert "Fixed bug A." in entries[0].body
    assert "Initial release." in entries[1].body


def test_parse_changelog_requires_release():
    with pytest.raises(ValueError, match="No released versions"):
        chg.parse_changelog("# Changelog\n\n## [Unreleased]\n- Stuff\n")


def test_render_debian_changelog_format():
    entries = chg.parse_changelog(
        "## [1.2.3] - 2026-12-09\n\n"
        "### Added\n"
        "- A long changelog bullet item that wraps cleanly across seventy-eight columns "
        "in standard Debian changelog format.\n"
    )
    rendered = chg.render_debian_changelog(entries, "zen-tuner", "Maintainer <m@example.org>")
    lines = rendered.splitlines()
    assert lines[0] == "zen-tuner (1.2.3-1) unstable; urgency=medium"
    assert lines[2].startswith("  * A long changelog bullet item")
    assert lines[3].startswith("    ")
    assert all(len(line) <= 78 for line in lines[2:-1] if line)
    # deb-changelog(5) requires exactly two spaces between maintainer and RFC 2822 timestamp
    assert re.match(r"^ -- Maintainer <m@example\.org>  Wed, 09 Dec 2026 12:00:00 \+0000$", lines[-1])


def test_cli_against_repo_changelog(capsys):
    assert chg.main(["--version"]) == 0
    latest = capsys.readouterr().out.strip()
    assert latest == zen_tuner.get_version()

    assert chg.main(["--notes", latest]) == 0
    notes = capsys.readouterr().out
    assert "### Added" in notes

    assert chg.main(["--debian"]) == 0
    deb = capsys.readouterr().out
    assert f"zen-tuner ({latest}-1) unstable; urgency=medium" in deb
    assert "zen-tuner (1.0.0-1) unstable; urgency=medium" in deb
    assert " -- Emanuel Komínek <drake127@planescape.cz>  " in deb

    assert chg.main(["--notes", "9.9.9"]) == 1
