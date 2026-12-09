"""Shared pieces of the tools: product selection, report filters, label lookups and the source block."""

from __future__ import annotations

import calendar
import json
import re
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from mcp.server.mcpserver.exceptions import ToolError

from canada_vigilance_mcp._database import Database, freshness, get_manager
from canada_vigilance_mcp._source import source_block

Role = Literal["suspect", "suspect_or_interacting", "concomitant", "any"]
DateBasis = Literal["initial", "latest"]
Seriousness = Literal["serious", "not_serious"]
Sex = Literal["female", "male"]
Missing = Literal["initial_date", "age"]
SearchBy = Literal["brand_name", "ingredient"]
Match = Literal["contains", "begins_with"]
ReactionLevel = Literal["preferred_term", "system_organ_class"]

ROLE_LABELS: dict[str, tuple[str, ...]] = {
    "suspect": ("Suspect",),
    "suspect_or_interacting": ("Suspect", "Interacting"),
    "concomitant": ("Concomitant",),
}
ROLE_NOTE = {
    "suspect": "Products counted where the report names them as suspect, as Health Canada's online search does.",
    "suspect_or_interacting": "Products counted where the report names them as suspect or interacting.",
    "concomitant": "Products counted where the report names them as concomitant, which means taken at the same time "
    "without being suspected by the reporter.",
    "any": "Products counted in any role, including concomitant products and drugs used to treat the reaction.",
}
SERIOUSNESS_LABELS = {"serious": "Serious", "not_serious": "Not Serious"}
SEX_LABELS = {"female": "Female", "male": "Male"}
# Health Canada's age groups, from the glossary of the online database (checked 2026-12-08).
AGE_GROUP_DEFINITIONS = {
    "neonate": "more than 0 and up to 25 days",
    "infant": "more than 25 days and less than 1 year",
    "child": "1 year to less than 13 years",
    "adolescent": "13 to less than 18 years",
    "adult": "18 to 65 years inclusive",
    "elderly": "more than 65 years",
}
_DATE = re.compile(r"^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?$")


def like_pattern(text: str, *, begins_with: bool = False) -> str:
    """Return a LIKE pattern that finds ``text`` literally, anywhere or at the start (the escape sign is a backslash)."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"{escaped}%" if begins_with else f"%{escaped}%"


def database() -> Database:
    """Return the database, or raise a ``ToolError`` that explains the build in progress."""
    return get_manager().database()


def source(db: Database) -> dict[str, Any]:
    """Return the ``source`` block for answers from ``db``."""
    return source_block(db.meta(), freshness())


def label_ids(connection: sqlite3.Connection, values: Iterable[str]) -> list[int]:
    """Return the ids of exact label values that exist in the database."""
    wanted = list(values)
    if not wanted:
        return []
    rows = connection.execute(
        "SELECT label_id FROM labels WHERE value IN (SELECT value FROM json_each(?))", (json.dumps(wanted),)
    )
    return [r[0] for r in rows]


def label_map(connection: sqlite3.Connection, ids: Iterable[int | None]) -> dict[int, str]:
    """Return the text of label ids."""
    wanted = sorted({i for i in ids if i is not None})
    if not wanted:
        return {}
    rows = connection.execute(
        "SELECT label_id, value FROM labels WHERE label_id IN (SELECT value FROM json_each(?))", (json.dumps(wanted),)
    )
    return dict(rows)


def age_group(age_years: float | None, age: float | None = None, unit: str | None = None) -> str:
    """Place a patient in Health Canada's age groups; ages under a month use the reported unit when it is finer."""
    fine = {"Hours": 1 / 24, "Days": 1.0, "Weeks": 7.0}
    if unit in fine and age is not None and age > 0:
        days = age * fine[unit]
    elif age_years is not None and age_years > 0:
        days = age_years * 365.25
    else:
        return "unknown"
    if days <= 25:
        return "neonate"
    if age_years is None:
        return "infant" if days < 365 else "unknown"
    if age_years < 1:
        return "infant"
    if age_years < 13:
        return "child"
    if age_years < 18:
        return "adolescent"
    if age_years <= 65:
        return "adult"
    return "elderly"


