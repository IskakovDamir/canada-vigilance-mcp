import sqlite3

import pytest
from mcp.client import Client
from mcp.server.mcpserver.exceptions import ToolError

import canada_vigilance_mcp
from canada_vigilance_mcp._extract import COLUMNS, Extract, parse_date
from canada_vigilance_mcp.tools import (
    database_status,
    get_report,
    products_for_reaction,
    search_products,
    search_reaction_terms,
    summarize_reports,
    top_reactions,
)
from canada_vigilance_mcp.tools._common import duplicate_summary

from .conftest import FIXTURES


def _fixture_reports(brand: str, roles: frozenset[str] | None = frozenset({"Suspect"})) -> dict[str, str]:
    """Independently count, from the fixture files, the reports naming a brand in the given roles."""
    with Extract(FIXTURES) as extract:
        products = {r[0] for r in extract.rows("drug_products") if r[1].upper() == brand.upper()}
        report_ids = {
            r[1] for r in extract.rows("report_drug") if r[2] in products and (roles is None or r[4] in roles)
        }
        c = COLUMNS["reports"]
        return {
            r[0]: parse_date(r[c.index("DATINTRECEIVED")], 2026) or ""
            for r in extract.rows("reports")
            if r[0] in report_ids
        }


def _fixture_ingredient_reports(ingredient: str) -> set[str]:
    """Independently apply Health Canada's ingredient rule to the fixture files and return the report ids.

    A report counts when it has a suspect row whose product name in capitals is the product name of an ingredient
    row for the ingredient, when it has a reaction term and when it has an initial received date.
    """
    with Extract(FIXTURES) as extract:
        names = {r[2] for r in extract.rows("drug_product_ingredients") if r[4].lower() == ingredient.lower()}
        named = {r[1] for r in extract.rows("report_drug") if r[3].upper() in names and r[4] == "Suspect"}
        with_reaction = {r[1] for r in extract.rows("reactions")}
        dated = {r[0] for r in extract.rows("reports") if r[COLUMNS["reports"].index("DATINTRECEIVED")]}
    return named & with_reaction & dated


def _assert_source(result):
    source = result["source"]
    assert source["publisher"] == "Health Canada"
    assert source["data_to"] == "2026-08-31"
    assert "must not be used to determine the incidence" in source["caveat"]
    assert "Open Government Licence - Canada" in source["licence"]


def test_search_products_finds_brand_and_counts_suspect_reports(db_manager):
    result = search_products("gravol", match="begins_with")
    first = result["results"][0]
    assert first["name"] == "GRAVOL"
    assert first["reports_as_suspect"] == len(_fixture_reports("GRAVOL"))
    assert "dimenhydrinate" in first["active_ingredients"]
    _assert_source(result)


def test_search_products_by_ingredient_and_input_checks(db_manager):
    result = search_products("dimenhyd", search_by="ingredient")
    assert any(r["name"] == "dimenhydrinate" for r in result["results"])
    with pytest.raises(ToolError, match="at least three letters"):
        search_products("gr")
    with pytest.raises(ToolError, match="search_by"):
        search_products("gravol", search_by="atc")


def test_summarize_reports_matches_an_independent_count(db_manager):
    expected = _fixture_reports("GRAVOL")
    result = summarize_reports(brand_names=["gravol"])
    assert result["reports"] == len(expected) > 0
    assert sum(y["reports"] for y in result["by_year"]) == len(expected)
    years = {d[:4] for d in expected.values() if d}
    assert {y["year"] for y in result["by_year"]} - {"unknown"} == years
    assert sum(result["by_seriousness"].values()) == len(expected)
    assert result["reports_with_duplicate_groups_collapsed"] <= result["reports"]
    assert result["selection"]["role"] == "suspect"
    _assert_source(result)


def test_summarize_reports_roles_and_filters(db_manager):
    suspect = summarize_reports(brand_names=["GRAVOL"])["reports"]
    anyrole = summarize_reports(brand_names=["GRAVOL"], role="any")["reports"]
    assert anyrole == len(_fixture_reports("GRAVOL", roles=None)) >= suspect
    expected_2000 = {k for k, d in _fixture_reports("GRAVOL").items() if d >= "2000-01-01"}
    assert summarize_reports(brand_names=["GRAVOL"], date_from="2000")["reports"] == len(expected_2000)
    with pytest.raises(ToolError, match="after date_to"):
        summarize_reports(brand_names=["GRAVOL"], date_from="2010", date_to="2000")


