"""Checks against a database built from Health Canada's real extract; run with ``pytest --live -m live``.

The tests read the database in the user cache folder, or in ``CANADA_VIGILANCE_MCP_CACHE_DIR`` when the caller sets
it, and never build or download anything themselves. The first group holds for any extract, and the weekly workflow
runs it after building from the extract Health Canada serves that week. The second group repeats numbers read from
Health Canada's online search for the extract with data to 2026-08-31 (docs/validation.md) and skips itself on any
other extract, because every monthly extract changes the counts.
"""

import pytest

from canada_vigilance_mcp import _database
from canada_vigilance_mcp._store import SCHEMA_VERSION
from canada_vigilance_mcp.tools import (
    get_report,
    products_for_reaction,
    search_products,
    search_reaction_terms,
    summarize_reports,
    top_reactions,
)

from .conftest import CALLER_CACHE_DIR

pytestmark = pytest.mark.live

CHECKED_EXTRACT = "2026-08-31"
ALL_DATES = {"date_from": "1965-01-01", "date_to": "2026-08-31"}

# Counts shown by Health Canada's online search for the extract with data to 2026-08-31, with all reaction terms
# unless one is named. docs/validation.md gives the date of each search.
BRAND_COUNTS = [
    ({"brand_names": ["GRAVOL"]}, 615),
    ({"brand_names": ["TRINTELLIX"]}, 454),
    ({"brand_names": ["GRAVOL"], "seriousness": "serious", "date_from": "2000-01-01", "date_to": "2019-12-31"}, 230),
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
    ({"brand_names": ["TNKASE"]}, 166),
    ({"brand_names": ["TOBRADEX"]}, 24),
    ({"brand_names": ["INVOKANA"]}, 1119),
    ({"brand_names": ["invokana"]}, 1119),
    ({"brand_names": ["TRELEGY ELLIPTA"]}, 543),
    ({"brand_names": ["Trelegy Ellipta"]}, 543),
    ({"brand_names": ["APO-HYDRO"]}, 62),
    ({"brand_names": ["RADIOTHERAPY"]}, 51),
    ({"brand_names": ["DIPROSONE CREAM 0.05%"]}, 1),
    # Three reports have no initial received date: one names ZYLOPRIM and two name METOPROLOL.
    ({"brand_names": ["ZYLOPRIM"]}, 180),
    ({"brand_names": ["ZYLOPRIM"], "date_basis": "latest", **ALL_DATES}, 181),
    ({"brand_names": ["METOPROLOL"]}, 1831),
    # Age ranges with both ends.
    ({"brand_names": ["GRAVOL"], "age_from": 18, "age_to": 65}, 406),
    ({"brand_names": ["GRAVOL"], "age_from": 0, "age_to": 1}, 15),
    ({"brand_names": ["GRAVOL"], "age_from": 66, "age_to": 150}, 69),
    ({"brand_names": ["GRAVOL"], "age_from": 65, "age_to": 65}, 28),
    # A preferred term and a system organ class as the reaction term.
    ({"brand_names": ["GRAVOL"], "reaction_terms": ["Nausea"]}, 183),
    ({"brand_names": ["GRAVOL"], "reaction_terms": ["Gastrointestinal disorders"]}, 291),
]
# The active ingredients that fixed the ingredient rule of 0.1.4. The third number is what 0.1.3 returned.
INGREDIENT_COUNTS = [
    ("dimenhydrinate", 1099, 1099),
    ("cyclobenzaprine", 685, 685),
    ("bisoprolol", 1067, 1067),
    ("tranylcypromine", 197, 197),
    ("neostigmine methylsulfate", 46, 46),
    ("trastuzumab", 2909, 2908),
    ("aesculus hippocastanum extract", 30, 29),
    ("camellia sinensis dry leaf", 267, 234),
    ("warfarin", 3258, 2063),
    ("oxycodone", 6893, 4613),
    ("sertraline", 3081, 2315),
    ("acetylsalicylic acid", 10497, 8398),
    ("vitamin d", 4843, 1275),
    ("ranitidine", 2224, 1335),
    ("cefodizime", 77, 0),
    ("indometacin", 1658, 1925),
    ("guanethidine", 1, 25),
    ("magnesium hydroxide", 421, 402),
    ("pregabalin", 5254, 5250),
    ("umeclidinium bromide", 2894, 2760),
    # Product names with letters outside A to Z, which decide how the names are put in capitals.
    ("wasp venom protein", 1, 2),
    ("levonorgestrel", 10170, 10167),
    ("darbepoetin alfa", 815, 817),
]
# Searched on Health Canada's site after the count of 0.1.4 had been written down.
PREDICTED_COUNTS = [
    ("atorvastatin", 5717, 4668),
    ("duloxetine", 3074, 2189),
    ("amlodipine", 3599, 3024),
    ("acetaminophen", 15144, 14100),
]