def normalise_date(text: str | None, *, end: bool) -> str | None:
    """Accept YYYY, YYYY-MM or YYYY-MM-DD and return a full ISO date (the first or last day when partial)."""
    if text is None or text == "":
        return None
    match = _DATE.match(text.strip())
    try:
        if not match:
            raise ValueError("unexpected form")
        year, month, day = (int(part) if part else None for part in match.groups())
        if month is None:
            month = 12 if end else 1
        if day is None:
            day = calendar.monthrange(year, month)[1] if end else 1
        return date(year, month, day).isoformat()
    except ValueError:
        raise ToolError(
            f"{text!r} is not a date this tool can read. Give a year (2019), a year and month (2019-06) or a full "
            "calendar date (2019-06-30)."
        ) from None


INGREDIENT_NOTE = (
    "An active ingredient selects reports by product name, as Health Canada's online search does: a report counts "
    "when the name of a product it reports in the chosen role, written in capitals, is the name of a product record "
    "that lists the ingredient. Product records with the same name can list different ingredients and a "
    "combination product lists several, so product_names shows the names that contributed and how many of the "
    "counted reports name each."
)
BRAND_NOTE = (
    "A brand name selects the products with exactly that name. brand_names_containing lists the other brand names "
    "that contain a requested name, each with the number of reports that name it as suspect with no filter (the "
    "number search_products shows), up to 20 names in order of that number. "
    "reports_as_suspect_all_names_together counts the requested name and all the other names together. To count "
    "several names together, give them all in brand_names."
)


@dataclass
class Selection:
    """The products an answer is about.

    Brand names select product records, and reports are matched on the record's id. Active ingredients select
    product names, and reports are matched on the product name in capitals (see :func:`select_products`).
    """

    product_ids: list[int]
    product_names: list[str]
    brand_names: list[str]
    ingredients: list[str]
    role: str
    products: list[dict[str, Any]]
    multi_ingredient_products: int

    def describe(self, connection: sqlite3.Connection, reports_sql: str, params: list[Any]) -> dict[str, Any]:
        """Describe the selection for the response; ``reports_sql`` selects the ids of the counted reports."""
        data: dict[str, Any] = {
            "brand_names": self.brand_names,
            "ingredients": self.ingredients,
            "role": self.role,
            "role_note": ROLE_NOTE[self.role],
        }
        if self.brand_names:
            shown = self.products[:50]
            data["products_matched"] = len(self.product_ids)
            data["products"] = shown
            if len(self.products) > len(shown):
                data["products_note"] = f"{len(self.products) - len(shown)} more products matched and are counted."
            containing = [c for c in (self._containing(connection, name) for name in self.brand_names) if c]
            if containing:
                data["brand_names_containing"] = containing
                data["brand_names_note"] = BRAND_NOTE
        if self.ingredients:
            role_sql, role_params = role_filter(connection, self.role)
            rows = connection.execute(
                "SELECT d.drugname_upper AS name, COUNT(DISTINCT d.report_id) AS n FROM report_drug d "
                f"WHERE d.report_id IN ({reports_sql}) AND d.drugname_upper IN (SELECT value FROM json_each(?))"
                f"{role_sql} GROUP BY name ORDER BY n DESC, name",
                [*params, json.dumps(self.product_names), *role_params],
            ).fetchall()
            data["product_names_matched"] = len(self.product_names)
            data["product_names"] = [{"name": r[0], "reports": r[1]} for r in rows[:50]]
            data["product_names_note"] = INGREDIENT_NOTE + (
                f" {len(rows) - 50} more names with reports are counted and not shown." if len(rows) > 50 else ""
            )
        return data

    def _containing(self, connection: sqlite3.Connection, name: str) -> dict[str, Any] | None:
        """List the other brand names that contain ``name``, with the reports that name each as suspect."""
        if len(name) < 3:
            return None
        others = connection.execute(
            "SELECT drug_product_id FROM drug_products WHERE drugname LIKE ? ESCAPE '\\' AND drugname != ? COLLATE NOCASE",
            (like_pattern(name), name),
        ).fetchall()
        if not others:
            return None
        other_ids = [r[0] for r in others]
        same_ids = [
            r[0]
            for r in connection.execute(
                "SELECT drug_product_id FROM drug_products WHERE drugname = ? COLLATE NOCASE", (name,)
            )
        ]
        together = Selection(sorted(same_ids + other_ids), [], [], [], "suspect", [], 0)
        sql, params = selected_reports_sql(connection, together, Filters())
        role_sql, role_params = role_filter(connection, "suspect")
        counts = dict(
            connection.execute(
                "SELECT UPPER(p.drugname) AS name, COUNT(DISTINCT d.report_id) FROM report_drug d "
                "JOIN drug_products p ON p.drug_product_id = d.drug_product_id "
                f"WHERE d.report_id IN ({sql}) AND d.drug_product_id IN (SELECT value FROM json_each(?)){role_sql} "
                "GROUP BY name",
                [*params, json.dumps(other_ids), *role_params],
            )
        )
        names = {
            r[0]
            for r in connection.execute(
                "SELECT UPPER(drugname) FROM drug_products WHERE drug_product_id IN (SELECT value FROM json_each(?))",
                (json.dumps(other_ids),),
            )
        }
        ranked = sorted(names, key=lambda n: (-counts.get(n, 0), n))
        return {
            "requested": name,
            "other_names": len(ranked),
            "reports_as_suspect_all_names_together": connection.execute(
                f"SELECT COUNT(*) FROM ({sql})", params
            ).fetchone()[0],
            "names": [{"name": n, "reports_as_suspect": counts.get(n, 0)} for n in ranked[:20]],
        }