def test_reports_without_an_initial_received_date_are_left_out_on_the_initial_basis(db_manager):
    # Health Canada's search shows 1,831 reports for METOPROLOL by initial received date; versions up to 0.1.3 gave
    # 1,833 because they counted reports 000212184 and 000212185, which have no initial received date.
    reports = _fixture_reports("METOPROLOL")
    undated = sorted(k for k, day in reports.items() if not day)
    assert undated == ["212184", "212185"]
    result = summarize_reports(brand_names=["METOPROLOL"])
    assert result["reports"] == len(reports) - 2
    assert all(row["year"] != "unknown" for row in result["by_year"])
    assert any(n.startswith("2 reports match and have no initial received date") for n in result["notes"])
    assert search_products("metoprolol")["results"][0]["reports_as_suspect"] == len(reports) - 2
    top = top_reactions(brand_names=["METOPROLOL"])
    assert top["reports_for_selection"] == len(reports) - 2
    assert any("no initial received date" in n for n in top["notes"])
    latest = summarize_reports(brand_names=["METOPROLOL"], date_basis="latest")
    assert latest["reports"] == len(reports)
    assert not any("no initial received date" in n for n in latest["notes"])
    assert not any("no initial received date" in n for n in summarize_reports(brand_names=["GRAVOL"])["notes"])


def test_products_for_reaction_leaves_out_reports_without_an_initial_received_date(db_manager):
    # Report 000212185 lists Anxiety and has no initial received date.
    initial = products_for_reaction(["Anxiety"])
    latest = products_for_reaction(["Anxiety"], date_basis="latest")
    assert latest["reports_listing_reaction"] == initial["reports_listing_reaction"] + 1
    assert any(n.startswith("1 report matches and has no initial received date") for n in initial["notes"])
    assert not any(p["brand_name"] == "METOPROLOL" for p in initial["products"])
    assert any(p["brand_name"] == "METOPROLOL" for p in latest["products"])


def test_an_exact_brand_name_lists_the_other_brand_names_that_contain_it(db_manager):
    # In the 2026-08-31 extract the name OZEMPIC has 310 reports and nine brand names contain OZEMPIC, with 1,250
    # reports together; versions up to 0.1.3 returned 310 with no hint. In the fixtures CODEINE is one product
    # name and three longer names contain it.
    result = summarize_reports(brand_names=["codeine"])
    assert result["reports"] == 1
    assert result["selection"]["brand_names_containing"] == [
        {
            "requested": "codeine",
            "other_names": 3,
            "reports_as_suspect_all_names_together": 2,
            "names": [
                {"name": "CODEINE PHOSPHATE/GUAIFENESIN/PHENIRAMINE MALEATE", "reports_as_suspect": 1},
                {"name": "TYLENOL WITH CODEINE", "reports_as_suspect": 1},
                {"name": "TYLENOL #1 (CAFFEINE/CODEINE PHOSPHATE/PARACETAMOL)", "reports_as_suspect": 0},
            ],
        }
    ]
    assert "exactly that name" in result["selection"]["brand_names_note"]
    for entry in result["selection"]["brand_names_containing"][0]["names"]:
        assert summarize_reports(brand_names=[entry["name"]])["reports"] == entry["reports_as_suspect"]
    alone = summarize_reports(brand_names=["GRAVOL"])["selection"]
    assert "brand_names_containing" not in alone and "brand_names_note" not in alone
    assert "brand_names_containing" in top_reactions(brand_names=["CODEINE"])["selection"]


@pytest.mark.parametrize(
    "argument",
    [
        {"date_to": "2019-13"},
        {"date_from": "2019-13"},
        {"date_from": "2019-00"},
        {"date_from": "2019-02-31"},
        {"date_to": "2019-06-31"},
        {"date_to": "2019-02-29"},
        {"date_from": "0000"},
        {"date_from": "June 2019"},
        {"date_to": "2019-6-1"},
    ],
)
def test_dates_that_are_not_calendar_dates_are_refused(db_manager, argument):
    # Before 0.1.4 date_to="2019-13" crashed with a bare "Error executing tool", and date_from="2019-13",
    # 2019-02-31 and 2019-06-31 were accepted and compared as text.
    with pytest.raises(ToolError, match=r"is not a date this tool can read.*2019-06-30"):
        summarize_reports(brand_names=["GRAVOL"], **argument)


