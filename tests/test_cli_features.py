from pathlib import Path

import pytest

from sena_pmis.cli import build_parser, parse_date_range, output_stem


def test_parse_date_range_supports_single_date():
    assert parse_date_range(date="2026-05-14", start=None, end=None) == ["2026-05-14"]


def test_parse_date_range_expands_inclusive_range():
    assert parse_date_range(date=None, start="2026-05-11", end="2026-05-13") == [
        "2026-05-11",
        "2026-05-12",
        "2026-05-13",
    ]


def test_parse_date_range_rejects_mixed_or_reversed_range():
    with pytest.raises(SystemExit):
        parse_date_range(date="2026-05-14", start="2026-05-11", end="2026-05-13")
    with pytest.raises(SystemExit):
        parse_date_range(date=None, start="2026-05-14", end="2026-05-13")


def test_output_stem_distinguishes_single_and_range():
    assert output_stem("green", ["2026-05-14"]) == "inout_green_2026-05-14"
    assert output_stem("cho", ["2026-05-11", "2026-05-12"]) == "inout_cho_2026-05-11_2026-05-12"


def test_browser_inout_accepts_date_or_from_to_but_not_both():
    parser = build_parser()
    args = parser.parse_args(["browser-inout", "--site", "green", "--date", "today", "--xlsx"])
    assert args.date == "today"
    args = parser.parse_args(["browser-inout", "--site", "green", "--from", "2026-05-11", "--to", "2026-05-13", "--xlsx"])
    assert args.start == "2026-05-11"
    assert args.end == "2026-05-13"
    with pytest.raises(SystemExit):
        parser.parse_args(["browser-inout", "--site", "green", "--date", "today", "--from", "2026-05-11", "--to", "2026-05-13"])


def test_project_contains_install_script_and_readme():
    root = Path(__file__).resolve().parents[1]
    assert (root / "scripts" / "install.sh").exists()
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "browser-inout" in readme
    assert "green" in readme and "cho" in readme