def role_filter(connection: sqlite3.Connection, role: str, alias: str = "d") -> tuple[str, list[Any]]:
    """Return a WHERE fragment (starting with AND, or empty) that keeps report rows in ``role``, and its parameters."""
    if role == "any":
        return "", []
    return (
        f" AND {alias}.role_id IN (SELECT value FROM json_each(?))",
        [json.dumps(label_ids(connection, ROLE_LABELS[role]))],
    )


def _suggest(connection: sqlite3.Connection, column: str, table: str, name: str) -> list[str]:
    """Offer names that share the longest possible leading part of the longest word in ``name``."""
    words = [w for w in re.split(r"\W+", name) if len(w) >= 3]
    if not words:
        return []
    word = max(words, key=len)
    for size in range(len(word), 2, -1):
        rows = connection.execute(
            f"SELECT DISTINCT {column} FROM {table} WHERE {column} LIKE ? LIMIT 8", (f"%{word[:size]}%",)
        ).fetchall()
        if rows:
            return [r[0] for r in rows]
    return []


def product_names_for_ingredient(connection: sqlite3.Connection, ingredient: str) -> list[str] | None:
    """Return the product names through which Health Canada's search counts reports for an active ingredient.

    Health Canada's online search counts a report for an ingredient when a product name on the report, written in
    capitals, equals the product name of a row of the ingredient list that carries the ingredient. The match is on
    the text of the name: every report that names a product called CEFOTAXIME counts for cefodizime, because one
    product record with that name lists cefodizime. This rule reproduced all 20 ingredient counts read from the
    search on 2026-12-08 and 2026-12-09, and matching on the product id or on the brand name being the ingredient
    name did not (docs/validation.md).

    A product name that the ingredient list writes with lower-case letters can never equal a name in capitals, so
    only names in capitals are returned. Capitals are those of Python's ``str.upper``, which the loader also
    applies to the product names of the reports (``drugname_upper``): it covers letters outside A to Z, as Health
    Canada's search does. ``None`` means that no product lists the ingredient at all.
    """
    rows = connection.execute(
        "SELECT DISTINCT drugname FROM drug_product_ingredients WHERE active_ingredient_name = ? COLLATE NOCASE",
        (ingredient,),
    ).fetchall()
    if not rows:
        return None
    return [name for (name,) in rows if name and name == name.upper()]