@pytest.mark.parametrize(
    ("text", "end", "expected"),
    [
        ("2019", False, "2019-01-01"),
        ("2019", True, "2019-12-31"),
        ("2019-06", False, "2019-06-01"),
        ("2019-06", True, "2019-06-30"),
        ("2020-02", True, "2020-02-29"),
        ("2019-02", True, "2019-02-28"),
        (" 2019-06-30 ", True, "2019-06-30"),
        (None, True, None),
        ("", False, None),
    ],
)
def test_partial_dates_become_the_first_or_last_day(text, end, expected):
    from canada_vigilance_mcp.tools._common import normalise_date

    assert normalise_date(text, end=end) == expected


def _fixture_ages(brand: str) -> list[float | None]:
    """Read the ages in years of the dated fixture reports that name a brand as suspect."""
    wanted = {k for k, day in _fixture_reports(brand).items() if day}
    c = COLUMNS["reports"]
    with Extract(FIXTURES) as extract:
        return [
            float(r[c.index("AGE_Y")]) if r[c.index("AGE_Y")] else None
            for r in extract.rows("reports")
            if r[0] in wanted
        ]


def test_an_age_filter_says_how_many_reports_without_an_age_it_leaves_out(db_manager):
    # Health Canada's search shows 149 GRAVOL reports for "From 66, To All": 69 with an age of 66 or more and 80
    # with no age. age_from=66 gives 69, and before 0.1.4 nothing said that 80 reports had been left out.
    ages = _fixture_ages("GRAVOL")
    without_age = sum(1 for a in ages if a is None)
    assert 0 < without_age < len(ages)
    older = summarize_reports(brand_names=["GRAVOL"], age_from=40)
    assert older["reports"] == sum(1 for a in ages if a is not None and a >= 40) > 0
    note = f"The age filter leaves out {without_age} reports that pass the other filters and have no age."
    assert any(n.startswith(note) for n in older["notes"])
    ranged = summarize_reports(brand_names=["GRAVOL"], age_from=18, age_to=65)
    assert ranged["reports"] == sum(1 for a in ages if a is not None and 18 <= a <= 65)
    assert any(n.startswith(note) for n in ranged["notes"])
    assert older["reports"] + summarize_reports(brand_names=["GRAVOL"], age_to=39.999)["reports"] + without_age == len(
        ages
    )
    assert any(
        n.startswith("The age filter leaves out") for n in top_reactions(brand_names=["GRAVOL"], age_to=17)["notes"]
    )
    assert any(
        n.startswith("The age filter leaves out") for n in products_for_reaction(["Vomiting"], age_to=17)["notes"]
    )
    assert not any("age filter" in n for n in summarize_reports(brand_names=["GRAVOL"])["notes"])


def test_summarize_reports_unknown_name_suggests_alternatives(db_manager):
    with pytest.raises(ToolError, match="No product is named 'GRAVOLL'.*GRAVOL"):
        summarize_reports(brand_names=["GRAVOLL"])
    with pytest.raises(ToolError, match="at least one brand name or active ingredient"):
        summarize_reports()


def test_top_reactions_counts_reports_and_gives_no_percentages(db_manager):
    result = top_reactions(brand_names=["GRAVOL"], limit=5)
    counts = [t["reports"] for t in result["terms"]]
    assert counts == sorted(counts, reverse=True)
    assert all(c <= result["reports_for_selection"] for c in counts)
    assert all(set(t) == {"term", "reports", "system_organ_class"} for t in result["terms"])
    soc = top_reactions(brand_names=["GRAVOL"], level="system_organ_class", limit=3)
    assert all("system_organ_class" not in t for t in soc["terms"])
    _assert_source(result)


def test_products_for_reaction(db_manager):
    result = products_for_reaction(["Vomiting"], limit=10)
    assert result["reports_listing_reaction"] >= 1
    assert result["reaction_terms"] == ["Vomiting"]
    assert any(p["brand_name"] == "GRAVOL" for p in result["products"])
    assert any("numerical comparisons" in n for n in result["notes"])
    with pytest.raises(ToolError, match="not a reaction term"):
        products_for_reaction(["Vomitting"])