@pytest.fixture
def real_database(monkeypatch):
    """Use the database that `canada-vigilance-mcp build` made, in the caller's cache folder or the user's."""
    if CALLER_CACHE_DIR:
        monkeypatch.setenv("CANADA_VIGILANCE_MCP_CACHE_DIR", CALLER_CACHE_DIR)
    else:
        monkeypatch.delenv("CANADA_VIGILANCE_MCP_CACHE_DIR", raising=False)
    meta = _database.current_meta()
    if meta is None:
        if _database.built_by_another_version():
            pytest.skip("the local database was built by an earlier version; run `uvx canada-vigilance-mcp build`")
        pytest.skip("no local database; run `uvx canada-vigilance-mcp build` first")
    _database.use_manager(None)
    return meta


@pytest.fixture
def checked_extract(real_database):
    """Skip unless the database holds the extract on which the counts were read from Health Canada's search."""
    if real_database["extract_date"] != CHECKED_EXTRACT:
        pytest.skip(f"the local database holds the extract to {real_database['extract_date']}, not {CHECKED_EXTRACT}")
    return real_database


def _connection():
    return _database.get_manager().database().connection()


# Checks that hold for any extract.


def test_the_database_is_built_with_the_current_schema(real_database):
    assert real_database["schema_version"] == SCHEMA_VERSION
    assert real_database["extract_name"].startswith("cvponline_extract_")
    assert real_database["extract_date"] >= CHECKED_EXTRACT


def test_the_load_checks_pass(real_database):
    checks = real_database["load_checks"]
    assert checks["unparsed_numbers"] == {}
    assert checks["dates_out_of_range"] == {}
    assert checks["integrity"]["report_drug_without_report"] == 0
    assert checks["integrity"]["reactions_without_report"] == 0
    assert checks["integrity"]["report_drug_without_product"] == 0


def test_no_table_is_empty(real_database):
    rows = real_database["load_checks"]["rows"]
    assert set(rows) == {
        "reports",
        "report_drug",
        "reactions",
        "drug_products",
        "drug_product_ingredients",
        "report_drug_indication",
        "report_links",
        "literature_reference",
        "gender_lx",
        "outcome_lx",
        "report_type_lx",
        "seriousness_lx",
        "source_lx",
    }
    assert all(count > 0 for count in rows.values()), rows
    assert rows["reports"] > 1_000_000
    connection = _connection()
    for table in (
        "reports",
        "report_drug",
        "reactions",
        "reaction_terms",
        "ingredient_groups",
        "ingredient_group_products",
    ):
        assert connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] > 0, table


@pytest.mark.parametrize(
    "arguments",
    [
        {"brand_names": ["GRAVOL"]},
        {"brand_names": ["TYLENOL"]},
        {"ingredients": ["acetaminophen"]},
        {"ingredients": ["warfarin"]},
        {"ingredients": ["dimenhydrinate"]},
    ],
)
def test_well_known_names_have_reports(real_database, arguments):
    result = summarize_reports(**arguments)
    assert result["reports"] > 0
    assert sum(row["reports"] for row in result["by_year"]) == result["reports"]
    assert sum(result["by_seriousness"].values()) == result["reports"]
    assert result["source"]["data_to"] == real_database["extract_date"]
    assert "must not be used to determine the incidence" in result["source"]["caveat"]
    assert top_reactions(**arguments, limit=1)["terms"][0]["reports"] > 0