def select_products(
    connection: sqlite3.Connection,
    brand_names: list[str] | None,
    ingredients: list[str] | None,
    role: str,
) -> Selection:
    """Resolve exact brand names to product records and active ingredient names to product names."""
    brand_names = [b.strip() for b in brand_names or [] if b.strip()]
    ingredients = [i.strip() for i in ingredients or [] if i.strip()]
    if not brand_names and not ingredients:
        raise ToolError(
            "Give at least one brand name or active ingredient; use search_products to find the exact names."
        )
    if role not in ROLE_NOTE:
        raise ToolError(f"role must be one of {sorted(ROLE_NOTE)}.")
    ids: dict[int, str] = {}
    for name in brand_names:
        rows = connection.execute(
            "SELECT drug_product_id, drugname FROM drug_products WHERE drugname = ? COLLATE NOCASE", (name,)
        ).fetchall()
        if not rows:
            hint = _suggest(connection, "drugname", "drug_products", name)
            raise ToolError(
                f"No product is named {name!r} in the Canada Vigilance data."
                + (f" Similar names: {hint}." if hint else "")
                + " Use search_products to find the exact brand name."
            )
        ids.update({r[0]: r[1] for r in rows})
    names: set[str] = set()
    for name in ingredients:
        found = product_names_for_ingredient(connection, name)
        if found is None:
            hint = _suggest(connection, "active_ingredient_name", "drug_product_ingredients", name)
            raise ToolError(
                f"No product lists the active ingredient {name!r}."
                + (f" Similar ingredients: {hint}." if hint else "")
                + " Use search_products with search_by='ingredient' to find the exact name."
            )
        names.update(found)
    counts = dict(
        connection.execute(
            "SELECT drug_product_id, COUNT(DISTINCT active_ingredient_name) FROM drug_product_ingredients "
            "WHERE drug_product_id IN (SELECT value FROM json_each(?)) GROUP BY drug_product_id",
            (json.dumps(list(ids)),),
        )
    )
    products = [
        {"drug_product_id": pid, "brand_name": name, "ingredient_names_listed": counts.get(pid, 0)}
        for pid, name in sorted(ids.items(), key=lambda kv: (kv[1], kv[0]))
    ]
    return Selection(
        product_ids=sorted(ids),
        product_names=sorted(names),
        brand_names=brand_names,
        ingredients=ingredients,
        role=role,
        products=products,
        multi_ingredient_products=sum(1 for c in counts.values() if c > 1),
    )