def _fixture_reports_listing(terms: set[str]) -> set[str]:
    """Independently find, in the fixture files, the dated reports that list a preferred term or organ class."""
    c = COLUMNS["reactions"]
    with Extract(FIXTURES) as extract:
        listing = {
            r[1]
            for r in extract.rows("reactions")
            if r[c.index("PT_NAME_ENG")] in terms or r[c.index("SOC_NAME_ENG")] in terms
        }
        dated = {r[0] for r in extract.rows("reports") if r[COLUMNS["reports"].index("DATINTRECEIVED")]}
    return listing & dated


@pytest.mark.parametrize(
    ("term", "suggestion"),
    [
        ("Diarrhea", "Diarrhoea"),
        ("Hematoma", "Haematoma"),
        ("Dyspnea", "Dyspnoea"),
        ("eyelid edema", "Eyelid oedema"),
        ("Vomitting", "Vomiting"),
        ("Chest", "Chest pain"),
    ],
)
def test_an_unknown_reaction_term_gets_close_matches_and_the_search_tool(db_manager, term, suggestion):
    # Before 0.1.4 "Diarrhea", "Anemia" and "Hemorrhage" failed with no suggestion at all.
    with pytest.raises(ToolError) as error:
        products_for_reaction([term])
    message = str(error.value)
    assert f"{term!r} is not a reaction term" in message
    assert f"'{suggestion}'" in message.split("Close matches:")[1]
    assert "British spelling" in message
    assert "Use search_reaction_terms" in message
    with pytest.raises(ToolError, match="Use search_reaction_terms"):
        summarize_reports(brand_names=["GRAVOL"], reaction_terms=[term])


def test_an_everyday_word_for_a_reaction_points_to_the_search_tool(db_manager):
    with pytest.raises(ToolError, match="'Heart attack' is not a reaction term.*Use search_reaction_terms"):
        products_for_reaction(["Heart attack"])


def test_search_reaction_terms_finds_terms_with_report_counts(db_manager):
    result = search_reaction_terms("diarrh")
    assert result["results"] == [
        {
            "term": "Diarrhoea",
            "level": "preferred_term",
            "reports": len(_fixture_reports_listing({"Diarrhoea"})),
            "system_organ_class": "Gastrointestinal disorders",
        }
    ]
    assert products_for_reaction(["Diarrhoea"])["reports_listing_reaction"] == result["results"][0]["reports"]
    american = search_reaction_terms("Diarrhea")
    assert american["results"] == result["results"]
    assert any("British spelling" in n and "diarrhoea" in n for n in american["notes"])
    begins = search_reaction_terms("card", match="begins_with")["results"]
    assert {r["term"] for r in begins} >= {"Cardiac disorders", "Cardiac arrest"}
    assert all(r["term"].lower().startswith("card") for r in begins)
    assert all(
        r["level"] == "preferred_term" for r in search_reaction_terms("disorder", level="preferred_term")["results"]
    )
    counts = [r["reports"] for r in search_reaction_terms("pain", limit=200)["results"]]
    assert counts and counts == sorted(counts, reverse=True)
    _assert_source(result)


def test_search_reaction_terms_lists_the_system_organ_classes(db_manager):
    result = search_reaction_terms(level="system_organ_class", limit=200)
    classes = {r["term"]: r["reports"] for r in result["results"]}
    assert result["matches"] == len(classes) > 20
    assert classes["Gastrointestinal disorders"] == len(_fixture_reports_listing({"Gastrointestinal disorders"}))
    assert all(r["level"] == "system_organ_class" and "system_organ_class" not in r for r in result["results"])
    with pytest.raises(ToolError, match="at least three letters"):
        search_reaction_terms("")
    with pytest.raises(ToolError, match="at least three letters"):
        search_reaction_terms("di", level="system_organ_class")
    with pytest.raises(ToolError, match="level must be"):
        search_reaction_terms("nausea", level="llt")


def test_a_system_organ_class_is_accepted_as_a_reaction_term(db_manager):
    # Health Canada's search lets a user pick a system organ class; before 0.1.4 the server refused these names.
    gravol = set(_fixture_reports("GRAVOL"))
    expected = gravol & _fixture_reports_listing({"Gastrointestinal disorders"})
    result = summarize_reports(brand_names=["GRAVOL"], reaction_terms=["gastrointestinal disorders"])
    assert result["reports"] == len(expected) > 0
    assert any("['Gastrointestinal disorders']" in n for n in result["notes"])
    both = gravol & _fixture_reports_listing({"Gastrointestinal disorders", "Somnolence"})
    assert summarize_reports(brand_names=["GRAVOL"], reaction_terms=["Gastrointestinal disorders", "Somnolence"])[
        "reports"
    ] == len(both)
    listing = products_for_reaction(["Gastrointestinal disorders"])
    assert listing["reports_listing_reaction"] == len(_fixture_reports_listing({"Gastrointestinal disorders"}))
    assert listing["reaction_terms"] == ["Gastrointestinal disorders"]


