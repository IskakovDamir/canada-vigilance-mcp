"""Finding products and active ingredients as they are named in the Canada Vigilance data."""

from __future__ import annotations

import json
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from canada_vigilance_mcp.mcp import READ_ONLY, mcp
from canada_vigilance_mcp.tools._common import (
    Match,
    SearchBy,
    database,
    like_pattern,
    product_names_for_ingredient,
    source,
    unfiltered_count,
)


@mcp.tool(annotations=READ_ONLY)
def search_products(
    query: str,
    search_by: SearchBy = "brand_name",
    match: Match = "contains",
    limit: int = 25,
) -> dict[str, Any]:
    """Find brand names or active ingredients in the Canada Vigilance data, with how many reports name each as suspect.

    Use the exact names this tool returns in `summarize_reports` and `top_reactions`. Health Canada notes that one
    active ingredient can be sold under several brand names, so an ingredient search covers more products.

    Parameters
    ----------
    query : str
        At least three letters, for example "gravol" or "semaglutide".
    search_by : str
        'brand_name' (default) or 'ingredient'.
    match : str
        'contains' (default) or 'begins_with'.
    limit : int
        Number of names to return, 1 to 100.

    Returns
    -------
    dict
        Matching names ordered by the number of reports that name them as suspect, the number of matches, and the
        source block.
    """
    text = query.strip()
    if len(text) < 3:
        raise ToolError("Give at least three letters, as Health Canada's own search requires.")
    if search_by not in ("brand_name", "ingredient"):
        raise ToolError("search_by must be 'brand_name' or 'ingredient'.")
    if match not in ("contains", "begins_with"):
        raise ToolError("match must be 'contains' or 'begins_with'.")
    if not 1 <= limit <= 100:
        raise ToolError("limit must be between 1 and 100.")
    db = database()
    connection = db.connection()
    pattern = like_pattern(text, begins_with=match == "begins_with")
    results: list[dict[str, Any]] = []
    if search_by == "brand_name":
        groups = connection.execute(
            "SELECT UPPER(drugname) AS name, json_group_array(drug_product_id) FROM drug_products "
            "WHERE drugname LIKE ? ESCAPE '\\' GROUP BY name",
            (pattern,),
        ).fetchall()
        for name, ids in groups:
            product_ids = sorted(json.loads(ids))
            results.append(
                {
                    "name": name,
                    "products": len(product_ids),
                    "reports_as_suspect": unfiltered_count(connection, product_ids=product_ids),
                    "drug_product_ids": product_ids[:20],
                    "active_ingredients": [
                        r[0]
                        for r in connection.execute(
                            "SELECT DISTINCT LOWER(active_ingredient_name) FROM drug_product_ingredients "
                            "WHERE drug_product_id IN (SELECT value FROM json_each(?)) ORDER BY 1 LIMIT 20",
                            (ids,),
                        )
                    ],
                }
            )
    else:
        names = [
            r[0]
            for r in connection.execute(
                "SELECT DISTINCT LOWER(active_ingredient_name) FROM drug_product_ingredients "
                "WHERE active_ingredient_name LIKE ? ESCAPE '\\'",
                (pattern,),
            )
        ]
        # Ingredient names of one group select the same product names, so one count serves the whole group.
        group_of = dict(
            connection.execute(
                "SELECT ingredient, group_id FROM ingredient_groups WHERE ingredient LIKE ? ESCAPE '\\'", (pattern,)
            )
        )
        counted: dict[int, tuple[int, int]] = {}
        for name in names:
            group = group_of.get(name)
            if group is None:
                results.append({"name": name, "product_names": 0, "reports_as_suspect": 0})
                continue
            if group not in counted:
                product_names = product_names_for_ingredient(connection, name) or []
                counted[group] = (len(product_names), unfiltered_count(connection, product_names=product_names))
            results.append({"name": name, "product_names": counted[group][0], "reports_as_suspect": counted[group][1]})
    results.sort(key=lambda e: (-e["reports_as_suspect"], e["name"]))
    return {
        "query": text,
        "search_by": search_by,
        "match": match,
        "matches": len(results),
        "results": results[:limit],
        "notes": [
            "Names are shown in capitals for brand names and lower case for ingredients; the tools match them "
            "without regard to case.",
            "reports_as_suspect is the number of reports that name a matching product as suspect, the rule Health "
            "Canada's online search uses, and it equals what summarize_reports gives for the name with no filter. "
            "For an ingredient, product_names is the number of product names whose product records list it, and a "
            "report counts when it names a product with one of these names, as in Health Canada's search. The "
            "numbers are report counts and say nothing about incidence or risk.",
        ],
        "source": source(db),
    }