def test_names_and_reaction_terms_can_be_found(real_database):
    brand = search_products("gravol", match="begins_with")["results"][0]
    assert brand["name"] == "GRAVOL"
    assert brand["reports_as_suspect"] == summarize_reports(brand_names=["GRAVOL"])["reports"]
    ingredient = search_products("warfarin", search_by="ingredient")["results"]
    assert any(r["name"] == "warfarin" and r["reports_as_suspect"] > 0 for r in ingredient)
    nausea = search_reaction_terms("nausea", match="begins_with")["results"][0]
    assert nausea["term"] == "Nausea" and nausea["reports"] > 0
    assert products_for_reaction(["Nausea"], limit=1)["reports_listing_reaction"] == nausea["reports"]
    assert len(search_reaction_terms(level="system_organ_class", limit=200)["results"]) >= 26
    assert search_reaction_terms("diarrhea")["results"][0]["term"] == "Diarrhoea"


def test_ingredient_rows_for_a_reaction_agree_with_summarize_reports(real_database):
    rows = products_for_reaction(["Serotonin syndrome"], group_by="ingredient", limit=5)["products"]
    assert len(rows) == 5
    for row in rows:
        same = summarize_reports(ingredients=[row["ingredient"]], reaction_terms=["Serotonin syndrome"])
        assert same["reports"] == row["reports"], row["ingredient"]


def test_a_report_can_be_read(real_database):
    number = _connection().execute("SELECT MIN(report_no) FROM reports").fetchone()[0]
    result = get_report(number)
    assert result["report"]["report_no"] == number
    assert result["products"]
    assert result["health_canada_url"].endswith(f"id={number}&lang=eng")


# Numbers read from Health Canada's online search for the extract with data to 2026-08-31.


@pytest.mark.parametrize(("arguments", "health_canada"), BRAND_COUNTS)
def test_counts_match_health_canada_online_search(checked_extract, arguments, health_canada):
    assert summarize_reports(**arguments)["reports"] == health_canada


@pytest.mark.parametrize(("ingredient", "health_canada", "version_0_1_3"), INGREDIENT_COUNTS)
def test_ingredient_counts_match_health_canada_online_search(checked_extract, ingredient, health_canada, version_0_1_3):
    result = summarize_reports(ingredients=[ingredient], **ALL_DATES)
    assert result["reports"] == health_canada
    assert sum(1 for name in result["selection"]["product_names"] if name["reports"] > 0) > 0
    found = search_products(ingredient, search_by="ingredient", limit=100)["results"]
    assert next(r for r in found if r["name"] == ingredient)["reports_as_suspect"] == health_canada


@pytest.mark.parametrize(("ingredient", "health_canada", "version_0_1_3"), PREDICTED_COUNTS)
def test_predicted_ingredient_counts_match_health_canada_online_search(
    checked_extract, ingredient, health_canada, version_0_1_3
):
    assert summarize_reports(ingredients=[ingredient])["reports"] == health_canada


def test_the_rule_of_0_1_3_gave_the_counts_recorded_for_it(checked_extract):
    # The 0.1.3 column of docs/validation.md: products that list the ingredient plus products whose brand name is
    # the ingredient name, matched on the product id, with reports that have no initial received date counted.
    connection = _connection()
    for ingredient, _, version_0_1_3 in INGREDIENT_COUNTS + PREDICTED_COUNTS:
        count = connection.execute(
            "SELECT COUNT(DISTINCT d.report_id) FROM report_drug d JOIN labels l ON l.label_id = d.role_id "
            "WHERE l.value = 'Suspect' AND d.drug_product_id IN (SELECT drug_product_id FROM drug_product_ingredients "
            "WHERE active_ingredient_name = :name COLLATE NOCASE UNION SELECT drug_product_id FROM drug_products "
            "WHERE drugname = :name COLLATE NOCASE) AND EXISTS (SELECT 1 FROM reactions x WHERE x.report_id = d.report_id)",
            {"name": ingredient},
        ).fetchone()[0]
        assert count == version_0_1_3, ingredient