def test_blank_reaction_terms_are_refused(db_manager):
    # Before 0.1.4 reaction_terms=[" "] gave 0 reports and no error.
    for blank in ([" "], [], [""]):
        with pytest.raises(ToolError, match="Give at least one reaction term"):
            summarize_reports(brand_names=["GRAVOL"], reaction_terms=blank)
        with pytest.raises(ToolError, match="Give at least one reaction term"):
            products_for_reaction(blank)
    assert summarize_reports(brand_names=["GRAVOL"], reaction_terms=None)["reports"] == len(_fixture_reports("GRAVOL"))


def test_products_for_reaction_by_ingredient_uses_the_ingredient_rule_and_joins_synonyms(db_manager):
    # Health Canada's search shows 28 reports for oxycodone with Serotonin syndrome, and so does summarize_reports;
    # versions up to 0.1.3 gave 16 here and listed each synonym as a row of its own. In the fixtures report
    # 000701188 lists Rash macular and names CEFOTAXIME and METRONIDAZOLE 5 MG/ML INJECTION as suspect.
    result = products_for_reaction(["Rash macular"], group_by="ingredient", limit=200)
    rows = {p["ingredient"]: p for p in result["products"]}
    assert rows["cefotaxime"]["reports"] == 1
    assert rows["cefotaxime"]["names_with_same_products"] == ["cefodizime sodium", "cefodizime", "cefodizime disodium"]
    assert rows["metronidazole"]["names_with_same_products"] == ["metronidazol", "metronidazolum"]
    assert "cefodizime" not in rows
    assert any("names_with_same_products" in n for n in result["notes"])
    for row in result["products"]:
        for name in [row["ingredient"], *row.get("names_with_same_products", [])]:
            same = summarize_reports(ingredients=[name], reaction_terms=["Rash macular"])
            assert same["reports"] == row["reports"], name


def test_products_for_reaction_by_ingredient_agrees_with_summarize_reports_for_every_row(db_manager):
    result = products_for_reaction(["Vomiting"], group_by="ingredient", limit=200)
    assert result["products"]
    counts = [p["reports"] for p in result["products"]]
    assert counts == sorted(counts, reverse=True)
    for row in result["products"]:
        same = summarize_reports(ingredients=[row["ingredient"]], reaction_terms=["Vomiting"])
        assert same["reports"] == row["reports"], row["ingredient"]


def test_get_report_by_number(db_manager):
    result = get_report("28")
    report = result["report"]
    assert report["report_no"] == "000000028"
    assert report["date_initial_received"] == "1973-06-01"
    assert result["serious_criteria"] == {"hospitalization": True}
    gravol = next(p for p in result["products"] if p["brand_name"] == "GRAVOL")
    assert gravol["role"] == "Suspect"
    assert gravol["active_ingredients"] == ["dimenhydrinate"]
    assert {r["preferred_term"] for r in result["reactions"]} >= {"Vomiting", "Chest pain"}
    with pytest.raises(ToolError, match="No report numbered"):
        get_report("999999999")


@pytest.mark.parametrize(
    "number",
    [
        "E2B_02059300",
        "e2b_02059300",
        "E2B-02059300",
        "E2B 02059300",
        "e2b02059300",
        "02059300",
        "2059300",
        " 902059300 ",
    ],
)
def test_get_report_reads_an_e2b_number_in_any_form(db_manager, number):
    # Before 0.1.4 only the exact form E2B_02059300 was found.
    assert get_report(number)["report"]["report_no"] == "E2B_02059300"


def test_get_report_reads_bare_digits_as_the_nine_digit_number_and_names_the_e2b_twin(db_manager):
    # 43,151 E2B numbers of the 2026-08-31 extract have digits that are also a nine-digit report number.
    result = get_report("701188")
    assert result["report"]["report_no"] == "000701188"
    assert any("A different report is numbered E2B_00701188" in n for n in result["notes"])
    twin = get_report("e2b-00701188")
    assert twin["report"]["report_no"] == "E2B_00701188"
    assert [p["brand_name"] for p in twin["products"]] == ["MOVANTIK"]
    assert not any("A different report" in n for n in twin["notes"])
    assert not any("A different report" in n for n in get_report("28")["notes"])


