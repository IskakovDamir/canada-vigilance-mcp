"""Counting tools: report counts and trends for products, their reaction terms, and products for a reaction."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from canada_vigilance_mcp.mcp import mcp
from canada_vigilance_mcp.tools._common import (
    AGE_GROUP_DEFINITIONS,
    DateBasis,
    Filters,
    Missing,
    Role,
    Seriousness,
    Sex,
    age_group,
    database,
    duplicate_summary,
    flag,
    label_map,
    left_out_notes,
    role_filter,
    select_products,
    selected_reports_sql,
    source,
)

COUNT_NOTE = (
    "These are numbers of reports of suspected reactions sent to Health Canada. They are not numbers of patients "
    "with the reaction, not incidence and not risk, and they must not be used to compare products."
)
INGREDIENT_GROUP_NOTE = (
    "With group_by='ingredient' a report counts for an ingredient as in summarize_reports and in Health Canada's "
    "online search: the name of a product on the report, in capitals, is the name of a product record that lists "
    "the ingredient. Ingredient names that select the same product names always have the same count and share one "
    "row, with the other names in names_with_same_products. They are synonyms of the ingredient or the other "
    "ingredients of products that exist only as a combination."
)
SERIOUS_CRITERIA = (
    ("death", "death"),
    ("life_threatening", "life_threatening"),
    ("hospitalization", "hospitalization"),
    ("disability", "disability"),
    ("congenital_anomaly", "congenital_anomaly"),
    ("other_medically_important", "other_medically_important_condition"),
)


def _sorted_counts(counter: Counter[str]) -> dict[str, int]:
    return dict(sorted(counter.items(), key=lambda kv: (-kv[1], kv[0])))


@mcp.tool()
def summarize_reports(
    brand_names: list[str] | None = None,
    ingredients: list[str] | None = None,
    role: Role = "suspect",
    date_from: str | None = None,
    date_to: str | None = None,
    date_basis: DateBasis = "initial",
    seriousness: Seriousness | None = None,
    sex: Sex | None = None,
    age_from: float | None = None,
    age_to: float | None = None,
    reaction_terms: list[str] | None = None,
) -> dict[str, Any]:
    """Count Canada Vigilance reports that name a health product, by year, seriousness, outcome, sex, age and source.

    Give exact brand names or active ingredient names as `search_products` returns them; products matching any of
    them are counted together. By default a report counts when it names the product as suspect, the same rule as
    Health Canada's online search. Years and date filters use the initial received date unless `date_basis` is
    'latest'. `reaction_terms` (MedDRA preferred terms, exact) keeps only reports that list one of them.

    Counts are numbers of reports, not patients, incidence or risk, and must not be used to compare products.

    Parameters
    ----------
    brand_names : list[str] | None
        Exact brand names, for example ["GRAVOL"]. Case does not matter. A brand name selects only the products
        with exactly that name. When other brand names contain it (OZEMPIC is also part of longer names such as
        "OZEMPIC ONCE A WEEK"), `selection.brand_names_containing` lists them with the number of reports that
        name each as suspect, so that you can add the ones you want.
    ingredients : list[str] | None
        Exact active ingredient names, for example ["dimenhydrinate"].
    role : str
        'suspect' (default), 'suspect_or_interacting', 'concomitant' or 'any'.
    date_from, date_to : str | None
        2019, 2019-06 or 2019-06-30. Inclusive.
    date_basis : str
        'initial' (default) or 'latest' received date.
    seriousness : str | None
        'serious' or 'not_serious'.
    sex : str | None
        'female' or 'male'.
    age_from, age_to : float | None
        Age in years, inclusive.
    reaction_terms : list[str] | None
        Keep reports that list at least one of these MedDRA preferred terms.

    Returns
    -------
    dict
        The total number of reports, duplicate counts, breakdowns, notes and the source block with Health Canada's
        caveat.
    """
    db = database()
    connection = db.connection()
    selection = select_products(connection, brand_names, ingredients, role)
    filters = Filters.build(date_from, date_to, date_basis, seriousness, sex, age_from, age_to)
    terms = [t.strip() for t in reaction_terms or [] if t.strip()]
    pt_ids = _pt_ids(connection, terms) if terms else []

    def reports_sql(missing: Missing | None = None) -> tuple[str, list[Any]]:
        sql, params = selected_reports_sql(connection, selection, filters, missing=missing)
        if reaction_terms:
            sql += (
                " AND r.report_id IN (SELECT report_id FROM reactions WHERE pt_id IN (SELECT value FROM json_each(?)))"
            )
            params.append(json.dumps(pt_ids))
        return sql, params

    sql, params = reports_sql()
    rows = connection.execute(
        "SELECT r.report_id, r.date_initial_received, r.date_received, r.seriousness_id, r.outcome_id, r.gender_id, "
        "r.age_years, r.source_id, r.report_type_id, r.reporter_type_id, r.death, r.life_threatening, "
        "r.hospitalization, r.disability, r.congenital_anomaly, r.other_medically_important, r.age, r.age_unit_id "
        f"FROM reports r WHERE r.report_id IN ({sql})",
        params,
    ).fetchall()
    labels = label_map(
        connection, (i for row in rows for i in (row[3], row[4], row[5], row[7], row[8], row[9], row[17]))
    )

    def text(label: int | None) -> str:
        return labels.get(label, "not reported") if label is not None else "not reported"

    date_index = 1 if filters.date_basis == "initial" else 2
    by_year: Counter[str] = Counter()
    counters: dict[str, Counter[str]] = {k: Counter() for k in ("seriousness", "outcome", "sex", "age_group")}
    counters.update({"report_source": Counter(), "report_type": Counter(), "reporter_type": Counter()})
    criteria: Counter[str] = Counter()
    for row in rows:
        day = row[date_index]
        by_year[day[:4] if day else "unknown"] += 1
        counters["seriousness"][text(row[3])] += 1
        counters["outcome"][text(row[4])] += 1
        counters["sex"][text(row[5])] += 1
        counters["age_group"][age_group(row[6], row[16], labels.get(row[17]))] += 1
        counters["report_source"][text(row[7])] += 1
        counters["report_type"][text(row[8])] += 1
        counters["reporter_type"][text(row[9])] += 1
        for offset, (_, name) in enumerate(SERIOUS_CRITERIA):
            if flag(row[10 + offset]):
                criteria[name] += 1
    ids = [row[0] for row in rows]
    notes = [COUNT_NOTE]
    if reaction_terms:
        notes.append(f"Only reports that list at least one of: {terms}.")
    notes += left_out_notes(filters, lambda missing: _count(connection, *reports_sql(missing)))
    if selection.multi_ingredient_products:
        notes.append(
            f"{selection.multi_ingredient_products} of the matched products list more than one active ingredient "
            "name. The extract's ingredient list mixes synonyms of one ingredient (for example 'infliximab' and "
            "'infliximab, ca2 igg') with the ingredients of combination products, so this is an upper bound on "
            "combination products. For a combination product, Health Canada notes that it may not be possible to "
            "tell which ingredient, if any, was responsible for a reaction."
        )
    notes.append(
        "Age groups follow Health Canada's glossary: "
        + "; ".join(f"{k}, {v}" for k, v in AGE_GROUP_DEFINITIONS.items())
        + ". Reports without an age are counted as unknown."
    )
    notes.append(
        "serious_criteria counts reports that mark each criterion; a report can mark several, and older reports "
        "often mark none even when serious."
    )
    return {
        "selection": selection.describe(connection, sql, params),
        "filters": filters.describe(),
        "reports": len(rows),
        **duplicate_summary(connection, ids),
        "by_year": [{"year": y, "reports": n} for y, n in sorted(by_year.items())],
        **{f"by_{k}": _sorted_counts(v) for k, v in counters.items()},
        "serious_criteria": dict(criteria),
        "notes": notes,
        "source": source(db),
    }


def _count(connection: Any, sql: str, params: list[Any]) -> int:
    return connection.execute(f"SELECT COUNT(*) FROM ({sql})", params).fetchone()[0]


def _pt_ids(connection: Any, terms: list[str]) -> list[int]:
    ids: list[int] = []
    for term in terms:
        found = connection.execute(
            "SELECT label_id FROM labels WHERE value = ? COLLATE NOCASE AND label_id IN "
            "(SELECT pt_id FROM reactions WHERE pt_id = labels.label_id LIMIT 1)",
            (term,),
        ).fetchall()
        if not found:
            close = [
                r[0]
                for r in connection.execute(
                    "SELECT value FROM labels WHERE value LIKE ? AND label_id IN (SELECT pt_id FROM reactions "
                    "WHERE pt_id = labels.label_id LIMIT 1) LIMIT 8",
                    (f"%{term[:12]}%",),
                )
            ]
            raise ToolError(
                f"{term!r} is not a reaction term in the Canada Vigilance data (terms are MedDRA preferred terms)."
                + (f" Similar terms: {close}." if close else "")
            )
        ids.extend(r[0] for r in found)
    return ids


@mcp.tool()
def top_reactions(
    brand_names: list[str] | None = None,
    ingredients: list[str] | None = None,
    role: Role = "suspect",
    level: str = "preferred_term",
    limit: int = 25,
    date_from: str | None = None,
    date_to: str | None = None,
    date_basis: DateBasis = "initial",
    seriousness: Seriousness | None = None,
    sex: Sex | None = None,
    age_from: float | None = None,
    age_to: float | None = None,
) -> dict[str, Any]:
    """List the reaction terms most often reported with a health product, as numbers of reports.

    Each count is the number of reports that name the product (as suspect by default) and list the term. A report
    can list several terms. The counts are not frequencies among patients and the tool gives no percentages, since
    Health Canada's caveat rules out reading report counts as incidence.

    Parameters
    ----------
    brand_names, ingredients : list[str] | None
        Exact names as `search_products` returns them.
    role : str
        'suspect' (default), 'suspect_or_interacting', 'concomitant' or 'any'.
    level : str
        'preferred_term' (MedDRA preferred term, default) or 'system_organ_class'.
    limit : int
        Number of terms to return, 1 to 200.
    date_from, date_to, date_basis, seriousness, sex, age_from, age_to
        Report filters, as in `summarize_reports`.

    Returns
    -------
    dict
        The number of reports for the selection, the terms with their report counts, notes and the source block.
    """
    if level not in ("preferred_term", "system_organ_class"):
        raise ToolError("level must be 'preferred_term' or 'system_organ_class'.")
    if not 1 <= limit <= 200:
        raise ToolError("limit must be between 1 and 200.")
    db = database()
    connection = db.connection()
    selection = select_products(connection, brand_names, ingredients, role)
    filters = Filters.build(date_from, date_to, date_basis, seriousness, sex, age_from, age_to)
    sql, params = selected_reports_sql(connection, selection, filters)
    total = _count(connection, sql, params)
    column = "pt_id" if level == "preferred_term" else "soc_id"
    rows = connection.execute(
        f"SELECT x.{column}, COUNT(DISTINCT x.report_id) AS n FROM reactions x "
        f"WHERE x.report_id IN ({sql}) GROUP BY x.{column} ORDER BY n DESC LIMIT ?",
        [*params, limit],
    ).fetchall()
    names = label_map(connection, (r[0] for r in rows))
    terms = [{"term": names.get(r[0], "not reported"), "reports": r[1]} for r in rows]
    if level == "preferred_term":
        socs = dict(
            connection.execute(
                "SELECT x.pt_id, l.value FROM reactions x JOIN labels l ON l.label_id = x.soc_id "
                "WHERE x.pt_id IN (SELECT value FROM json_each(?)) GROUP BY x.pt_id",
                (json.dumps([r[0] for r in rows]),),
            )
        )
        for term, row in zip(terms, rows, strict=True):
            term["system_organ_class"] = socs.get(row[0])
    return {
        "selection": selection.describe(connection, sql, params),
        "filters": filters.describe(),
        "level": level,
        "reports_for_selection": total,
        "terms": terms,
        "notes": [
            COUNT_NOTE,
            "Each count is a number of reports that list the term; a report can list several terms, so the counts "
            "add up to more than the number of reports.",
            *left_out_notes(
                filters,
                lambda missing: _count(
                    connection, *selected_reports_sql(connection, selection, filters, missing=missing)
                ),
            ),
        ],
        "source": source(db),
    }


@mcp.tool()
def products_for_reaction(
    reaction_terms: list[str],
    group_by: str = "brand_name",
    role: Role = "suspect",
    limit: int = 25,
    date_from: str | None = None,
    date_to: str | None = None,
    date_basis: DateBasis = "initial",
    seriousness: Seriousness | None = None,
    sex: Sex | None = None,
    age_from: float | None = None,
    age_to: float | None = None,
) -> dict[str, Any]:
    """List the health products most often named in reports of a reaction, as numbers of reports.

    The counts show which products appear most in reports of the reaction. They depend on how widely each product is
    used, how long it has been marketed and how much attention the reaction received, so they say nothing about which
    product is riskier. Health Canada's caveat says numerical comparisons between products should not be made.

    Parameters
    ----------
    reaction_terms : list[str]
        Exact MedDRA preferred terms, for example ["Serotonin syndrome"]. Reports listing any of them count.
    group_by : str
        'brand_name' (default) or 'ingredient'. With 'ingredient' each count equals what `summarize_reports` gives
        for that ingredient and the reaction terms, and ingredient names that select the same product names share
        one row, with the other names in `names_with_same_products`.
    role : str
        'suspect' (default), 'suspect_or_interacting', 'concomitant' or 'any'.
    limit : int
        Number of products to return, 1 to 200.
    date_from, date_to, date_basis, seriousness, sex, age_from, age_to
        Report filters, as in `summarize_reports`.

    Returns
    -------
    dict
        The number of reports listing the reaction, the products with their report counts, notes and the source block.
    """
    if group_by not in ("brand_name", "ingredient"):
        raise ToolError("group_by must be 'brand_name' or 'ingredient'.")
    if not 1 <= limit <= 200:
        raise ToolError("limit must be between 1 and 200.")
    terms = [t.strip() for t in reaction_terms if t.strip()]
    if not terms:
        raise ToolError("Give at least one reaction term.")
    db = database()
    connection = db.connection()
    filters = Filters.build(date_from, date_to, date_basis, seriousness, sex, age_from, age_to)
    pt_ids = _pt_ids(connection, terms)

    def listing_sql(missing: Missing | None = None) -> tuple[str, list[Any]]:
        where, filter_params = filters.sql(connection, missing=missing)
        sql = (
            "SELECT r.report_id FROM reports r WHERE r.report_id IN (SELECT report_id FROM reactions "
            f"WHERE pt_id IN (SELECT value FROM json_each(?))){where}"
        )
        return sql, [json.dumps(pt_ids), *filter_params]

    reports_sql, params = listing_sql()
    total = _count(connection, reports_sql, params)
    role_sql, role_params = role_filter(connection, role)
    if group_by == "brand_name":
        rows = connection.execute(
            "SELECT UPPER(p.drugname) AS name, COUNT(DISTINCT d.report_id) AS n FROM report_drug d "
            "JOIN drug_products p ON p.drug_product_id = d.drug_product_id "
            f"WHERE d.report_id IN ({reports_sql}){role_sql} GROUP BY name ORDER BY n DESC, name LIMIT ?",
            [*params, *role_params, limit],
        ).fetchall()
        products = [{"brand_name": r[0], "reports": r[1]} for r in rows]
    else:
        # The same rule as for an ingredient in summarize_reports: the product name of the report row, in
        # capitals, is the product name of an ingredient list row. Ingredient names that select the same product
        # names always get the same count, so each such group is one row.
        rows = connection.execute(
            "SELECT i.ingredient, g.group_id, COUNT(DISTINCT d.report_id) AS n FROM report_drug d "
            "JOIN ingredient_group_products g ON g.drugname = UPPER(d.drugname) "
            "JOIN ingredient_groups i ON i.group_id = g.group_id AND i.position = 0 "
            f"WHERE d.report_id IN ({reports_sql}){role_sql} GROUP BY g.group_id ORDER BY n DESC, i.ingredient LIMIT ?",
            [*params, *role_params, limit],
        ).fetchall()
        products = []
        for ingredient, group_id, reports in rows:
            others = [
                r[0]
                for r in connection.execute(
                    "SELECT ingredient FROM ingredient_groups WHERE group_id = ? AND position > 0 ORDER BY position",
                    (group_id,),
                )
            ]
            entry: dict[str, Any] = {"ingredient": ingredient, "reports": reports}
            if others:
                entry["names_with_same_products"] = others
            products.append(entry)
    return {
        "reaction_terms": terms,
        "filters": filters.describe(),
        "role": role,
        "group_by": group_by,
        "reports_listing_reaction": total,
        "products": products,
        "notes": [
            COUNT_NOTE,
            "A report can name several products, so the counts add up to more than the number of reports. Brand "
            "names are grouped without regard to case.",
            *([INGREDIENT_GROUP_NOTE] if group_by == "ingredient" else []),
            "Do not rank products by risk from these counts: Health Canada's caveat says numerical comparisons "
            "should not be made between reactions associated with different health products.",
            *left_out_notes(filters, lambda missing: _count(connection, *listing_sql(missing))),
        ],
        "source": source(db),
    }