def test_the_number_of_ingredient_names_whose_count_changed_in_0_1_4(checked_extract):
    # docs/validation.md and CHANGELOG.md: for how many active ingredient names the rule of 0.1.3 (see the test
    # above) and the rule of 0.1.4 give different counts.
    connection = _connection()
    by_name: dict[str, set[int]] = {}
    by_product: dict[int, set[int]] = {}
    undated: set[int] = set()
    for product_id, name, report_id, dated in connection.execute(
        "SELECT d.drug_product_id, d.drugname_upper, d.report_id, r.date_initial_received IS NOT NULL "
        "FROM report_drug d JOIN labels l ON l.label_id = d.role_id JOIN reports r ON r.report_id = d.report_id "
        "WHERE l.value = 'Suspect' AND EXISTS (SELECT 1 FROM reactions x WHERE x.report_id = d.report_id)"
    ):
        by_name.setdefault(name, set()).add(report_id)
        by_product.setdefault(product_id, set()).add(report_id)
        if not dated:
            undated.add(report_id)
    products_named: dict[str, set[int]] = {}
    for product_id, name in connection.execute("SELECT drug_product_id, LOWER(drugname) FROM drug_products"):
        products_named.setdefault(name, set()).add(product_id)
    listing: dict[str, set[int]] = {}
    names: dict[str, set[str]] = {}
    for product_id, name, ingredient in connection.execute(
        "SELECT drug_product_id, drugname, LOWER(active_ingredient_name) FROM drug_product_ingredients"
    ):
        listing.setdefault(ingredient, set()).add(product_id)
        names.setdefault(ingredient, set()).add(name)
    empty: set[int] = set()
    with_reports = lower = higher = tenth = large = large_changed = 0
    for ingredient, products in listing.items():
        old = len(empty.union(*(by_product.get(p, empty) for p in products | products_named.get(ingredient, empty))))
        new = len(empty.union(*(by_name.get(n, empty) for n in names[ingredient])) - undated)
        with_reports += bool(old or new)
        lower += old < new
        higher += old > new
        tenth += old != new and abs(old - new) > 0.1 * max(old, new)
        large += max(old, new) >= 1000
        large_changed += max(old, new) >= 1000 and old != new
    assert (len(listing), with_reports) == (20509, 18308)
    assert (lower + higher, lower, higher, tenth, large, large_changed) == (7031, 6839, 192, 4330, 1826, 1547)


def test_an_ingredient_with_a_reaction_term_matches_health_canada(checked_extract):
    # Health Canada's search shows 28 reports for oxycodone with Serotonin syndrome; 0.1.3 listed 16 for oxycodone
    # in products_for_reaction grouped by ingredient.
    assert summarize_reports(ingredients=["oxycodone"], reaction_terms=["Serotonin syndrome"])["reports"] == 28
    rows = products_for_reaction(["Serotonin syndrome"], group_by="ingredient", limit=200)["products"]
    assert next(r for r in rows if r["ingredient"] == "oxycodone") == {
        "ingredient": "oxycodone",
        "reports": 28,
        "names_with_same_products": ["dihydrohydroxycodeinone"],
    }
    assert summarize_reports(ingredients=["pregabalin"], date_from="2016-04-27", date_to="2016-04-27")["reports"] == 1


def test_an_open_age_range_leaves_out_the_reports_without_an_age(checked_extract):
    # Health Canada's search shows 149 GRAVOL reports for "From 66, To All": the 69 below plus 80 without an age.
    result = summarize_reports(brand_names=["GRAVOL"], age_from=66)
    assert result["reports"] == 69
    assert any(n.startswith("The age filter leaves out 80 reports") for n in result["notes"])
    assert result["reports"] + 80 == 149


def test_reports_without_an_initial_received_date(checked_extract):
    rows = (
        _connection()
        .execute("SELECT report_no FROM reports WHERE date_initial_received IS NULL ORDER BY report_no")
        .fetchall()
    )
    assert [r[0] for r in rows] == ["000165610", "000212184", "000212185"]
    zyloprim = summarize_reports(brand_names=["ZYLOPRIM"])
    assert any(n.startswith("1 report matches and has no initial received date") for n in zyloprim["notes"])
    metoprolol = summarize_reports(brand_names=["METOPROLOL"])
    assert any(n.startswith("2 reports match and have no initial received date") for n in metoprolol["notes"])


