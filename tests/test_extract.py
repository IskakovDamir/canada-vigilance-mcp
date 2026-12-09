import io
import zipfile
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import pytest

from canada_vigilance_mcp._extract import (
    COLUMNS,
    Extract,
    ExtractFormatError,
    extract_date_from_name,
    parse_date,
    records,
)

FIXTURES = Path(__file__).parent / "fixtures" / "cvponline_extract_20260831"


def test_python_two_digit_years_would_put_1965_in_2065():
    # The reason for the explicit century rule: strptime's %y maps 00-68 to 2000-2068.
    assert datetime.strptime("01-JAN-65", "%d-%b-%y").year == 2065


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("01-JAN-65", "1965-01-01"),
        ("31-DEC-65", "1965-12-31"),
        ("15-JUN-66", "1966-06-15"),
        ("29-FEB-68", "1968-02-29"),
        ("31-DEC-68", "1968-12-31"),
        ("01-JAN-69", "1969-01-01"),
        ("05-JUN-73", "1973-06-05"),
        ("31-DEC-99", "1999-12-31"),
        ("01-JAN-00", "2000-01-01"),
        ("31-AUG-26", "2026-08-31"),
    ],
)
def test_parse_date_century_rule_for_a_2026_extract(text, expected):
    assert parse_date(text, 2026) == expected


def test_parse_date_rule_follows_the_extract_year():
    # Two-digit 27 belongs to 2027 only once the extract itself is from 2027 or later.
    assert parse_date("01-JAN-27", 2026) == "1927-01-01"
    assert parse_date("01-JAN-27", 2027) == "2027-01-01"


def test_parse_date_empty_and_invalid():
    assert parse_date("", 2026) is None
    with pytest.raises(ExtractFormatError, match="expected DD-MON-YY"):
        parse_date("1965-01-01", 2026)
    with pytest.raises(ExtractFormatError, match="expected DD-MON-YY"):
        parse_date("01-XYZ-65", 2026)
    with pytest.raises(ExtractFormatError, match="Invalid date"):
        parse_date("30-FEB-65", 2026)


def test_records_split_on_separator_and_keep_unescaped_quotes():
    lines = ['"1"$"TYLENOL "EXTRA" STRENGTH"$"x"\n', '"2"$""$"y"\n']
    assert list(records(lines, 3)) == [["1", 'TYLENOL "EXTRA" STRENGTH', "x"], ["2", "", "y"]]


def test_records_join_a_field_with_a_line_break_and_skip_the_blank_line_after_it():
    lines = ['"1"$"GRAVOL\n', 'TABLETS"$"x"\n', "\n", '"2"$"B"$"y"\n']
    assert list(records(lines, 3)) == [["1", "GRAVOL\nTABLETS", "x"], ["2", "B", "y"]]


def test_records_keep_a_blank_line_inside_a_field():
    lines = ['"1"$"first\n', "\n", 'third"$"x"\n']
    assert list(records(lines, 3)) == [["1", "first\n\nthird", "x"]]


def test_records_reject_too_many_fields():
    with pytest.raises(ExtractFormatError, match="has 4 fields, expected 3"):
        list(records(['"1"$"a"$"b"$"c"\n'], 3, name="t.txt"))


def test_records_reject_a_file_that_ends_inside_a_record():
    with pytest.raises(ExtractFormatError, match="ends inside the record starting on line 2"):
        list(records(['"1"$"a"$"b"\n', '"2"$"open\n'], 3, name="t.txt"))


def test_extract_date_from_name():
    assert extract_date_from_name("cvponline_extract_20260831.zip") == date(2026, 8, 31)
    assert extract_date_from_name("/x/cvponline_extract_20260831") == date(2026, 8, 31)
    with pytest.raises(ExtractFormatError):
        extract_date_from_name("extract_extrait.zip")


def test_every_fixture_record_has_the_documented_column_count():
    with Extract(FIXTURES) as extract:
        assert extract.extract_date == date(2026, 8, 31)
        for table, columns in COLUMNS.items():
            rows = list(extract.rows(table))
            assert rows, table
            assert {len(r) for r in rows} == {len(columns)}, table


def test_fixture_reports_from_1965_to_1968_land_in_the_1900s():
    with Extract(FIXTURES) as extract:
        idx = COLUMNS["reports"].index("DATRECEIVED")
        years = Counter(int(parse_date(r[idx], extract.extract_date.year)[:4]) for r in extract.rows("reports"))
    for year in (1965, 1966, 1967, 1968, 1969):
        assert years[year] >= 4, year
    assert not [y for y in years if y > 2026]
    assert min(years) == 1965


def test_fixture_fields_keep_their_unescaped_quotes():
    with Extract(FIXTURES) as extract:
        quoted = [r for r in extract.rows("drug_product_ingredients") if any('"' in f for f in r)]
    assert quoted
    assert all(len(r) == len(COLUMNS["drug_product_ingredients"]) for r in quoted)


def test_fixture_multiline_records_are_read_whole():
    # The three records of the 2026-08-31 extract that hold a line break inside a field, each followed by a blank line.
    with Extract(FIXTURES) as extract:
        split = {
            table: [r for r in extract.rows(table) if any("\n" in f for f in r)]
            for table in ("report_drug", "report_drug_indication", "drug_products")
        }
    assert [r[0] for r in split["report_drug"]] == ["4426739"]
    assert [r[0] for r in split["report_drug_indication"]] == ["4426739"]
    assert split["drug_products"] == [["46289", "OXYCODONE\nHYDROCHLORIDE"]]


def _zip_bytes(files: dict[str, bytes], compression: int) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=compression) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


@pytest.mark.parametrize("compression", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_reads_the_nested_zip_as_health_canada_ships_it(tmp_path, compression):
    inner = _zip_bytes({p.name: p.read_bytes() for p in FIXTURES.glob("*.txt")}, zipfile.ZIP_DEFLATED)
    outer = tmp_path / "extract_extrait.zip"
    outer.write_bytes(_zip_bytes({"cvponline_extract_20260831.zip": inner}, compression))
    with Extract(outer) as extract:
        assert extract.inner_name == "cvponline_extract_20260831.zip"
        assert extract.extract_date == date(2026, 8, 31)
        assert len(list(extract.rows("reports"))) == 100
    assert [p.name for p in tmp_path.iterdir()] == ["extract_extrait.zip"]


def test_rejects_an_archive_without_the_inner_extract(tmp_path):
    outer = tmp_path / "extract_extrait.zip"
    outer.write_bytes(_zip_bytes({"readme.pdf": b"x"}, zipfile.ZIP_STORED))
    with pytest.raises(ExtractFormatError, match="expected one cvponline_extract_YYYYMMDD.zip"):
        Extract(outer)
