import sqlite3
from pathlib import Path

import pytest

from canada_vigilance_mcp._extract import Extract, ExtractFormatError
from canada_vigilance_mcp._store import SCHEMA_VERSION, build_database, read_meta

from .conftest import FIXTURES


def test_fixture_database_holds_every_record_and_clean_checks(fixture_db):
    with sqlite3.connect(fixture_db) as connection:
        meta = read_meta(connection)
        assert meta["schema_version"] == SCHEMA_VERSION
        assert meta["extract_date"] == "2026-08-31"
        checks = meta["load_checks"]
        assert checks["rows"]["reports"] == 102
        assert checks["rows"]["report_drug"] == 470
        assert checks["dates_out_of_range"] == {}
        assert checks["unparsed_numbers"] == {}
        assert checks["records_with_line_breaks"] == {"report_drug": 1, "report_drug_indication": 1, "drug_products": 1}
        assert checks["integrity"]["report_drug_without_report"] == 0
        assert connection.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 102


def test_dates_are_iso_and_1965_to_1968_stay_in_the_1900s(fixture_db):
    with sqlite3.connect(fixture_db) as connection:
        years = [
            r[0]
            for r in connection.execute(
                "SELECT DISTINCT substr(date_received, 1, 4) FROM reports WHERE date_received < '1970' ORDER BY 1"
            )
        ]
        assert years == ["1965", "1966", "1967", "1968", "1969"]
        assert connection.execute("SELECT MAX(date_received) FROM reports").fetchone()[0] <= "2026-08-31"


def test_views_show_labels_as_text(fixture_db):
    with sqlite3.connect(fixture_db) as connection:
        row = connection.execute(
            "SELECT report_no, date_received, report_type, gender, age_years, age_unit, seriousness, source "
            "FROM v_reports WHERE report_id = 28"
        ).fetchone()
        assert row == ("000000028", "1973-06-01", "Spontaneous", "Female", 39.0, "Years", "Serious", "Hospital")
        roles = {r[0] for r in connection.execute("SELECT DISTINCT role FROM v_report_drug")}
        assert {"Suspect", "Concomitant"} <= roles
        pt = connection.execute("SELECT pt, soc FROM v_reactions WHERE report_id = 28 AND pt = 'Vomiting'").fetchone()
        assert pt == ("Vomiting", "Gastrointestinal disorders")


def test_multiline_product_name_is_stored_whole(fixture_db):
    with sqlite3.connect(fixture_db) as connection:
        name = connection.execute("SELECT drugname FROM drug_products WHERE drug_product_id = 46289").fetchone()[0]
        assert name == "OXYCODONE\nHYDROCHLORIDE"


def test_failed_build_keeps_the_existing_database(tmp_path):
    source = tmp_path / "cvponline_extract_20260831"
    source.mkdir()
    for path in FIXTURES.glob("*.txt"):
        (source / path.name).write_bytes(path.read_bytes())
    dest = tmp_path / "db.sqlite"
    dest.write_text("previous database")
    with (source / "reactions.txt").open("a", encoding="utf-8") as handle:
        handle.write('"1"$"2"$"3"\n')
    with Extract(source) as extract, pytest.raises(ExtractFormatError):
        build_database(extract, dest)
    assert dest.read_text() == "previous database"
    assert not Path(str(dest) + ".partial").exists()