def test_get_report_error_states_both_forms_of_a_report_number(db_manager):
    with pytest.raises(ToolError, match=r"nine digits such as 000000028.*E2B_ followed by eight digits"):
        get_report("E2B_99999999")
    with pytest.raises(ToolError, match=r"nine digits such as 000000028.*E2B_ followed by eight digits"):
        get_report("report 28")


async def test_an_unknown_argument_is_refused_over_mcp(db_manager):
    # Before 0.1.4 year=2019 was dropped without a word and the count for all years came back.
    async with Client(canada_vigilance_mcp.mcp) as client:
        bad = await client.call_tool("summarize_reports", {"brand_names": ["GRAVOL"], "year": 2019})
        assert bad.is_error
        message = bad.content[0].text
        assert "summarize_reports: it has no argument named 'year'" in message
        assert "date_from, date_to" in message
        assert bad.structured_content is None
        two = await client.call_tool("get_report", {"report_number": "28", "id": 1, "full": True})
        assert two.is_error and "'id' or 'full'" in two.content[0].text
        good = await client.call_tool("summarize_reports", {"brand_names": ["GRAVOL"], "date_from": "2019"})
        assert not good.is_error
        status = await client.call_tool("database_status", {})
        assert not status.is_error


def test_get_report_separates_citations_from_the_literature_flag(db_manager):
    # Before 0.1.4 get_report("28") returned literature_references ["N"], the letter that 218,600 rows of the
    # 2026-08-31 extract hold in place of a citation.
    plain = get_report("28")
    assert plain["literature_references"] == []
    assert plain["literature_reference_flag"] == "N"
    assert any("does not explain the letters" in n for n in plain["notes"])
    cited = get_report("000212184")
    assert cited["literature_references"] == [
        'Sirois F. "Visual Hallucinations and Metoprolol". Psychosomatics. 2006 DEC;47:537-538.',
        "Sirois F. Metoprolol: Delirium and visual hallucinations: 2 case reports.. Reactions Weekly. 2007 JAN 20;1135:22-23.",
    ]
    assert "literature_reference_flag" not in cited
    assert not any("literature_reference_flag" in n for n in cited["notes"])


def test_top_reactions_orders_equal_counts_by_term(db_manager):
    # Before 0.1.4 terms with the same count came in an arbitrary order.
    for level in ("preferred_term", "system_organ_class"):
        terms = top_reactions(brand_names=["GRAVOL"], level=level, limit=200)["terms"]
        keys = [(-t["reports"], t["term"]) for t in terms]
        assert keys == sorted(keys)
        assert len({t["reports"] for t in terms}) < len(terms)


def test_get_report_keeps_a_product_name_with_a_line_break(db_manager):
    result = get_report("907298215")
    oxycodone = next(p for p in result["products"] if p["report_drug_id"] == 4426739)
    assert oxycodone["brand_name"] == "OXYCODONE\nHYDROCHLORIDE"
    assert oxycodone["role"] == "Concomitant"
    assert len(result["products"]) == 97


def test_duplicate_groups_collapse_to_one(db_manager, fixture_db):
    with sqlite3.connect(fixture_db) as connection:
        ids = [
            r[0]
            for r in connection.execute("SELECT report_id FROM reports WHERE report_no IN ('000308123', '000308444')")
        ]
        assert len(ids) == 2
        summary = duplicate_summary(connection, ids)
    assert summary["reports_flagged_as_duplicates"] == 2
    assert summary["reports_with_duplicate_groups_collapsed"] == 1


def test_database_status_ready(db_manager):
    result = database_status()
    assert result["ready"] is True
    assert result["data_to"] == "2026-08-31"


async def test_tools_over_mcp(db_manager):
    async with Client(canada_vigilance_mcp.mcp) as client:
        ok = await client.call_tool("summarize_reports", {"brand_names": ["GRAVOL"]})
        assert not ok.is_error
        assert ok.structured_content["reports"] == len(_fixture_reports("GRAVOL"))
        bad = await client.call_tool("summarize_reports", {"brand_names": ["NOPE NOPE"]})
        assert bad.is_error
        assert "No product is named" in bad.content[0].text


