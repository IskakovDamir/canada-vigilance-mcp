"""Load the Canada Vigilance extract into a local SQLite database.

Only the English text columns are loaded (the extract repeats every label in French); the lookup tables are kept
in both languages. Dates become ISO strings through the explicit century rule in :mod:`._extract`. The database is
written to a ``.partial`` file and moved into place only when it is complete, so a failed build never replaces a
working database.
"""

from __future__ import annotations

import itertools
import json
import sqlite3
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

from canada_vigilance_mcp._extract import COLUMNS, Extract, parse_date, to_int

# Version 2 (package 0.1.4) adds the product name in capitals with its index, the index on the system organ class,
# the reaction term table and the ingredient group tables. A database with another version is rebuilt.
SCHEMA_VERSION = 2
FIRST_DATE = "1965-01-01"

Progress = Callable[[str, int], None]

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE labels (label_id INTEGER PRIMARY KEY, value TEXT NOT NULL UNIQUE);
CREATE TABLE reports (
    report_id INTEGER PRIMARY KEY,
    report_no TEXT,
    version_no INTEGER,
    date_received TEXT,
    date_initial_received TEXT,
    mah_no TEXT,
    report_type_id INTEGER,
    gender_id INTEGER,
    age REAL,
    age_years REAL,
    age_unit_id INTEGER,
    outcome_id INTEGER,
    weight REAL,
    weight_unit_id INTEGER,
    height REAL,
    height_unit_id INTEGER,
    seriousness_id INTEGER,
    death TEXT,
    disability TEXT,
    congenital_anomaly TEXT,
    life_threatening TEXT,
    hospitalization TEXT,
    other_medically_important TEXT,
    reporter_type_id INTEGER,
    source_id INTEGER,
    e2b_safety_report_id TEXT,
    authority_number TEXT,
    company_number TEXT
);
CREATE TABLE report_drug (
    report_drug_id INTEGER,
    report_id INTEGER,
    drug_product_id INTEGER,
    drugname TEXT,
    role_id INTEGER,
    route_id INTEGER,
    dose REAL,
    dose_unit_id INTEGER,
    frequency REAL,
    frequency_time REAL,
    frequency_time_text_id INTEGER,
    frequency_unit_id INTEGER,
    therapy_duration REAL,
    therapy_duration_unit_id INTEGER,
    dosage_form_id INTEGER,
    drugname_upper TEXT
);
CREATE TABLE reactions (
    reaction_id INTEGER,
    report_id INTEGER,
    duration REAL,
    duration_unit_id INTEGER,
    pt_id INTEGER,
    soc_id INTEGER,
    meddra_version_id INTEGER
);
CREATE TABLE drug_products (drug_product_id INTEGER, drugname TEXT);
CREATE TABLE drug_product_ingredients (
    drug_product_ingredient_id INTEGER,
    drug_product_id INTEGER,
    drugname TEXT,
    active_ingredient_id INTEGER,
    active_ingredient_name TEXT
);
CREATE TABLE report_drug_indication (
    report_drug_id INTEGER,
    report_id INTEGER,
    drug_product_id INTEGER,
    drugname TEXT,
    indication_id INTEGER
);
CREATE TABLE report_links (report_link_id INTEGER, report_id INTEGER, record_type_id INTEGER, report_link_no TEXT);
CREATE TABLE literature_reference (report_id INTEGER, report_no TEXT, version_no INTEGER, seq INTEGER, reference TEXT);
CREATE TABLE lookups (lookup TEXT, id INTEGER, code TEXT, english TEXT, french TEXT);
CREATE TABLE reaction_terms (level TEXT, label_id INTEGER, term TEXT, soc_id INTEGER, reports INTEGER);
CREATE TABLE ingredient_groups (group_id INTEGER, position INTEGER, ingredient TEXT);
CREATE TABLE ingredient_group_products (group_id INTEGER, drugname TEXT);
"""


def _view(name: str, table: str, alias: str, columns: list[str]) -> str:
    """Build a view that shows label ids as their text."""
    select, joins = [], []
    for number, column in enumerate(columns):
        if column.endswith("_id") and column[:-3] in LABEL_NAMES:
            label = f"l{number}"
            select.append(f"{label}.value AS {column[:-3]}")
            joins.append(f"LEFT JOIN labels {label} ON {label}.label_id = {alias}.{column}")
        else:
            select.append(f"{alias}.{column}")
    return f"CREATE VIEW {name} AS SELECT {', '.join(select)} FROM {table} {alias} {' '.join(joins)}"


INDEXES = (
    "CREATE INDEX idx_report_drug_product ON report_drug (drug_product_id, role_id, report_id)",
    # Health Canada's ingredient search matches the product name of a report row, in capitals, against the product
    # names of the ingredient list (docs/validation.md), so the name in capitals needs its own index.
    "CREATE INDEX idx_report_drug_name ON report_drug (drugname_upper, role_id, report_id)",
    "CREATE INDEX idx_report_drug_report ON report_drug (report_id)",
    "CREATE INDEX idx_reactions_report ON reactions (report_id)",
    "CREATE INDEX idx_reactions_pt ON reactions (pt_id, report_id)",
    "CREATE INDEX idx_reactions_soc ON reactions (soc_id, report_id)",
    "CREATE INDEX idx_products_name ON drug_products (drugname COLLATE NOCASE)",
    "CREATE INDEX idx_products_id ON drug_products (drug_product_id)",
    "CREATE INDEX idx_ingredients_product ON drug_product_ingredients (drug_product_id)",
    "CREATE INDEX idx_ingredients_name ON drug_product_ingredients (active_ingredient_name COLLATE NOCASE)",
    "CREATE INDEX idx_indication_report ON report_drug_indication (report_id)",
    "CREATE INDEX idx_links_report ON report_links (report_id)",
    "CREATE INDEX idx_literature_report ON literature_reference (report_id)",
    "CREATE INDEX idx_reports_no ON reports (report_no)",
    "CREATE INDEX idx_reaction_terms ON reaction_terms (term COLLATE NOCASE)",
    "CREATE INDEX idx_ingredient_groups ON ingredient_groups (group_id, position)",
    "CREATE INDEX idx_ingredient_groups_name ON ingredient_groups (ingredient COLLATE NOCASE)",
    "CREATE INDEX idx_group_products ON ingredient_group_products (drugname, group_id)",
)

# Loading order, the target table and the extract columns that fill it (in the target table's column order).
LOAD_PLAN: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "reports",
        "reports",
        (
            "REPORT_ID",
            "REPORT_NO",
            "VERSION_NO",
            "DATRECEIVED",
            "DATINTRECEIVED",
            "MAH_NO",
            "REPORT_TYPE_ENG",
            "GENDER_ENG",
            "AGE",
            "AGE_Y",
            "AGE_UNIT_ENG",
            "OUTCOME_ENG",
            "WEIGHT",
            "WEIGHT_UNIT_ENG",
            "HEIGHT",
            "HEIGHT_UNIT_ENG",
            "SERIOUSNESS_ENG",
            "DEATH",
            "DISABILITY",
            "CONGENITAL_ANOMALY",
            "LIFE_THREATENING",
            "HOSP_REQUIRED",
            "OTHER_MEDICALLY_IMP_COND",
            "REPORTER_TYPE_ENG",
            "SOURCE_ENG",
            "E2B_IMP_SAFETYREPORT_ID",
            "AUTHORITY_NUMB",
            "COMPANY_NUMB",
        ),
    ),
    (
        "report_drug",
        "report_drug",
        (
            "REPORT_DRUG_ID",
            "REPORT_ID",
            "DRUG_PRODUCT_ID",
            "DRUGNAME",
            "DRUGINVOLV_ENG",
            "ROUTEADMIN_ENG",
            "UNIT_DOSE_QTY",
            "DOSE_UNIT_ENG",
            "FREQUENCY",
            "FREQ_TIME",
            "FREQUENCY_TIME_ENG",
            "FREQ_TIME_UNIT_ENG",
            "THERAPY_DURATION",
            "THERAPY_DURATION_UNIT_ENG",
            "DOSAGEFORM_ENG",
            "DRUGNAME_UPPER",
        ),
    ),
    (
        "reactions",
        "reactions",
        (
            "REACTION_ID",
            "REPORT_ID",
            "DURATION",
            "DURATION_UNIT_ENG",
            "PT_NAME_ENG",
            "SOC_NAME_ENG",
            "MEDDRA_VERSION",
        ),
    ),
    ("drug_products", "drug_products", ("DRUG_PRODUCT_ID", "DRUGNAME")),
    (
        "drug_product_ingredients",
        "drug_product_ingredients",
        ("DRUG_PRODUCT_INGREDIENT_ID", "DRUG_PRODUCT_ID", "DRUGNAME", "ACTIVE_INGREDIENT_ID", "ACTIVE_INGREDIENT_NAME"),
    ),
    (
        "report_drug_indication",
        "report_drug_indication",
        ("REPORT_DRUG_ID", "REPORT_ID", "DRUG_PRODUCT_ID", "DRUGNAME", "INDICATION_NAME_ENG"),
    ),
    ("report_links", "report_links", ("REPORT_LINK_ID", "REPORT_ID", "RECORD_TYPE_ENG", "REPORT_LINK_NO")),
    (
        "literature_reference",
        "literature_reference",
        ("REPORT_ID", "REPORT_NO", "VERSION_NO", "SEQ_LITERATURE", "LITERATURE_REFERENCE"),
    ),
)
LOOKUPS = ("gender_lx", "outcome_lx", "report_type_lx", "seriousness_lx", "source_lx")

INTEGER_COLUMNS = {
    "REPORT_ID",
    "VERSION_NO",
    "REPORT_DRUG_ID",
    "DRUG_PRODUCT_ID",
    "REACTION_ID",
    "DRUG_PRODUCT_INGREDIENT_ID",
    "ACTIVE_INGREDIENT_ID",
    "REPORT_LINK_ID",
    "SEQ_LITERATURE",
}
DECIMAL_COLUMNS = {
    "AGE",
    "AGE_Y",
    "WEIGHT",
    "HEIGHT",
    "UNIT_DOSE_QTY",
    "FREQUENCY",
    "FREQ_TIME",
    "THERAPY_DURATION",
    "DURATION",
}
DATE_COLUMNS = {"DATRECEIVED", "DATINTRECEIVED"}
# Columns that the extract does not hold and the loader derives from another column. The product name in capitals
# is made with Python's ``str.upper``, which also capitalises letters outside A to Z (µ becomes Μ, é becomes É), as
# Health Canada's search does: it shows 815 reports for darbepoetin alfa and 10,170 for levonorgestrel, and SQLite's
# UPPER, which changes only a to z, gives 817 and 10,169 (docs/validation.md).
DERIVED_COLUMNS = {"DRUGNAME_UPPER": ("DRUGNAME", str.upper)}
# Repeated text columns stored as ids into the shared ``labels`` table; the value is the readable column name.
LABEL_COLUMNS = {
    "REPORT_TYPE_ENG": "report_type",
    "GENDER_ENG": "gender",
    "AGE_UNIT_ENG": "age_unit",
    "OUTCOME_ENG": "outcome",
    "WEIGHT_UNIT_ENG": "weight_unit",
    "HEIGHT_UNIT_ENG": "height_unit",
    "SERIOUSNESS_ENG": "seriousness",
    "REPORTER_TYPE_ENG": "reporter_type",
    "SOURCE_ENG": "source",
    "DRUGINVOLV_ENG": "role",
    "ROUTEADMIN_ENG": "route",
    "DOSE_UNIT_ENG": "dose_unit",
    "FREQUENCY_TIME_ENG": "frequency_time_text",
    "FREQ_TIME_UNIT_ENG": "frequency_unit",
    "THERAPY_DURATION_UNIT_ENG": "therapy_duration_unit",
    "DOSAGEFORM_ENG": "dosage_form",
    "DURATION_UNIT_ENG": "duration_unit",
    "PT_NAME_ENG": "pt",
    "SOC_NAME_ENG": "soc",
    "MEDDRA_VERSION": "meddra_version",
    "INDICATION_NAME_ENG": "indication",
    "RECORD_TYPE_ENG": "record_type",
}
LABEL_NAMES = set(LABEL_COLUMNS.values())
VIEWS = (
    ("v_reports", "reports"),
    ("v_report_drug", "report_drug"),
    ("v_reactions", "reactions"),
    ("v_report_drug_indication", "report_drug_indication"),
    ("v_report_links", "report_links"),
)


class LoadChecks:
    """Counts of anything unusual met while loading, stored in the database for later inspection."""

    def __init__(self, extract_date: str) -> None:
        self.extract_date = extract_date
        self.rows: Counter[str] = Counter()
        self.unparsed_numbers: Counter[str] = Counter()
        self.dates_out_of_range: Counter[str] = Counter()
        self.date_examples: list[str] = []
        self.records_with_line_breaks: Counter[str] = Counter()

    def as_dict(self) -> dict[str, Any]:
        """Return the checks as plain data."""
        return {
            "rows": dict(self.rows),
            "unparsed_numbers": dict(self.unparsed_numbers),
            "dates_out_of_range": dict(self.dates_out_of_range),
            "date_examples": self.date_examples[:10],
            "records_with_line_breaks": dict(self.records_with_line_breaks),
        }


def _converter(
    table: str, columns: tuple[str, ...], year: int, checks: LoadChecks, labels: dict[str, int]
) -> Callable[[list[str]], tuple]:
    source = COLUMNS[table]
    plan: list[tuple[int, str]] = [(source.index(DERIVED_COLUMNS.get(c, (c,))[0]), c) for c in columns]

    def number(text: str, column: str) -> float | None:
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            checks.unparsed_numbers[f"{table}.{column}"] += 1
            return None

    def convert(fields: list[str]) -> tuple:
        values: list[Any] = []
        for index, column in plan:
            text = fields[index]
            if column in DERIVED_COLUMNS:
                values.append(DERIVED_COLUMNS[column][1](text) or None)
            elif column in LABEL_COLUMNS:
                values.append((labels.get(text) or labels.setdefault(text, len(labels) + 1)) if text else None)
            elif column in INTEGER_COLUMNS:
                values.append(to_int(text))
            elif column in DECIMAL_COLUMNS:
                values.append(number(text, column))
            elif column in DATE_COLUMNS:
                iso = parse_date(text, year)
                if iso is not None and not FIRST_DATE <= iso <= checks.extract_date:
                    checks.dates_out_of_range[f"{table}.{column}"] += 1
                    if len(checks.date_examples) < 10:
                        checks.date_examples.append(f"{table} {fields[0]} {column}={text}->{iso}")
                values.append(iso)
            else:
                values.append(text or None)
        if any("\n" in f for f in fields):
            checks.records_with_line_breaks[table] += 1
        return tuple(values)

    return convert


def _batches(rows: Iterable[tuple], size: int = 50_000) -> Iterator[list[tuple]]:
    iterator = iter(rows)
    while batch := list(itertools.islice(iterator, size)):
        yield batch


def _derive_reaction_terms(connection: sqlite3.Connection) -> None:
    """Fill ``reaction_terms`` with every preferred term and system organ class and its number of reports.

    The number is the count of reports that list the term and have an initial received date, which is what the
    counting tools give for the term with no other filter. A preferred term also carries its system organ class.
    """
    for level, column, soc in (("preferred_term", "pt_id", "MIN(x.soc_id)"), ("system_organ_class", "soc_id", "NULL")):
        connection.execute(
            f"INSERT INTO reaction_terms SELECT ?, x.{column}, l.value, {soc}, COUNT(DISTINCT x.report_id) "
            f"FROM reactions x JOIN labels l ON l.label_id = x.{column} JOIN reports r ON r.report_id = x.report_id "
            f"WHERE r.date_initial_received IS NOT NULL GROUP BY x.{column}",
            (level,),
        )


def _derive_ingredient_groups(connection: sqlite3.Connection) -> None:
    """Group the active ingredient names that select the same set of product names.

    An ingredient selects reports through the product names of its rows in the ingredient list, and only a name
    written in capitals can equal a report's product name in capitals. Two ingredient names with the same set of
    such product names therefore always select the same reports: they are synonyms of one ingredient, or the
    ingredients of products that exist only as a combination. Within a group the names are ordered by Health
    Canada's ingredient id, lowest first.
    """
    names: dict[str, set[str]] = {}
    first_id: dict[str, int] = {}
    for ingredient, ingredient_id, drugname in connection.execute(
        "SELECT LOWER(active_ingredient_name), active_ingredient_id, drugname FROM drug_product_ingredients "
        "WHERE active_ingredient_name IS NOT NULL AND drugname IS NOT NULL"
    ):
        if drugname != drugname.upper():
            continue
        names.setdefault(ingredient, set()).add(drugname)
        first_id[ingredient] = min(first_id.get(ingredient, ingredient_id), ingredient_id)
    groups: dict[frozenset[str], list[str]] = {}
    for ingredient, products in names.items():
        groups.setdefault(frozenset(products), []).append(ingredient)
    ordered = sorted(groups.items(), key=lambda item: min((first_id[i], i) for i in item[1]))
    for group_id, (products, members) in enumerate(ordered, 1):
        members.sort(key=lambda i: (first_id[i], i))
        connection.executemany(
            "INSERT INTO ingredient_groups VALUES (?, ?, ?)", [(group_id, n, i) for n, i in enumerate(members)]
        )
        connection.executemany(
            "INSERT INTO ingredient_group_products VALUES (?, ?)", [(group_id, p) for p in sorted(products)]
        )


def build_database(
    extract: Extract,
    dest: Path,
    *,
    meta: dict[str, Any] | None = None,
    progress: Progress | None = None,
) -> dict[str, Any]:
    """Load ``extract`` into a new SQLite database at ``dest`` and return the stored metadata."""
    started = time.monotonic()
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_name(dest.name + ".partial")
    partial.unlink(missing_ok=True)
    year = extract.extract_date.year
    checks = LoadChecks(extract.extract_date.isoformat())
    connection = sqlite3.connect(partial)
    try:
        connection.executescript(
            "PRAGMA journal_mode = OFF; PRAGMA synchronous = OFF; PRAGMA temp_store = MEMORY; "
            "PRAGMA cache_size = -200000;"
        )
        connection.executescript(SCHEMA)
        labels: dict[str, int] = {}
        for table, target, columns in LOAD_PLAN:
            convert = _converter(table, columns, year, checks, labels)
            placeholders = ", ".join("?" * len(columns))
            sql = f"INSERT INTO {target} VALUES ({placeholders})"
            for batch in _batches(convert(r) for r in extract.rows(table)):
                connection.executemany(sql, batch)
                checks.rows[table] += len(batch)
                if progress is not None:
                    progress(f"loading {table}", checks.rows[table])
            connection.commit()
        for lookup in LOOKUPS:
            rows = [(lookup, to_int(r[0]), r[1], r[2], r[3]) for r in extract.rows(lookup)]
            connection.executemany("INSERT INTO lookups VALUES (?, ?, ?, ?, ?)", rows)
            checks.rows[lookup] = len(rows)
        connection.executemany("INSERT INTO labels VALUES (?, ?)", [(i, v) for v, i in labels.items()])
        for view, table in VIEWS:
            columns = [r[1] for r in connection.execute(f"PRAGMA table_info({table})")]
            connection.execute(_view(view, table, "t", columns))
        if progress is not None:
            progress("deriving the reaction term and ingredient group tables", 0)
        _derive_reaction_terms(connection)
        _derive_ingredient_groups(connection)
        connection.commit()
        for number, statement in enumerate(INDEXES, 1):
            if progress is not None:
                progress(f"building index {number} of {len(INDEXES)}", 0)
            connection.execute(statement)
        connection.execute("ANALYZE")
        integrity = {
            "report_drug_without_report": connection.execute(
                "SELECT COUNT(*) FROM report_drug d LEFT JOIN reports r USING (report_id) WHERE r.report_id IS NULL"
            ).fetchone()[0],
            "reactions_without_report": connection.execute(
                "SELECT COUNT(*) FROM reactions x LEFT JOIN reports r USING (report_id) WHERE r.report_id IS NULL"
            ).fetchone()[0],
            "report_drug_without_product": connection.execute(
                "SELECT COUNT(*) FROM report_drug d WHERE d.drug_product_id IS NOT NULL AND NOT EXISTS "
                "(SELECT 1 FROM drug_products p WHERE p.drug_product_id = d.drug_product_id)"
            ).fetchone()[0],
            "reports_without_suspect_product": connection.execute(
                "SELECT COUNT(*) FROM reports r WHERE NOT EXISTS (SELECT 1 FROM report_drug d "
                "WHERE d.report_id = r.report_id AND d.role_id IN "
                "(SELECT label_id FROM labels WHERE value IN ('Suspect', 'Interacting')))"
            ).fetchone()[0],
        }
        stored = {
            **(meta or {}),
            "schema_version": SCHEMA_VERSION,
            "extract_name": extract.inner_name,
            "extract_date": extract.extract_date.isoformat(),
            "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "build_seconds": round(time.monotonic() - started, 1),
            "load_checks": {**checks.as_dict(), "integrity": integrity},
        }
        connection.executemany(
            "INSERT INTO meta VALUES (?, ?)", [(k, json.dumps(v)) for k, v in sorted(stored.items())]
        )
        connection.commit()
    except BaseException:
        connection.close()
        partial.unlink(missing_ok=True)
        raise
    connection.close()
    partial.replace(dest)
    return stored


def read_meta(connection: sqlite3.Connection) -> dict[str, Any]:
    """Return the metadata stored by :func:`build_database`."""
    return {k: json.loads(v) for k, v in connection.execute("SELECT key, value FROM meta")}
