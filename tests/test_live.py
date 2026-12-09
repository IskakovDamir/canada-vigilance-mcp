import pytest

from canada_vigilance_mcp import _database
from canada_vigilance_mcp.tools import summarize_reports

pytestmark = pytest.mark.live

# Counts from Health Canada's online search on 2026-12-08, extract with data to 2026-08-31 (see docs/validation.md).
CHECKED = [
    ({"brand_names": ["GRAVOL"]}, 615),
    ({"brand_names": ["TRINTELLIX"]}, 454),
    ({"ingredients": ["dimenhydrinate"]}, 1099),
    ({"ingredients": ["cyclobenzaprine"]}, 685),
    ({"ingredients": ["bisoprolol"]}, 1067),
    ({"brand_names": ["GRAVOL"], "seriousness": "serious", "date_from": "2000-01-01", "date_to": "2019-12-31"}, 230),
    # Added 2026-12-09: a report without reaction terms names PARNATE, and Health Canada leaves it out.
    ({"ingredients": ["tranylcypromine"]}, 197),
    ({"brand_names": ["TNKASE"]}, 166),
    ({"brand_names": ["TOBRADEX"]}, 24),
    (
        {
            "brand_names": ["TRINTELLIX"],
            "sex": "female",
            "date_basis": "latest",
            "date_from": "2020",
            "date_to": "2024",
        },
        82,
    ),
]


@pytest.fixture
def real_database(monkeypatch):
    """Use the database in the real user cache, which `canada-vigilance-mcp build` creates."""
    monkeypatch.delenv("CANADA_VIGILANCE_MCP_CACHE_DIR", raising=False)
    meta = _database.current_meta()
    if meta is None:
        pytest.skip("no local database; run `uvx canada-vigilance-mcp build` first")
    if meta["extract_date"] != "2026-08-31":
        pytest.skip(f"the local database holds the extract to {meta['extract_date']}, not the one checked")
    _database.use_manager(None)


@pytest.mark.parametrize(("arguments", "health_canada"), CHECKED)
def test_counts_match_health_canada_online_search(real_database, arguments, health_canada):
    assert summarize_reports(**arguments)["reports"] == health_canada


def test_duplicate_counts_for_gravol(real_database):
    result = summarize_reports(brand_names=["GRAVOL"])
    assert result["reports_flagged_as_duplicates"] == 184
    assert result["reports_with_duplicate_groups_collapsed"] == 464