@dataclass
class Filters:
    """Report-level filters shared by the counting tools."""

    date_from: str | None = None
    date_to: str | None = None
    date_basis: str = "initial"
    seriousness: str | None = None
    sex: str | None = None
    age_from: float | None = None
    age_to: float | None = None

    @classmethod
    def build(
        cls,
        date_from: str | None,
        date_to: str | None,
        date_basis: str,
        seriousness: str | None,
        sex: str | None,
        age_from: float | None,
        age_to: float | None,
    ) -> Filters:
        """Validate and normalise the filter arguments."""
        if date_basis not in ("initial", "latest"):
            raise ToolError("date_basis must be 'initial' or 'latest'.")
        if seriousness is not None and seriousness not in SERIOUSNESS_LABELS:
            raise ToolError("seriousness must be 'serious' or 'not_serious'.")
        if sex is not None and sex not in SEX_LABELS:
            raise ToolError("sex must be 'female' or 'male'.")
        start, stop = normalise_date(date_from, end=False), normalise_date(date_to, end=True)
        if start and stop and start > stop:
            raise ToolError(f"date_from ({start}) is after date_to ({stop}).")
        if age_from is not None and age_to is not None and age_from > age_to:
            raise ToolError("age_from is greater than age_to.")
        return cls(start, stop, date_basis, seriousness, sex, age_from, age_to)

    @property
    def date_column(self) -> str:
        """The report column used for dates and years."""
        return "date_initial_received" if self.date_basis == "initial" else "date_received"

    def sql(
        self, connection: sqlite3.Connection, alias: str = "r", *, missing: Missing | None = None
    ) -> tuple[str, list[Any]]:
        """Return a WHERE fragment (starting with AND, or empty) and its parameters.

        On the initial-date basis a report needs an initial received date, with or without a date range: Health
        Canada's search by initial received date shows 180 reports for ZYLOPRIM and 181 by latest received date,
        and the one report between them has no initial received date (docs/validation.md).

        The age filter keeps reports whose age in years lies in the range, so a report without an age never
        passes it. Health Canada's search does the same for a range with both ends (18 to 65 gives 406 reports
        for GRAVOL on both sides) and adds the reports without an age when its upper limit is left at "All" (149
        for GRAVOL from 66, which is 69 with an age of 66 or more plus 80 without an age).

        ``missing`` gives the complement used for the notes: 'initial_date' selects the reports that pass every
        other filter and have no initial received date, and 'age' those that have no age.
        """
        parts: list[str] = []
        params: list[Any] = []
        if missing == "initial_date":
            parts.append(f"{alias}.date_initial_received IS NULL")
        else:
            if self.date_basis == "initial":
                parts.append(f"{alias}.date_initial_received IS NOT NULL")
            if self.date_from:
                parts.append(f"{alias}.{self.date_column} >= ?")
                params.append(self.date_from)
            if self.date_to:
                parts.append(f"{alias}.{self.date_column} <= ?")
                params.append(self.date_to)
        if self.seriousness:
            parts.append(f"{alias}.seriousness_id IN (SELECT value FROM json_each(?))")
            params.append(json.dumps(label_ids(connection, [SERIOUSNESS_LABELS[self.seriousness]])))
        if self.sex:
            parts.append(f"{alias}.gender_id IN (SELECT value FROM json_each(?))")
            params.append(json.dumps(label_ids(connection, [SEX_LABELS[self.sex]])))
        if missing == "age":
            parts.append(f"{alias}.age_years IS NULL")
        else:
            if self.age_from is not None:
                parts.append(f"{alias}.age_years >= ?")
                params.append(self.age_from)
            if self.age_to is not None:
                parts.append(f"{alias}.age_years <= ?")
                params.append(self.age_to)
        return ("".join(f" AND {p}" for p in parts), params)

    def describe(self) -> dict[str, Any]:
        """Describe the filters for the response."""
        data = {
            "date_basis": "initial received date" if self.date_basis == "initial" else "latest received date",
            "date_from": self.date_from,
            "date_to": self.date_to,
            "seriousness": self.seriousness,
            "sex": self.sex,
            "age_from": self.age_from,
            "age_to": self.age_to,
        }
        return {k: v for k, v in data.items() if v is not None}


def left_out_notes(filters: Filters, count: Callable[[Missing], int]) -> list[str]:
    """Say how many reports the filters leave out because a value is missing.

    ``count`` returns the number of reports that pass every other filter and lack the named value.
    """
    notes: list[str] = []
    if filters.date_basis == "initial":
        undated = count("initial_date")
        if undated:
            notes.append(
                f"{undated} {'report matches' if undated == 1 else 'reports match'} and "
                f"{'has' if undated == 1 else 'have'} no initial received date. Health Canada's search by initial "
                "received date leaves such reports out, and so does this count. date_basis='latest' counts them."
            )
    if filters.age_from is not None or filters.age_to is not None:
        no_age = count("age")
        notes.append(
            f"The age filter leaves out {no_age} {'report that passes' if no_age == 1 else 'reports that pass'} the "
            f"other filters and {'has' if no_age == 1 else 'have'} no age. Health Canada's search does the same for "
            "an age range with both ends, and it adds the reports without an age when the upper limit is left at "
            "All, so for a range with no upper limit its count is higher by this number."
        )
    return notes