def test_duplicate_counts_for_gravol(checked_extract):
    result = summarize_reports(brand_names=["GRAVOL"])
    assert result["reports_flagged_as_duplicates"] == 184
    assert result["reports_with_duplicate_groups_collapsed"] == 464


def test_numbers_quoted_in_the_readme_and_the_notes(checked_extract):
    connection = _connection()
    # README: reports without a reaction term, and those of them that name a suspect product.
    no_reaction = "NOT EXISTS (SELECT 1 FROM reactions x WHERE x.report_id = r.report_id)"
    assert connection.execute(f"SELECT COUNT(*) FROM reports r WHERE {no_reaction}").fetchone()[0] == 587
    assert (
        connection.execute(
            f"SELECT COUNT(*) FROM reports r WHERE {no_reaction} AND EXISTS (SELECT 1 FROM report_drug d "
            "JOIN labels l ON l.label_id = d.role_id WHERE d.report_id = r.report_id AND l.value = 'Suspect')"
        ).fetchone()[0]
        == 578
    )
    # README and summarize_reports: the brand name OZEMPIC and the longer names that contain it.
    ozempic = summarize_reports(brand_names=["OZEMPIC"])
    assert ozempic["reports"] == 310
    containing = ozempic["selection"]["brand_names_containing"][0]
    assert containing["other_names"] == 8
    assert containing["reports_as_suspect_all_names_together"] == 1250
    # README: the product names behind the vitamin d count.
    vitamin_d = summarize_reports(ingredients=["vitamin d"])["selection"]
    assert vitamin_d["product_names_matched"] == 650
    assert vitamin_d["product_names"][:2] == [
        {"name": "ACTONEL", "reports": 952},
        {"name": "SYNTHROID", "reports": 928},
    ]
    assert summarize_reports(ingredients=["cefodizime"])["selection"]["product_names"] == [
        {"name": "CEFOTAXIME", "reports": 77}
    ]
    # The note of get_report on the letters N and Y of the literature references.
    flags = {
        r[0]: (r[1], r[2])
        for r in connection.execute(
            "SELECT f.reference, COUNT(DISTINCT f.report_id), COUNT(DISTINCT CASE WHEN t.value = 'Published' "
            "THEN f.report_id END) FROM literature_reference f JOIN reports r USING (report_id) "
            "LEFT JOIN labels t ON t.label_id = r.report_type_id WHERE f.reference IN ('N', 'Y') GROUP BY f.reference"
        )
    }
    assert flags == {"N": (218600, 128), "Y": (3045, 3043)}
    # get_report: E2B numbers whose digits are also a nine-digit report number.
    assert get_report("02316714")["report"]["report_no"] == "E2B_02316714"
    assert (
        connection.execute(
            "SELECT COUNT(*) FROM reports e WHERE e.report_no LIKE 'E2B!_%' ESCAPE '!' AND EXISTS (SELECT 1 FROM "
            "reports n WHERE n.report_no = printf('%09d', CAST(substr(e.report_no, 5) AS INTEGER)))"
        ).fetchone()[0]
        == 43151
    )
    # README examples.
    top = top_reactions(brand_names=["GRAVOL"], limit=2)["terms"]
    assert [(t["term"], t["reports"]) for t in top] == [("Nausea", 183), ("Fatigue", 150)]
    infarct = search_reaction_terms("infarct")["results"][0]
    assert (infarct["term"], infarct["reports"]) == ("Myocardial infarction", 9529)
    by_ingredient = products_for_reaction(["Serotonin syndrome"], group_by="ingredient", limit=5)["products"]
    assert by_ingredient[0] == {"ingredient": "paroxetine", "reports": 117}
    assert summarize_reports(ingredients=["warfarin"])["reports"] == 3258
    first = search_products("gravol", match="begins_with")["results"][0]
    assert (first["name"], first["products"], first["reports_as_suspect"]) == ("GRAVOL", 5, 615)