def test_an_ingredient_counts_every_report_that_names_a_product_with_a_listed_name(db_manager):
    # Health Canada's search shows 77 reports for cefodizime in the 2026-08-31 extract. One product record named
    # CEFOTAXIME (42926) lists cefodizime and no report in the fixtures names it; the two fixture reports name the
    # other record called CEFOTAXIME (28244), which lists only cefotaxime. They count because the name matches.
    result = summarize_reports(ingredients=["cefodizime"])
    assert result["reports"] == 2
    assert _fixture_ingredient_reports("cefodizime") == {"701188", "1049760"}
    assert result["selection"]["product_names"] == [{"name": "CEFOTAXIME", "reports": 2}]
    assert "by product name" in result["selection"]["product_names_note"]
    assert "products" not in result["selection"]
    assert summarize_reports(ingredients=["CEFOTAXIME"])["reports"] == 2


def test_a_product_named_after_an_ingredient_does_not_count_for_it(db_manager):
    # Health Canada's search shows 1 report for guanethidine. Versions up to 0.1.3 added the product whose brand
    # name is GUANETHIDINE, which lists guanethidine sulfate, and gave 25. In the fixtures report 000102220 names
    # that product and report 000099671 names ISMELIN-ESIDRIX, the one product that lists guanethidine.
    assert summarize_reports(brand_names=["GUANETHIDINE"])["reports"] == 1
    result = summarize_reports(ingredients=["guanethidine"])
    assert result["reports"] == 1
    assert result["selection"]["product_names"] == [{"name": "ISMELIN-ESIDRIX", "reports": 1}]
    assert _fixture_ingredient_reports("guanethidine") == {"99671"}


def test_the_ingredient_rule_compares_the_report_name_in_capitals(db_manager):
    # Report E2B_02059300 names "Trelegy Ellipta" in mixed case. The record TRELEGY ELLIPTA in capitals lists
    # umeclidinium bromide, so the report counts for it. In the fixtures umeclidinium is listed only by the record
    # written "Trelegy Ellipta", and a name with lower-case letters never equals a name in capitals.
    assert summarize_reports(ingredients=["umeclidinium bromide"])["reports"] == 1
    assert _fixture_ingredient_reports("umeclidinium bromide") == {"902059300"}
    with_lower_case_name = summarize_reports(ingredients=["umeclidinium"])
    assert with_lower_case_name["reports"] == 0
    assert with_lower_case_name["selection"]["product_names_matched"] == 0
    assert _fixture_ingredient_reports("umeclidinium") == set()
    assert summarize_reports(brand_names=["trelegy ellipta"])["reports"] == 1


@pytest.mark.parametrize(
    "ingredient",
    ["dimenhydrinate", "cefodizime", "guanethidine", "umeclidinium bromide", "acetaminophen", "codeine phosphate"],
)
def test_ingredient_counts_match_an_independent_count(db_manager, ingredient):
    expected = _fixture_ingredient_reports(ingredient)
    assert summarize_reports(ingredients=[ingredient])["reports"] == len(expected)
    assert top_reactions(ingredients=[ingredient])["reports_for_selection"] == len(expected)
    found = search_products(ingredient, search_by="ingredient", limit=100)["results"]
    assert next(r for r in found if r["name"] == ingredient)["reports_as_suspect"] == len(expected)


def test_the_ingredient_rule_capitalises_letters_outside_a_to_z(db_manager):
    # Health Canada's search shows 10,170 reports for levonorgestrel and 815 for darbepoetin alfa. Capitals of the
    # letters a to z alone give 10,169 and 817: report 000914232 names "Stérilet Mirena" and the ingredient list
    # holds STÉRILET MIRENA, so é has to become É, and report 000712323 names an ARANESP product with the micro
    # sign, whose capital is the Greek letter Μ, so that name is no longer the name in the ingredient list.
    assert _fixture_ingredient_reports("levonorgestrel") == {"914232"}
    result = summarize_reports(ingredients=["levonorgestrel"])
    assert result["reports"] == 1
    assert result["selection"]["product_names"] == [{"name": "STÉRILET MIRENA", "reports": 1}]
    assert _fixture_ingredient_reports("darbepoetin alfa") == set()
    darbepoetin = summarize_reports(ingredients=["darbepoetin alfa"])
    assert darbepoetin["reports"] == 0
    assert darbepoetin["selection"]["product_names_matched"] == 0
    assert summarize_reports(brand_names=["stérilet mirena"])["reports"] == 1
    assert "drugname_upper" not in get_report("000914232")["products"][0]
    rows = products_for_reaction(["Dysmenorrhoea"], group_by="ingredient", limit=200)["products"]
    assert [r["ingredient"] for r in rows] == ["levonorgestrel"]
    assert rows[0]["names_with_same_products"] == ["levonorgestrel acetate"]