def selected_reports_sql(
    connection: sqlite3.Connection, selection: Selection, filters: Filters, *, missing: Missing | None = None
) -> tuple[str, list[Any]]:
    """Return SQL for the ids of reports that name the selected products in the chosen role and pass the filters.

    Product records chosen by brand name are matched on the product id of the report row, and product names chosen
    by active ingredient on the product name of the report row in capitals. Only reports with at least one reaction term count, as in Health Canada's online search: report 000099507 names
    PARNATE (tranylcypromine) as suspect but has no reaction term in the 2026-08-31 extract, and the search leaves it
    out of the 197 tranylcypromine reports it shows (docs/validation.md). With ``missing`` the SQL selects the
    reports that pass every other filter and lack that value (see :meth:`Filters.sql`).
    """
    role_sql, role_params = role_filter(connection, selection.role)
    parts: list[str] = []
    params: list[Any] = []
    if selection.product_ids:
        parts.append(
            "SELECT d.report_id FROM report_drug d WHERE d.drug_product_id IN (SELECT value FROM json_each(?))"
            + role_sql
        )
        params += [json.dumps(selection.product_ids), *role_params]
    if selection.product_names or not parts:
        parts.append(
            "SELECT d.report_id FROM report_drug d WHERE d.drugname_upper IN (SELECT value FROM json_each(?))"
            + role_sql
        )
        params += [json.dumps(selection.product_names), *role_params]
    where, filter_params = filters.sql(connection, missing=missing)
    sql = (
        f"SELECT r.report_id FROM reports r WHERE r.report_id IN ({' UNION '.join(parts)}) "
        f"AND EXISTS (SELECT 1 FROM reactions x WHERE x.report_id = r.report_id){where}"
    )
    return sql, params + filter_params


def unfiltered_count(
    connection: sqlite3.Connection, *, product_ids: Iterable[int] = (), product_names: Iterable[str] = ()
) -> int:
    """Count the reports that name these products as suspect, the number `summarize_reports` gives with no filter."""
    selection = Selection(sorted(product_ids), sorted(product_names), [], [], "suspect", [], 0)
    sql, params = selected_reports_sql(connection, selection, Filters())
    return connection.execute(f"SELECT COUNT(*) FROM ({sql})", params).fetchone()[0]


def duplicate_summary(connection: sqlite3.Connection, report_ids: list[int]) -> dict[str, Any]:
    """Count reports flagged as duplicates and the count left when each linked group of duplicates counts once."""
    duplicate = label_ids(connection, ["Duplicate"])
    if not report_ids or not duplicate:
        return {"reports_flagged_as_duplicates": 0, "reports_with_duplicate_groups_collapsed": len(report_ids)}
    rows = connection.execute(
        "SELECT l.report_id, o.report_id FROM report_links l LEFT JOIN reports o ON o.report_no = l.report_link_no "
        "WHERE l.record_type_id = ? AND l.report_id IN (SELECT value FROM json_each(?))",
        (duplicate[0], json.dumps(report_ids)),
    ).fetchall()
    selected = set(report_ids)
    parent = {r: r for r in selected}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in rows:
        if b is not None and b in selected:
            parent[find(a)] = find(b)
    return {
        "reports_flagged_as_duplicates": len({a for a, _ in rows}),
        "reports_with_duplicate_groups_collapsed": len({find(r) for r in selected}),
        "duplicates_note": (
            "Health Canada counts duplicate reports (the same patient and event reported by more than one source) "
            "separately and flags them; the first count above does the same, so it matches Health Canada's online "
            "search. The collapsed count treats each group of reports linked as duplicates within this selection as "
            "one report. Health Canada notes that not all duplicates can be detected."
        ),
    }


def flag(value: str | None) -> bool | None:
    """Read a serious-criterion flag: '1' is yes, '2' is no, anything else is not reported."""
    return {"1": True, "2": False}.get(value or "")
