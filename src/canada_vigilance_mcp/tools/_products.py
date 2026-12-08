"""Finding products and active ingredients as they are named in the Canada Vigilance data."""

from __future__ import annotations

import json
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from canada_vigilance_mcp.mcp import mcp
from canada_vigilance_mcp.tools._common import database, label_ids, source


@mcp.tool()
def search_products(
    query: str,
    search_by: str = "brand_name",
    match: str = "contains",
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
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"{escaped}%" if match == "begins_with" else f"%{escaped}%"
    suspect = json.dumps(label_ids(connection, ["Suspect"]))
    if search_by == "brand_name":
        groups = connection.execute(
            "SELECT UPPER(drugname) AS name, json_group_array(drug_product_id) FROM drug_products "
            "WHERE drugname LIKE ? ESCAPE '\\' GROUP BY name",
            (pattern,),
        ).fetchall()
    else:
        groups = connection.execute(
            "SELECT LOWER(active_ingredient_name) AS name, json_group_array(DISTINCT drug_product_id) "
            "FROM drug_product_ingredients WHERE active_ingredient_name LIKE ? ESCAPE '\\' GROUP BY name",
            (pattern,),
        ).fetchall()
        # Count products named after the ingredient too, as Health Canada's ingredient search does.
        groups = [
            (
                name,
                json.dumps(
                    sorted(
                        set(json.loads(ids))
                        | {
                            r[0]
                            for r in connection.execute(
                                "SELECT drug_product_id FROM drug_products WHERE drugname = ? COLLATE NOCASE", (name,)
                            )
                        }
                    )
                ),
            )
            for name, ids in groups
        ]
    results: list[dict[str, Any]] = []
    for name, ids in groups:
        product_ids = json.loads(ids)
        reports = connection.execute(
            "SELECT COUNT(DISTINCT d.report_id) FROM report_drug d WHERE d.drug_product_id IN "
            "(SELECT value FROM json_each(?)) AND d.role_id IN (SELECT value FROM json_each(?)) "
            "AND EXISTS (SELECT 1 FROM reactions x WHERE x.report_id = d.report_id)",
            (ids, suspect),
        ).fetchone()[0]
        entry: dict[str, Any] = {"name": name, "products": len(product_ids), "reports_as_suspect": reports}
        if search_by == "brand_name":
            entry["drug_product_ids"] = sorted(product_ids)[:20]
            entry["active_ingredients"] = [
                r[0]
                for r in connection.execute(
                    "SELECT DISTINCT LOWER(active_ingredient_name) FROM drug_product_ingredients "
                    "WHERE drug_product_id IN (SELECT value FROM json_each(?)) ORDER BY 1 LIMIT 20",
                    (ids,),
                )
            ]
        results.append(entry)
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
            "Canada's online search uses. For an ingredient, the matching products are those that list it and those "
            "whose brand name is the ingredient name. It is a report count, not incidence or risk.",
        ],
        "source": source(db),
    }
