"""Reaction terms: finding them, and turning exact names into a filter on reports."""

from __future__ import annotations

import difflib
import json
import sqlite3
from dataclasses import dataclass
from typing import Any, Literal

from mcp.server.mcpserver.exceptions import ToolError

from canada_vigilance_mcp.mcp import mcp
from canada_vigilance_mcp.tools._common import database, like_pattern, source

TermLevel = Literal["any", "preferred_term", "system_organ_class"]
TermMatch = Literal["contains", "begins_with"]

# MedDRA, the dictionary of the reaction terms, uses British spelling. Each pair turns an American spelling into the
# British one; a rewritten term is offered only when it exists in the data, so a pair that does not apply does no harm.
BRITISH_SPELLING = (
    ("emia", "aemia"),
    ("emic", "aemic"),
    ("hem", "haem"),
    ("rrhea", "rrhoea"),
    ("pnea", "pnoea"),
    ("edema", "oedema"),
    ("esophag", "oesophag"),
    ("estr", "oestr"),
    ("fet", "foet"),
    ("celiac", "coeliac"),
    ("esthe", "aesthe"),
    ("fec", "faec"),
    ("cec", "caec"),
    ("gyneco", "gynaeco"),
    ("pediatric", "paediatric"),
    ("orthoped", "orthopaed"),
    ("tumor", "tumour"),
    ("color", "colour"),
    ("labor", "labour"),
    ("behavior", "behaviour"),
    ("odor", "odour"),
    ("fiber", "fibre"),
    ("ization", "isation"),
    ("ize", "ise"),
    ("izing", "ising"),
)


def british_spellings(text: str) -> list[str]:
    """Return ``text`` in lower case with each American spelling pattern, and then all of them, made British."""
    lower = text.lower()
    variants: list[str] = []
    everything = lower
    for american, british in BRITISH_SPELLING:
        if american in lower and british not in lower:
            variants.append(lower.replace(american, british))
            everything = everything.replace(american, british)
    variants.append(everything)
    return [v for v in dict.fromkeys(variants) if v != lower]


def close_terms(connection: sqlite3.Connection, term: str, limit: int = 8) -> list[str]:
    """Offer existing reaction terms for a name that is not one: other spellings, near misses, and terms containing it."""
    known = {r[0].lower(): r[0] for r in connection.execute("SELECT term FROM reaction_terms")}
    lower = term.lower()
    found = [known[v] for v in british_spellings(term) if v in known]
    found += [known[m] for m in difflib.get_close_matches(lower, list(known), n=5, cutoff=0.8)]
    for candidate in [lower, *british_spellings(term)]:
        found += sorted(name for key, name in known.items() if candidate in key)[:5]
    return list(dict.fromkeys(found))[:limit]


@dataclass
class ReactionTerms:
    """Exact reaction terms resolved to the ids of preferred terms and system organ classes."""

    names: list[str]
    pt_ids: list[int]
    soc_ids: list[int]

    def condition(self) -> tuple[str, list[Any]]:
        """Return a condition on the ``reactions`` table that holds for rows with one of the terms."""
        parts: list[str] = []
        params: list[Any] = []
        for column, ids in (("pt_id", self.pt_ids), ("soc_id", self.soc_ids)):
            if ids:
                parts.append(f"{column} IN (SELECT value FROM json_each(?))")
                params.append(json.dumps(ids))
        return " OR ".join(parts), params

    def reports_sql(self) -> tuple[str, list[Any]]:
        """Return SQL for the ids of the reports that list one of the terms."""
        condition, params = self.condition()
        return f"SELECT report_id FROM reactions WHERE {condition}", params