def test_brand_names_and_ingredients_are_counted_together(db_manager):
    both = summarize_reports(brand_names=["GRAVOL"], ingredients=["cefodizime"])
    assert both["reports"] == len(_fixture_reports("GRAVOL")) + 2
    assert both["selection"]["products_matched"] == 1
    assert both["selection"]["product_names"] == [{"name": "CEFOTAXIME", "reports": 2}]
    with pytest.raises(ToolError, match="No product lists the active ingredient 'cefodizim'.*cefodizime"):
        summarize_reports(ingredients=["cefodizim"])


@pytest.mark.parametrize(
    ("age_years", "age", "unit", "group"),
    [
        (None, None, None, "unknown"),
        (0.0, 0.0, "Years", "unknown"),
        (0.0, 3.0, "Hours", "neonate"),
        (0.068, 25.0, "Days", "neonate"),
        (0.071, 26.0, "Days", "infant"),
        (0.5, 6.0, "Months", "infant"),
        (1.0, 1.0, "Years", "child"),
        (12.9, 12.9, "Years", "child"),
        (13.0, 13.0, "Years", "adolescent"),
        (18.0, 18.0, "Years", "adult"),
        (65.0, 65.0, "Years", "adult"),
        (65.5, 65.5, "Years", "elderly"),
    ],
)
def test_health_canada_age_groups(age_years, age, unit, group):
    from canada_vigilance_mcp.tools._common import age_group

    assert age_group(age_years, age, unit) == group


def test_get_report_links_to_health_canada(db_manager):
    assert get_report("28")["health_canada_url"] == (
        "https://cvp-pcv.hc-sc.gc.ca/arq-rei/report-rapport?id=000000028&lang=eng"
    )


def test_a_report_without_reaction_terms_is_not_counted(db_manager):
    # Report 000099507 (1968) names PARNATE, LIBRIUM and PROSTIGMIN as suspect and has no reaction term in the
    # extract. Health Canada's online search leaves such reports out (197 tranylcypromine reports shown, 198 in the
    # extract), so the counts do too, while the report itself can still be read.
    assert summarize_reports(brand_names=["PARNATE"])["reports"] == 0
    assert search_products("parnate")["results"][0]["reports_as_suspect"] == 0
    report = get_report("000099507")
    assert {p["brand_name"] for p in report["products"]} >= {"PARNATE", "LIBRIUM", "PROSTIGMIN"}
    assert report["reactions"] == []


def test_the_note_about_a_newer_extract_names_both_ways_to_build():
    from canada_vigilance_mcp._source import source_block

    block = source_block(
        {"extract_date": "2026-08-31", "source_last_modified": "Thu, 03 Dec 2026 19:28:50 GMT"},
        {"remote_last_modified": "Sat, 02 Jan 2027 10:00:00 GMT"},
    )
    assert block["newer_extract_available"] is True
    assert "`uvx canada-vigilance-mcp build` (or `canada-vigilance-mcp build` after `pip install`)" in block["note"]


def test_the_citation_of_a_database_built_from_a_local_file_gives_the_build_date():
    # Before 0.1.4 such a database had no download date and the citation said "Accessed" with today's date, so it
    # changed every day.
    from canada_vigilance_mcp._source import source_block

    local = source_block({"extract_date": "2026-08-31", "downloaded_at": None, "built_at": "2026-12-01T10:00:00Z"})
    assert "Ottawa: Health Canada. Database built from a local file on 1 December 2026. https://" in local["citation"]
    assert "Accessed" not in local["citation"]
    assert "local file" in local["built_from"]
    downloaded = source_block(
        {"extract_date": "2026-08-31", "downloaded_at": "2026-12-08T09:00:00Z", "built_at": "2026-12-09T10:00:00Z"}
    )
    assert "Ottawa: Health Canada. Accessed 8 December 2026. https://" in downloaded["citation"]
    assert "built_from" not in downloaded