def resolve_reaction_terms(connection: sqlite3.Connection, reaction_terms: list[str]) -> ReactionTerms:
    """Resolve exact names of preferred terms and system organ classes, or explain which name is unknown."""
    terms = [t.strip() for t in reaction_terms if t.strip()]
    if not terms:
        raise ToolError(
            "Give at least one reaction term, for example ['Nausea']. Use search_reaction_terms to find the exact terms."
        )
    resolved = ReactionTerms([], [], [])
    for term in terms:
        rows = connection.execute(
            "SELECT level, label_id, term FROM reaction_terms WHERE term = ? COLLATE NOCASE", (term,)
        ).fetchall()
        if not rows:
            close = close_terms(connection, term)
            raise ToolError(
                f"{term!r} is not a reaction term in the Canada Vigilance data. Reaction terms are MedDRA preferred "
                "terms and system organ classes, in British spelling (Diarrhoea, Anaemia, Haemorrhage)."
                + (f" Close matches: {close}." if close else "")
                + " Use search_reaction_terms to find the exact term."
            )
        for level, label_id, name in rows:
            (resolved.pt_ids if level == "preferred_term" else resolved.soc_ids).append(label_id)
            if name not in resolved.names:
                resolved.names.append(name)
    return resolved


@mcp.tool()
def search_reaction_terms(
    query: str = "",
    level: TermLevel = "any",
    match: TermMatch = "contains",
    limit: int = 25,
) -> dict[str, Any]:
    """Find reaction terms in the Canada Vigilance data, with the number of reports that list each.

    The reaction terms are MedDRA preferred terms (for example "Myocardial infarction"), each within one system
    organ class (for example "Cardiac disorders"). MedDRA uses British spelling, so the data hold "Diarrhoea",
    "Anaemia" and "Haemorrhage"; a query in American spelling also finds them. Everyday words such as "heart
    attack" are not in the data, so search for the medical word. Use the exact terms this tool returns as
    `reaction_terms` in `summarize_reports` and `products_for_reaction`.

    Parameters
    ----------
    query : str
        At least three letters, for example "diarrh" or "infarct". An empty query is accepted with
        level='system_organ_class' and lists every system organ class.
    level : str
        'any' (default), 'preferred_term' or 'system_organ_class'.
    match : str
        'contains' (default) or 'begins_with'.
    limit : int
        Number of terms to return, 1 to 200.

    Returns
    -------
    dict
        Matching terms ordered by the number of reports that list them, with their level and, for a preferred
        term, its system organ class, the number of matches, notes and the source block.
    """
    text = query.strip()
    if level not in ("any", "preferred_term", "system_organ_class"):
        raise ToolError("level must be 'any', 'preferred_term' or 'system_organ_class'.")
    if match not in ("contains", "begins_with"):
        raise ToolError("match must be 'contains' or 'begins_with'.")
    if not 1 <= limit <= 200:
        raise ToolError("limit must be between 1 and 200.")
    if len(text) < 3 and not (text == "" and level == "system_organ_class"):
        raise ToolError(
            "Give at least three letters. An empty query with level='system_organ_class' lists all system organ classes."
        )
    db = database()
    connection = db.connection()
    spellings = [text, *british_spellings(text)] if text else [""]
    level_sql = "" if level == "any" else " AND t.level = ?"
    found: dict[tuple[str, str], dict[str, Any]] = {}
    for spelling in spellings:
        rows = connection.execute(
            "SELECT t.term, t.level, t.reports, s.value FROM reaction_terms t LEFT JOIN labels s ON s.label_id = t.soc_id "
            f"WHERE t.term LIKE ? ESCAPE '\\'{level_sql}",
            [like_pattern(spelling, begins_with=match == "begins_with"), *([level] if level_sql else [])],
        )
        for term, term_level, reports, soc in rows:
            entry: dict[str, Any] = {"term": term, "level": term_level, "reports": reports}
            if soc:
                entry["system_organ_class"] = soc
            found[(term_level, term)] = entry
    results = sorted(found.values(), key=lambda e: (-e["reports"], e["term"], e["level"]))
    notes = [
        "reports is the number of reports that list the term and have an initial received date, whatever product "
        "they name and with no other filter. It is what products_for_reaction gives as reports_listing_reaction "
        "for the term. It is a number of reports and says nothing about incidence or risk.",
        "A system organ class counts every report that lists at least one of its preferred terms.",
    ]
    if text and len(spellings) > 1:
        notes.append(f"The search also tried the British spelling of the query: {spellings[1:]}.")
    return {
        "query": text,
        "level": level,
        "match": match,
        "matches": len(results),
        "results": results[:limit],
        "notes": notes,
        "source": source(db),
    }
